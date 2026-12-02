"""Read registered planning prefixes without truth, propagation or new physics.

The plant object below is used only to compile static collision geometry. Motor
activation is reconstructed from the declared hover and actually issued commands;
neither recorded physical activation nor a predicted-activation log is an input.
"""
from contextlib import ExitStack
from copy import deepcopy
import gzip
import json
from pathlib import Path
from unittest.mock import patch

import mujoco
import numpy as np

from .handover import digest
from .non_rl_navigation import NONRL, ROOT, file_hash, seconds


def _state(estimate, when):
    from rm27_contact_physics.model import VehicleEstimate
    return VehicleEstimate(np.asarray(estimate['position_m']), np.asarray(estimate['velocity_m_s']),
        np.asarray(estimate['rotation_body_to_local']),
        np.asarray(estimate['angular_velocity_body_rad_s']), when, 'SENSOR_ESTIMATED_SYNTHETIC')


def _prefix(path, when, *, require_normal_feedback_phase=False):
    """Retain only permitted inputs, stopping before the recording's suffix."""
    keys = ('time_s', 'estimate', 'adopted_reference', 'issued_motors',
            'applied_motor_command_N', 'tracker_reference_rate', 'phase',
            'terminal_normal_feedback_active')
    rows = []
    with gzip.open(path, 'rt') as stream:
        for line in stream:
            raw = json.loads(line)
            if seconds(raw['time_s']) > when:
                break
            if require_normal_feedback_phase and type(raw.get('terminal_normal_feedback_active')) is not bool:
                raise ValueError('Terminal normal feedback requires an explicit boolean phase history')
            rows.append({key:raw[key] for key in keys if key in raw})
            if seconds(raw['time_s']) == when:
                break
    if not rows or seconds(rows[-1]['time_s']) != when:
        raise ValueError('Registered query row is unavailable')
    return rows


def load(case):
    """Return a state-conditioned planning context at a registered query time.

    No decision-dependent recording suffix is returned. Geometry and context
    preparation are separate from the complete online query's measured cost.
    """
    from rm27_contact_physics.model import TargetState
    from rm27_non_rl.asm2_contact_control import ApproachTracker, Observation
    from rm27_non_rl.geometry import _compiled_contact_geometry
    from rm27_sim.simulation import asm2 as native
    from rm27_sim.simulation.clearance import SceneClearance

    with ExitStack() as guards:
        for name in ('mj_step', 'mj_step1', 'mj_step2', 'mj_Euler', 'mj_RungeKutta',
                     'mj_implicit', 'mj_integratePos'):
            if hasattr(mujoco, name):
                guards.enter_context(patch.object(mujoco, name,
                    side_effect=AssertionError('Planning context must not integrate physics')))
        source, when = ROOT / case['source'], seconds(case['query_time_s'])
        for path, expected in case['input_sha256'].items():
            if file_hash(ROOT / path) != expected:
                raise ValueError(f'Registered planning input changed: {path}')
        config = json.loads((source / 'config.json').read_text())
        rows = _prefix(source / 'trace.jsonl.gz', when,
                       require_normal_feedback_phase=config.get('terminal_normal_tracking_gains') is not None)
        estimate = deepcopy(rows[-1]['estimate'])
        sim = ROOT / 'components/rm27_sim'
        aircraft = sim / config['aircraft']
        metadata_path = aircraft.parent / json.loads(aircraft.read_text())['plant_metadata']
        metadata = json.loads(metadata_path.read_text())
        mapping_path = sim / config['target_mapping']
        mapping = json.loads(mapping_path.read_text())
        from rm27_non_rl.reference_codec import reference_history
        loader_path = NONRL / 'rm27_non_rl/reference_codec.py'
        parent = reference_history(rows, when)
        tracker = ApproachTracker(metadata, config)
        tracker.normal_feedback_axis = np.asarray(mapping['armor_normal'], dtype=float)
        tracker.normal_feedback_axis /= np.linalg.norm(tracker.normal_feedback_axis)
        tracker.expected_activation = np.full(4, tracker.mass * 9.81 / 4.)
        rate_error, count, held, prefix = 0., 0, None, digest({'initial':'DECLARED_HOVER_AT_T0'})
        active = None
        for row in rows[:-1]:
            tracker.normal_feedback_active = row.get('terminal_normal_feedback_active', False)
            stamp = seconds(row['time_s'])
            if stamp != seconds(count * tracker.dt):
                raise ValueError('Incomplete command prefix or nonzero start')
            command = row.get('issued_motors', row.get('applied_motor_command_N'))
            held = np.asarray(command, dtype=float)
            if held.shape != (4,) or not np.isfinite(held).all():
                raise ValueError('Missing or invalid issued command')
            if row.get('adopted_reference'):
                active = reference_history(rows, stamp)
            before = tracker.expected_activation.copy()
            if active is not None:
                tracker.command(_state(row['estimate'], stamp), active, stamp)
            if 'tracker_reference_rate' in row:
                rate_error = max(rate_error, float(np.max(abs(
                    tracker.reference_rate - row['tracker_reference_rate']))))
            tracker.expected_activation = (tracker.activation_decay * before
                + (1. - tracker.activation_decay) * held)
            prefix = digest(dict(previous=prefix, time_s=stamp, command_N=held.tolist()))
            count += 1
        if held is None or seconds(count * tracker.dt) != when or rate_error > 1e-9:
            raise ValueError('Command/controller history is incomplete or does not reproduce')
        tracker.normal_feedback_active = rows[-1].get('terminal_normal_feedback_active', False)
        model = mujoco.MjModel.from_binary_path(str(source / 'scene.mjb'))
        plant = native.Plant(model, metadata, {})  # Static bindings only: never reset/state/step.
        scorer = native.ContactScorer(plant, mapping, metadata, config)
        geometry = _compiled_contact_geometry(plant, scorer)
        clearance = SceneClearance(source / 'scene.mjb',
            [model.geom(g).name for g in scorer.patch_ids], [model.geom(g).name for g in scorer.plate_ids])
        target = TargetState(np.asarray(mapping['armor_surface_center_m']),
            np.asarray(mapping['armor_normal']), np.zeros((3, 3)), when, source='REGISTERED_STATIC_MAP')
        registry_path = source / 'registry.json'
        provenance = dict(query_id=case['id'], source=case['source'], query_time_s=when,
            source_sha256=case['input_sha256'], state_time_s=estimate['state_time_s'],
            measurements=deepcopy(estimate['channels']), epoch=estimate['epoch_id'], trusted=False,
            covariance=estimate.get('covariance'), parent_start_s=parent.start,
            command_history=dict(count=count, first_apply_s=0., last_apply_s=seconds(when-tracker.dt),
                prefix_sha256=prefix, complete=True, initial='DECLARED_HOVER_AT_T0'),
            motor_source='ISSUED_COMMAND_PREFIX_ORIGINAL_ONE_POLE_MODEL_NOT_MEASURED',
            controller_reference_rate_replay_error=rate_error, future_suffix_consumed=False,
            truth_used=False, native_steps_added=0,
            authority_history='N1_A_NONCONTACT_ONLY' if registry_path.exists() else 'MISSING_HISTORICAL_AUTHORITY',
            terminal_dispatch_authority='UNAVAILABLE_NOT_FABRICATED',
            support_sha256={str(p.relative_to(ROOT)):file_hash(p) for p in
                [aircraft, metadata_path, mapping_path, loader_path]})
        return dict(config=config, estimate=estimate, observation=Observation(_state(estimate, when), target),
            parent=parent, tracker=tracker, held=held, geometry=geometry, clearance=clearance,
            provenance=provenance, metadata=metadata, mapping=mapping, row=rows[-1],
            registry=json.loads(registry_path.read_text()) if registry_path.exists() else None)
