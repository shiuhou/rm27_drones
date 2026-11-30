"""Prepare a nominal offline planning context from one native PX4 capture.

Original G0 state/proof, source motor times and saved parent stay authoritative.
Only the separate predicted planning view uses the saved-reference clock. No
target, command authority, measured rotor state or online observer is supplied.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import numpy as np

from .handover import Blocked, _require, digest
from .handover_consumers import project_px4_decision_values
from .px4_handover import EXTENSION
from .validation import loads_json


def _plain_reference_content(reference):
    """Use the published owner serializer for this pinned ordinary ancestry.

    The PX4 candidate contains only ordinary Reference objects. Other research
    wrappers need their owning serializer and cannot be reduced to this schema.
    """
    from rm27_non_rl.asm2_contact_control import Reference
    from rm27_non_rl.asm2_integrated import reference_record

    _require(type(reference) is Reference, 'PX4 planning requires an ordinary saved Reference')
    record = reference_record(reference)
    if reference.previous is not None:
        record['previous'] = _plain_reference_content(reference.previous)
    return record


def _read(path, expected, limit):
    with Path(path).open('rb') as stream:
        raw = stream.read(limit + 1)
    _require(len(raw) <= limit and sha256(raw).hexdigest() == expected,
             'registered planning input changed or exceeds its bound: ' + str(path))
    return raw


def _motor_prefix(raw, summary, model, scene, tracker, metadata, now, packet):
    lines = raw.splitlines(keepends=True)
    _require(lines and len(lines[0]) <= 1024**2, 'invalid motor journal header')
    header = loads_json(lines[0])
    saved = summary['actuator_recording']
    _require(header['record_type'] == 'metadata' and header['schema_version'] == 1
             and saved['status'] == 'PASS' and saved['complete'] is True
             and len(lines)-1 == saved['records'] <= header['max_records'] <= 37501
             and len(raw) == saved['bytes'] == saved['persisted_bytes']
             and sha256(raw).hexdigest() == saved['sha256'] == saved['persisted_sha256'],
             'incomplete registered motor journal')
    provenance = header['provenance']
    _require(all(provenance[key] == summary[key] for key in
                 ('firmware_commit', 'binary_sha256', 'backend_sources'))
             and provenance['model_sources'] == model['source_sha256']
             and provenance['scene_sha256'] == model['scene_sha256'], 'motor journal belongs to another capture')
    _require(header['initial_activation'] == dict(source='DECLARED_FRESH_MJDATA_ZERO_INITIALIZATION',
             time_sim_s=0., values_N=[0.]*4, measured=False), 'unknown motor initial condition')
    mapping = header['mapping']; channels = mapping['channels']
    _require(mapping['hil_motor_order'] == list(range(4)) and mapping['normalized_limits'] == [0., 1.]
             and len(channels) == 4 and header['physics_dt_s'] == model['physics_dt_s'] == .001
             and header['control_period_s'] == .004, 'unregistered motor order or interval')
    scales = np.asarray([channel['force_target_scale_N'] for channel in channels])
    _require(np.all(scales == metadata['max_rotor_thrust_N']), 'motor scale differs from planner model')
    actuators = {node.get('name'): (index, node) for index, node in enumerate(scene.find('actuator'))}
    tau = metadata['motor_time_constant_s']
    for index, channel in enumerate(channels):
        _require(f'motor_{index}' in actuators, 'motor actuator missing from captured scene')
        actuator_id, node = actuators[f'motor_{index}']
        _require((channel['hil_control_index'], channel['actuator_id'], channel['actuator_name']) ==
                 (index, actuator_id, f'motor_{index}'), 'motor mapping changed')
        _require(channel['actuator_dyntype'] == 3 and channel['actuator_dynprm'] == [tau]+[0.]*9
                 and node.get('dyntype') == 'filterexact' and node.get('actearly') == 'false'
                 and float(node.get('dynprm')) == tau
                 and list(map(float, node.get('ctrlrange').split())) == [0., scales[index]],
                 'motor dynamics differ from actual applied model')
    tracker.expected_activation = np.zeros(4)
    prefix = sha256(lines[0]); prefix_bytes = len(lines[0])
    end = 0.; host_end = -np.inf; completed = startup = hil = 0
    last_fc = last_sequence = None
    held = endpoint = next_start = None
    for index, line in enumerate(lines[1:]):
        _require(len(line) <= 4096, 'motor application exceeds its bound')
        row = loads_json(line)
        start, finish = row['apply_start_sim_s'], row['apply_end_sim_s']
        hs, he = row['host_apply_start_monotonic_s'], row['host_apply_end_monotonic_s']
        controls = np.asarray(row['controls_normalized'], dtype=float)
        _require(row['record_type'] == 'application' and row['application_index'] == index
                 and np.isfinite([start, finish, hs, he]).all() and start == end
                 and abs(finish-start-.004) < 1e-12 and host_end <= hs <= he
                 and controls.shape == (4,) and np.isfinite(controls).all()
                 and np.all((controls >= 0.) & (controls <= 1.)), 'incomplete actual motor prefix')
        if row['source_kind'] == 'STARTUP_ZERO':
            _require(hil == 0 and np.all(controls == 0.) and all(row[key] is None for key in
                     ('source_time_usec', 'source_system', 'source_component', 'source_message_sequence',
                      'source_mode', 'source_flags')), 'invalid startup motor prefix')
            startup += 1
        else:
            fc, sequence = row['source_time_usec'], row['source_message_sequence']
            _require(row['source_kind'] == 'HIL_ACTUATOR_CONTROLS'
                     and row['source_system'] == packet['target_system']
                     and row['source_component'] == packet['target_component']
                     and row['source_flags'] == 1 and row['source_mode'] in (1, 129)
                     and (last_fc is None or fc-last_fc == 4000)
                     and (last_sequence is None or sequence == (last_sequence+1) % 256)
                     and (row['source_mode'] & 128 or np.all(controls == 0.)), 'invalid applied HIL prefix')
            last_fc, last_sequence = fc, sequence; hil += 1
        if he <= now:
            held = controls * scales
            tracker.expected_activation = tracker.activation_at(finish-start, held)
            prefix.update(line); prefix_bytes += len(line); completed += 1
            endpoint = dict(application_index=index, simulation_s=finish, host_apply_end_s=he,
                            original_source_time_usec=row['source_time_usec'])
        elif next_start is None:
            _require(now < hs, 'decision overlaps an actual motor application; scalar activation unavailable')
            next_start = hs
        end, host_end = finish, he
    _require(0 < completed < saved['records'] and next_start is not None
             and startup == saved['startup_zero_records'] and hil == saved['hil_records']
             and end == saved['end_sim_s'] == saved['expected_end_sim_s'], 'motor decision is outside complete coverage')
    return held.copy(), dict(complete=True, count=completed, initial='DECLARED_FRESH_MJDATA_ZERO_INITIALIZATION',
        prefix_sha256=prefix.hexdigest(), prefix_bytes=prefix_bytes, journal_sha256=saved['sha256'],
        physical_endpoint=endpoint, next_application_host_start_s=next_start,
        motor_source='ACTUAL_APPLIED_PREFIX_FILTEREXACT_MODEL_NOT_MEASURED',
        scalar_timing='EXACT_COMPLETED_PHYSICAL_ENDPOINT_AT_COHOST_DECISION_NO_INTERPOLATION',
        observer_delivery='UNKNOWN_OFFLINE_ONLY', source_clock_mapping='NOT_INFERRED',
        modeled_activation_N=tracker.expected_activation.tolist())


def prepare_px4_planning_inputs(snapshot, registry, *, decision, candidate,
                               reference_registration, tracking, journal_path, recording_summary):
    """Return Non-RL inputs, without constructing a target or executing a query.

    ``recording_summary`` is bound by the recorded G0 receiver registration.
    Its original trace, mission, model and journal must belong to this Snapshot.
    The caller supplies the already loaded saved candidate and its original
    capture registration/tracking record. The returned new tracker uses the
    original 5 ms nominal model, not a qualification of the 50 Hz PX4 chain.
    """
    from runtime_contracts import contract_to_dict
    from rm27_contact_physics.model import VehicleEstimate
    from rm27_non_rl import asm2_contact_control

    _require(registry.mode == 'RECORDED_SIM_ESTIMATED', 'recorded simulated PX4 context required')
    view = project_px4_decision_values(snapshot, registry, decision=decision)
    summary_path = Path(recording_summary).resolve(); directory = summary_path.parent
    summary_sha = registry.recorded_simulation['registration']['sha256']
    summary = loads_json(_read(summary_path, summary_sha, 1024**2))
    estimator = registry.recorded_simulation['roles']['estimator']['identity']
    _require(summary['passed'] and summary['runner_unchanged'] and summary['truth_used_for_control'] is False
             and summary['execution']['mode'] == 'local_child'
             and summary['execution']['mission_clock'] == 'shared_host_monotonic'
             and estimator['sha256'] == summary['binary_sha256'] and estimator['version'] == summary['firmware_commit'],
             'offline physical endpoint requires this captured cohost clock')
    hashes = summary['evidence_sha256']
    _require(hashes['mission/trace.jsonl'] == snapshot['source']['artifact']['sha256'],
             'snapshot trace belongs to another capture')
    mission = loads_json(_read(directory/'mission/summary.json', hashes['mission/summary.json'], 1024**2))
    model = loads_json(_read(directory/'model.json', hashes['model.json'], 4*1024**2))
    trace = _read(directory/'mission/trace.jsonl', hashes['mission/trace.jsonl'], 16*1024**2)
    locator = re.fullmatch(r'line:([1-9][0-9]*):native_selected_state', snapshot['source']['record_locator'])
    _require(locator is not None, 'original native trace locator required')
    lines = trace.splitlines(); index = int(locator[1])-1
    _require(index < len(lines), 'original native trace row missing')
    row = loads_json(lines[index]); original = row['reference_observation']
    native = snapshot['state']['record']['metadata']['extensions'][EXTENSION]['data']['original_vehicle']
    _require(row['phase'] == 'REFERENCE' and tracking is not None and original['tracking'] == tracking
             and original['native_selected_state'] == native
             and original['decision_stamp'] == contract_to_dict(decision)
             and round(row['evaluated_monotonic_s']*1e9) == decision.timestamp_ns,
             'selected native state, decision or parent tracking differs from capture')
    route = mission['reference']
    _require(mission['passed'] and mission['sources_unchanged'] and route['candidate'] == candidate.receipt
             and route['registration'] == reference_registration, 'saved parent registration differs from capture')
    _require(digest(candidate.record) == candidate.receipt['reference_sha256'] == digest(_plain_reference_content(candidate.reference)),
             'saved parent polynomial or ancestry changed')
    for name, value in (('config', candidate.config), ('plant_metadata', candidate.metadata)):
        item = candidate.receipt[name]
        _require(loads_json(_read(item['path'], item['sha256'], 1024**2)) == value, 'saved planner model changed')
    tracker_source = candidate.receipt['sources']['components/rm27_non_rl/rm27_non_rl/asm2_contact_control.py']['sha256']
    _read(asm2_contact_control.__file__, tracker_source, 2*1024**2)
    config, metadata = deepcopy(candidate.config), deepcopy(candidate.metadata)
    tracker = asm2_contact_control.ApproachTracker(metadata, config)
    now = view['stamp']; registration = reference_registration
    when = registration['source_start_s'] + (now-registration['start_host_s'])
    _require(registration['source_start_s'] == candidate.start_s and candidate.start_s <= when <= candidate.end_s
             and config['control_dt_s'] == registration['original_control_dt_s'] == .005
             and registration['control_dt_s'] == .02 and registration['translation_gains'] == [2., 2.],
             'unregistered parent clock or nominal PX4 control boundary')
    C = np.asarray(registration['saved_to_local_ned_rotation']); p0 = np.asarray(candidate.start_position_saved_m)
    shift = np.asarray(registration['hover_goal_ned_m'])-C@p0
    _require(np.allclose(C, registry.frame.rotation_ned_native, rtol=0, atol=1e-12)
             and np.allclose(shift, registry.frame.translation_ned_m, rtol=0, atol=1e-12),
             'parent world differs from registered PX4 projection')
    _require(tracking['source'] == view['source'] and tracking['acquisition_stamp'] == view['acquisition_stamp']
             and abs(tracking['reference_time_s']-when) <= 1e-9
             and abs(tracking['elapsed_s']-(now-registration['start_host_s'])) <= 1e-9
             and all(view['prediction'][key] == value for key, value in tracking['prediction'].items()
                     if key not in ('derived_position_saved_m', 'derived_rotation_body_flu_to_saved'))
             and np.allclose(view['values']['position'], tracking['prediction']['derived_position_saved_m'], rtol=0, atol=1e-10)
             and np.allclose(view['values']['rotation'], tracking['prediction']['derived_rotation_body_flu_to_saved'], rtol=0, atol=1e-10),
             'recorded parent tracking does not describe this decision view')
    rate = np.asarray(tracking['nominal_world_rate_rad_s'], dtype=float)
    _require(rate.shape == (3,) and np.isfinite(rate).all() and tracking['reference_rate_limited'] is False,
             'original nominal tracker reference rate unavailable')
    tracker.reference_rate = rate.copy()
    actions = [action for action in row['actions'] if action['kind'] == 'body_rates']
    _require(len(actions) == 1, 'original PX4 command target identity unavailable')
    scene = ET.fromstring(_read(directory/'scene.xml', model['scene_sha256'], 16*1024**2))
    held, history = _motor_prefix(_read(journal_path, hashes['actuator_commands.jsonl'], 32*1024**2),
        summary, model, scene, tracker, metadata, now, actions[0]['packet'])
    clock_id = 'saved-reference:'+candidate.receipt['reference_sha256']
    channels = deepcopy(view['channels'])
    for channel in channels.values():
        for field in ('acquisition_s', 'delivery_s', 'represented_s'):
            channel[field] = registration['source_start_s'] + (channel[field]-registration['start_host_s'])
        channel['clock_id'] = clock_id
    values = view['values']
    vehicle = VehicleEstimate(*(np.asarray(values[key], dtype=float) for key in
                              ('position', 'velocity', 'rotation', 'omega_body')), when, 'SENSOR_ESTIMATED_SYNTHETIC')
    estimate = dict(time_s=when, state_time_s=when, clock_id=clock_id, epoch_id=view['epoch_id'],
        position_m=deepcopy(values['position']), velocity_m_s=deepcopy(values['velocity']),
        rotation_body_to_local=deepcopy(values['rotation']), angular_velocity_body_rad_s=deepcopy(values['omega_body']),
        channels=channels, world_alignment_observed=True, world_alignment_source='EXPLICIT_RECEIVER_FRAME_REGISTRATION',
        input_kind='PREDICTED', trusted=False, covariance=None)
    provenance = dict(scope='PASSIVE_RECORDED_PX4_NOMINAL_PLANNING_CONTEXT_ONLY', snapshot_sha256=view['snapshot_sha256'],
        capture_identity=dict(directory=str(directory), summary_sha256=summary_sha, model_sha256=hashes['model.json'],
            mission_sha256=hashes['mission/summary.json'], scene_sha256=model['scene_sha256']),
        native_source=view['source'], native_acquisition_stamp=view['acquisition_stamp'], decision_stamp=contract_to_dict(decision),
        decision_prediction=view['prediction'], source_acquisition_rewritten=False, trusted=False,
        clock_mapping=dict(host_epoch=decision.clock_epoch, saved_clock_id=clock_id,
            host_start_s=registration['start_host_s'], saved_start_s=registration['source_start_s'], scale=1.,
            formula='saved_start_s + (host_s - host_start_s)', host_decision_s=now, saved_decision_s=when),
        parent_sha256=candidate.receipt['reference_sha256'], command_history=history,
        tracker_reference_rate_source='ORIGINAL_CAPTURE_NOMINAL_WORLD_RATE_NOT_REPLAYED_OR_INVERTED',
        nominal_model_control_dt_s=tracker.dt, actual_px4_control_dt_s=registration['control_dt_s'],
        nominal_translation_gains=tracker.translation_gains.tolist(), actual_translation_gains=registration['translation_gains'],
        execution_qualified=False, authority_history='UNAVAILABLE_NOT_FABRICATED',
        motor_observer_availability='UNKNOWN_OFFLINE_ONLY', truth_used=False, controller_command_calls=0,
        native_steps_added=0, query_executed=False, target_registration='NOT_SUPPLIED')
    return dict(config=config, metadata=metadata, estimate=estimate, vehicle=vehicle, parent=candidate.reference,
        tracker=tracker, held=held, provenance=provenance, reference_registration=deepcopy(registration),
        candidate_start_position_saved_m=tuple(candidate.start_position_saved_m), snapshot_frame=registry.frame,
        capture=dict(directory=str(directory), summary=summary, model=model, mission=mission,
            hashes={'summary.json':summary_sha, **hashes, 'scene.xml':model['scene_sha256']}))
