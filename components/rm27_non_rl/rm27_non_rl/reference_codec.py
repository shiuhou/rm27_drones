"""Restore recorded executable references without fitting or regenerating them.

The format is owned by ``asm2_integrated.reference_record``. Composite records
must retain their actual motion and ancestry; a deferred header is never an
executable substitute. This decoder consumes records only, with no estimator,
controller, simulator state or physics integration.
"""
from copy import deepcopy
from collections.abc import Mapping

import numpy as np

from rm27_contact_physics.control import Septic

from .asm2_contact_control import Reference


_CLOCK_TOLERANCE_S = 1.e-10
_MISSING = object()


def execution_projection(record, valid_from_s, *, source_reference_sha256):
    """Private wire projection; the owner still authenticates the FULL live tree.

    Input is a canonical live record from the owning serializer. Only Deferred
    parents that cannot execute anywhere in this domain are
    removed. Ordinary blend ancestry and actual child motion remain intact.
    The source digest is a binding supplied by the owning protocol, not a
    self-authenticating digest of this smaller payload.
    """
    valid_from_s = _number(valid_from_s, 'EXECUTION_DOMAIN')

    def project(saved):
        if 'noncontact_prefix' in saved:
            package = saved['noncontact_prefix']
            terminal = project(package['terminal'])
            outer = deepcopy(terminal)
            outer.pop('deferred_reference', None)
            outer.pop('previous', None)
            outer.update(end_s=saved['end_s'], preview=None,
                noncontact_prefix=dict(terminal=terminal, brake=project(package['brake']),
                    terminal_parameters=deepcopy(package['terminal_parameters'])))
            return outer
        result = {key:deepcopy(value) for key,value in saved.items()
                  if key not in ('previous', 'deferred_reference')}
        deferred = saved.get('deferred_reference')
        if deferred is not None:
            departure = _number(deferred['departure_s'], 'DEPARTURE')
            actual_departure = _number(deferred['motion']['start_s'], 'MOTION_START')
            _same_clock(actual_departure, departure, 'DEPARTURE')
            unused = valid_from_s > actual_departure
            result['deferred_reference'] = dict(
                departure_s=departure,
                parent=None if unused or deferred['parent'] is None else project(deferred['parent']),
                motion=project(deferred['motion']),
                construction_receipt=deepcopy(deferred['construction_receipt']))
            if unused:
                result['previous_start_s'] = None
        elif 'previous' in saved:
            result['previous'] = None if saved['previous'] is None else project(saved['previous'])
        return result

    return dict(reference_type='EXECUTION_DOMAIN_PROJECTION', version='1',
                valid_from_s=valid_from_s, source_reference_sha256=source_reference_sha256,
                reference=project(record))


class _ExecutionDomainReference:
    """Evaluation-only view, never a live ownership/serialization substitute."""
    def __init__(self, reference, valid_from_s, source_reference_sha256):
        self.reference = reference
        self.valid_from_s = valid_from_s
        self.source_reference_sha256 = source_reference_sha256

    def __getattr__(self, name):
        reference = self.__dict__.get('reference')
        if reference is None:
            raise AttributeError(name)
        return getattr(reference, name)

    def _check(self, times):
        times = np.asarray(times, dtype=float)
        if not np.isfinite(times).all() or np.any(times < self.valid_from_s):
            raise ValueError('REFERENCE_OUTSIDE_EXECUTION_DOMAIN')

    def at(self, now):
        self._check(now)
        return self.reference.at(now)

    def samples(self, times):
        self._check(times)
        return self.reference.samples(times)

    def forward_values(self, times, segments=None):
        self._check(times)
        return self.reference.forward_values(times, segments)


def _number(value, name, *, positive=False, nonnegative=False):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.number)):
        raise ValueError('INVALID_REFERENCE_'+name)
    result = float(value)
    if (not np.isfinite(result) or positive and result <= 0.
            or nonnegative and result < 0.):
        raise ValueError('INVALID_REFERENCE_'+name)
    return result


def _same_clock(actual, saved, name):
    saved = _number(saved, name)
    if abs(float(actual)-saved) > _CLOCK_TOLERANCE_S:
        raise ValueError('STORED_REFERENCE_'+name+'_MISMATCH')


def _polynomial(coefficients, duration, *, width):
    coefficients = np.asarray(coefficients, dtype=float)
    if coefficients.shape != (8, width) or not np.isfinite(coefficients).all():
        raise ValueError('INVALID_SAVED_REFERENCE_COEFFICIENTS')
    result = Septic.__new__(Septic)
    result.c = coefficients.copy()
    result.duration = _number(duration, 'POLYNOMIAL_DURATION', positive=True)
    return result


def _segments(record, key):
    saved = record.get(key)
    if saved is None:
        return None
    if not isinstance(saved, (list, tuple)) or len(saved) != 2:
        raise ValueError('INVALID_SAVED_REFERENCE_'+key.upper())
    return tuple(_polynomial(item['coefficients'], item['duration_s'], width=1)
                 for item in saved)


def _previous(record, history, *, nested=_MISSING):
    saved_start = record.get('previous_start_s')
    ancestry = record.get('previous')
    if nested is not _MISSING:
        if ancestry is not None and ancestry != nested:
            raise ValueError('CONFLICTING_SAVED_REFERENCE_ANCESTRY')
        ancestry = nested
    if saved_start is None:
        if ancestry is not None:
            raise ValueError('UNEXPECTED_SAVED_REFERENCE_ANCESTRY')
        return None
    saved_start = _number(saved_start, 'PREVIOUS_START')
    previous = (reference_from_record(ancestry, history=history) if ancestry is not None
                else history.get(saved_start))
    if previous is None:
        raise ValueError('MISSING_STORED_REFERENCE_ANCESTRY')
    _same_clock(previous.start, saved_start, 'PREVIOUS_START')
    return previous


def reference_from_record(record, *, history=None):
    """Decode one record, optionally resolving historical parent start times.

    ``history`` maps recorded ``start_s`` to already decoded references. Embedded
    ancestry takes precedence and is checked against ``previous_start_s``. The
    supplied mapping and the record are never mutated. Unknown reference types,
    missing parents and inconsistent composite clocks fail closed.
    """
    if not isinstance(record, Mapping):
        raise ValueError('INVALID_SAVED_REFERENCE_RECORD')
    history = {} if history is None else history
    kind = record.get('reference_type')
    if kind == 'EXECUTION_DOMAIN_PROJECTION':
        if set(record) != {'reference_type', 'version', 'valid_from_s',
                           'source_reference_sha256', 'reference'} or record['version'] != '1':
            raise ValueError('INVALID_EXECUTION_DOMAIN_PROJECTION')
        domain = _number(record['valid_from_s'], 'EXECUTION_DOMAIN')
        source_hash = record['source_reference_sha256']
        if (not isinstance(source_hash, str) or len(source_hash) != 64
                or any(c not in '0123456789abcdef' for c in source_hash)):
            raise ValueError('INVALID_EXECUTION_DOMAIN_SOURCE_HASH')
        if not isinstance(record['reference'], Mapping):
            raise ValueError('INVALID_SAVED_REFERENCE_RECORD')
        if record['reference'].get('reference_type') == kind:
            raise ValueError('NESTED_EXECUTION_DOMAIN_PROJECTION')
        return _ExecutionDomainReference(reference_from_record(record['reference'], history=history),
                                         domain, source_hash)
    if kind not in (None, 'DEFERRED_REFERENCE'):
        raise ValueError('UNKNOWN_SAVED_REFERENCE_TYPE')

    # A prefix's outer header copies its terminal, but its end is the brake end.
    # Decode this envelope before interpreting an inherited DeferredReference tag.
    if 'noncontact_prefix' in record:
        from .state_conditioned import NoncontactPrefix

        package = record['noncontact_prefix']
        if not isinstance(package, Mapping):
            raise ValueError('INVALID_SAVED_NONCONTACT_PREFIX')
        terminal_record = package['terminal']
        ignored = {'noncontact_prefix', 'end_s', 'preview'}
        for key in ('deferred_reference', 'previous'):
            # Historical envelopes may duplicate nested terminal ancestry.
            # Accept exact copies, but never ignore a contradictory copy.
            if key in record and record[key] != terminal_record.get(key):
                raise ValueError('NONCONTACT_PREFIX_HEADER_MISMATCH')
            ignored.add(key)
        outer = {key:value for key,value in record.items() if key not in ignored}
        inner = {key:value for key,value in terminal_record.items() if key not in ignored}
        if outer != inner or record.get('preview') is not None:
            raise ValueError('NONCONTACT_PREFIX_HEADER_MISMATCH')
        terminal = reference_from_record(terminal_record, history=history)
        brake_history = dict(history)
        brake_history[terminal.start] = terminal
        brake = reference_from_record(package['brake'], history=brake_history)
        result = NoncontactPrefix(
            terminal.trajectory, terminal.start, terminal.previous, terminal.blend,
            terminal.aligned, None, terminal.blend_delay_s, terminal.forward_segments,
            terminal.forward_axis, terminal.vertical_segments, terminal, brake,
            deepcopy(package['terminal_parameters']))
        _same_clock(result.start, record['start_s'], 'START')
        _same_clock(result.end, record['end_s'], 'END')
        return result

    deferred = record.get('deferred_reference')
    if (kind == 'DEFERRED_REFERENCE') != (deferred is not None):
        raise ValueError('MISSING_DEFERRED_REFERENCE_TYPE_OR_MOTION')
    if deferred is not None and not isinstance(deferred, Mapping):
        raise ValueError('INVALID_SAVED_DEFERRED_REFERENCE')
    previous = _previous(record, history,
        **(dict(nested=deferred['parent']) if deferred is not None else {}))
    axis = record.get('forward_axis')
    if axis is not None:
        axis = np.asarray(axis, dtype=float)
        if axis.shape != (3,) or not np.isfinite(axis).all():
            raise ValueError('INVALID_SAVED_REFERENCE_FORWARD_AXIS')
        axis = axis.copy()
    values = dict(
        trajectory=_polynomial(record['polynomial_coefficients'],
                               record['polynomial_duration_s'], width=3),
        start=_number(record['start_s'], 'START'), previous=previous,
        blend=_number(record['blend_s'], 'BLEND', nonnegative=True),
        aligned=_number(record['aligned_s'], 'ALIGNMENT', nonnegative=True),
        contact_preview=deepcopy(record.get('preview')),
        blend_delay_s=_number(record.get('blend_delay_s', 0.), 'BLEND_DELAY', nonnegative=True),
        forward_segments=_segments(record, 'forward_segments'), forward_axis=axis,
        vertical_segments=_segments(record, 'vertical_segments'))
    if values['forward_segments'] is not None and axis is None:
        raise ValueError('INCOMPLETE_SAVED_REFERENCE_FORWARD_COMPONENT')
    if values['forward_segments'] is None and axis is not None:
        receipt = deferred.get('construction_receipt') if deferred is not None else None
        from .planning_policy import C5_CONSTRUCTIONS, C5_GENERATOR
        if not (isinstance(receipt, Mapping)
                and receipt.get('generator') == C5_GENERATOR
                and receipt.get('construction') in C5_CONSTRUCTIONS):
            raise ValueError('INCOMPLETE_SAVED_REFERENCE_FORWARD_COMPONENT')
        receipt_axis = receipt.get('forward_axis_nwu')
        if receipt_axis is not None and not np.allclose(axis, np.asarray(receipt_axis, dtype=float), rtol=0., atol=1.e-9):
            raise ValueError('SAVED_REFERENCE_FORWARD_AXIS_MISMATCH')
    if deferred is None:
        if record.get('polynomial_role') is not None:
            raise ValueError('UNKNOWN_SAVED_REFERENCE_POLYNOMIAL_ROLE')
        result = Reference(**values)
    else:
        from .minco_terminal import DeferredReference

        if record.get('polynomial_role') != 'HEADER_INTERPOLANT_NOT_EXECUTED':
            raise ValueError('INVALID_DEFERRED_REFERENCE_HEADER_ROLE')
        motion = reference_from_record(deferred['motion'], history=history)
        result = DeferredReference(**values, motion=motion,
            construction_receipt=deepcopy(deferred['construction_receipt']))
        _same_clock(result.departure, deferred['departure_s'], 'DEPARTURE')
        if result.departure < result.start-_CLOCK_TOLERANCE_S:
            raise ValueError('DEFERRED_REFERENCE_DEPARTURE_BEFORE_START')
        _same_clock(result.start+result.trajectory.duration+result.aligned,
                    record['end_s'], 'HEADER_END')
    _same_clock(result.end, record['end_s'], 'END')
    return result


def reference_history(rows, when):
    """Restore the latest adoption available at ``when`` from recorded rows.

    This preserves ordinary historical start-time parent references while
    retaining the full executable structure of current composite references.
    Future adoption payloads are not decoded or used.
    """
    when = _number(when, 'HISTORY_TIME')
    history = {}
    for row in rows:
        if _number(row['time_s'], 'ROW_TIME') > when+_CLOCK_TOLERANCE_S:
            continue
        record = row.get('adopted_reference')
        if record is not None:
            restored = reference_from_record(record, history=history)
            history[restored.start] = restored
    if not history:
        raise ValueError('NO_RECORDED_REFERENCE_AT_QUERY')
    return history[max(history)]
