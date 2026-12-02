"""Offline N1-A measurements and fixed-camera playback; no physics integration."""
import argparse
import gzip
import importlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from .non_rl_navigation import NONRL, ROOT, file_hash


def read_json(path):
    return json.loads(Path(path).read_text())


def error_metrics(trace):
    errors = []
    for row in trace:
        estimate, truth = row['estimate'], row['truth_offline']
        if not estimate.get('world_alignment_observed') or not all(
                c.get('valid') for c in estimate.get('channels', {}).values()):
            continue
        estimated_rotation = np.asarray(estimate['rotation_body_to_local'])
        actual_rotation = np.asarray(truth['rotation'])
        yaw = lambda r: np.arctan2(r[1, 0], r[0, 0])
        difference = yaw(estimated_rotation)-yaw(actual_rotation)
        errors.append([
            np.linalg.norm(np.asarray(estimate['position_m'])-truth['position']),
            np.linalg.norm(np.asarray(estimate['velocity_m_s'])-truth['velocity']),
            np.rad2deg(Rotation.from_matrix(estimated_rotation.T@actual_rotation).magnitude()),
            abs(np.rad2deg(np.arctan2(np.sin(difference), np.cos(difference)))),
            np.linalg.norm(np.asarray(estimate['angular_velocity_body_rad_s'])-truth['omega_body'])])
    names = ('position_m', 'velocity_m_s', 'attitude_deg', 'heading_deg', 'body_rate_rad_s')
    values = np.asarray(errors)
    return dict(scope='OFFLINE_ESTIMATE_MINUS_TRUTH_ONLY', samples=len(errors),
                channels={} if not errors else {name:dict(max=float(v.max()), rms=float(np.sqrt(np.mean(v*v))))
                                                for name, v in zip(names, values.T)})


def evaluate(source):
    from rm27_sim.replay.viewing import recorded_states, load_model
    source = Path(source)
    summary, config = read_json(source/'summary.json'), read_json(source/'config.json')
    for name, expected in summary['output_sha256'].items():
        if file_hash(source/name) != expected:
            raise ValueError(f'Archived output provenance mismatch: {name}')
    if file_hash(source/'scene.mjb') != summary['scene_sha256']:
        raise ValueError('Scene provenance mismatch')
    with gzip.open(source/'trace.jsonl.gz', 'rt') as stream:
        trace = list(map(json.loads, stream))
    events = read_json(source/'events.json')
    model = load_model(source)
    data = mujoco.MjData(model)
    integration, phases, restore = recorded_states(source, model, data)
    joint = model.joint('asm2_free').id
    qadr, vadr = model.jnt_qposadr[joint], model.jnt_dofadr[joint]
    native = []
    for state in integration:
        mujoco.mj_setState(model, data, state, mujoco.mjtState.mjSTATE_INTEGRATION)
        q, v = data.qpos[qadr:qadr+7], data.qvel[vadr:vadr+6]
        tilt = np.rad2deg(np.arccos(np.clip(1.-2.*(q[4]**2+q[5]**2), -1., 1.)))
        native.append([data.time, *q[:3], np.linalg.norm(v[:3]), np.linalg.norm(v[3:]), tilt])
    native = np.asarray(native)
    exits = np.flatnonzero(np.asarray(phases) == 'GUIDANCE_EXIT')
    stable = np.all(native[:, 4:7] <= [.05, config['recovery_rate_rad_s'], config['recovery_tilt_deg']], axis=1)
    eligible = np.zeros(len(native), dtype=bool)
    if len(exits):
        eligible[exits[0]:] = stable[exits[0]:]
    bad = np.flatnonzero(~eligible)
    start = int(bad[-1]+1) if len(bad) else 0
    hold = native[start:]
    duration = float(hold[-1, 0]-hold[0, 0]) if len(hold) else 0.
    motors = np.asarray([r['applied_motor_command_N'] for r in trace])
    ctbr = np.asarray([r['ctbr'] for r in trace])
    motor_ids = [model.actuator(f'motor_{i}').id for i in range(4)]
    lower, upper = model.actuator_ctrlrange[motor_ids].T
    rails = int(np.any((motors <= lower) | (motors >= upper), axis=1).sum())
    clipped = sum(bool(r['limited']) for r in trace)
    dispatches = [e for e in events['exchange'] if e['status'] in ('DISPATCHED', 'PREDECESSOR_SAFE_EXIT')]
    audits = [r['splice_audit'] for r in trace if r.get('splice_audit') is not None]
    if isinstance(summary.get('splice_audit'), list):
        if audits and audits != summary['splice_audit']:
            raise ValueError('Trace and summary splice audits disagree')
        audits = summary['splice_audit']
    audit_status = 'BLOCKED' if not audits else 'PASS' if all(a.get('passed') is True for a in audits) else 'FAIL'
    contact_checked = summary['native_steps'] > 0 and summary.get('native_contact_intervals_checked') == summary['native_steps']
    contact_free = contact_checked and not events.get('contacts') and summary.get('first_contact') is None
    # Existing exact geom-distance routine; query only stored poses every 20 ms.
    path = str(NONRL/'.agents/runs/asm2_handover')
    sys.path.insert(0, path)
    try:
        minimum_gap = importlib.import_module('moving_hold_metrics').minimum_gap
    finally:
        sys.path.remove(path)
    selected = np.r_[np.arange(0, len(native), max(1, round(.02/config['control_dt_s']))), len(native)-1]
    selected = np.unique(selected)
    gap = minimum_gap(model, data, integration[selected], native[selected, 1:4])
    gap.update(scope='SAMPLED_STORED_POSES_ONLY_NOT_CONTINUOUS_SWEPT_PROOF', requested_sample_dt_s=.02)
    moving = bool(dispatches) and all(np.linalg.norm(e['estimated_velocity_m_s']) >=
                                    config['green_guidance']['minimum_moving_speed_m_s'] for e in dispatches)
    continuity = summary.get('state_resets_after_start') == 0 and summary.get('estimator_controller_objects_preserved') is True
    continuity = continuity and all(r.get('control_did_not_reset_plant') for r in trace)
    result = dict(scope='OFFLINE_NATIVE_RECORDING_EVALUATION_NONCONTACT_ONLY', native_steps_added=0,
        source=str(source), failure=summary['failure'], trusted=False,
        historical_g0=dict(heading_at_transfer='FAIL', heading_error_deg=3.47, trusted=False,
                           source_family_count=1, dataset_readiness='BLOCKED', promoted_to_runtime_trust=False),
        checks=dict(moving_dispatch='PASS' if moving else 'FAIL',
            physical_state_history='PASS' if continuity else 'FAIL', reference_command_splice=audit_status,
            native_contact_free='PASS' if contact_free else 'FAIL',
            motor_saturation='PASS' if clipped == rails == 0 else 'FAIL',
            sampled_clearance='PASS' if gap['minimum_m'] >= .005 else 'FAIL',
            stable_hold='PASS' if duration+1e-9 >= 1. else 'FAIL'),
        dispatches=dispatches, splice_audit=audits, minimum_body_gap_sampled=gap,
        hold=dict(duration_s=duration, start_s=None if not len(hold) else float(hold[0, 0]),
                  peak_speed_m_s=None if not len(hold) else float(hold[:, 4].max()),
                  peak_rate_rad_s=None if not len(hold) else float(hold[:, 5].max()),
                  peak_tilt_deg=None if not len(hold) else float(hold[:, 6].max()),
                  speed_limit_m_s=.05, rate_limit_rad_s=config['recovery_rate_rad_s'],
                  tilt_limit_deg=config['recovery_tilt_deg']),
        max_lateral_displacement_m=float(abs(native[:, 2]-native[0, 2]).max()),
        motors=dict(clipped_ticks=clipped, rail_ticks=rails,
                    minimum_command_N=float(motors.min()), maximum_command_N=float(motors.max()),
                    lower_rail_N=lower.tolist(), upper_rail_N=upper.tolist(),
                    largest_adjacent_step_N=float(abs(np.diff(motors, axis=0)).max())),
        largest_adjacent_ctbr_step=dict(body_rate_rad_s=float(abs(np.diff(ctbr[:, :3], axis=0)).max()),
                                         collective_N=float(abs(np.diff(ctbr[:, 3])).max())),
        estimator_errors=error_metrics(trace), input_sha256={str(p.relative_to(ROOT)):file_hash(p) for p in
            [Path(__file__), source/'summary.json', source/'trajectory.npz', source/'trace.jsonl.gz', source/'scene.mjb']})
    result['passed'] = summary['failure'] is None and all(s == 'PASS' for s in result['checks'].values())
    return result


def render(source):
    from PIL import Image, ImageDraw
    from rm27_sim.replay.viewing import recorded_states, load_model
    source = Path(source)
    model = load_model(source)
    data = mujoco.MjData(model)
    states, phases, restore = recorded_states(source, model, data)
    camera = mujoco.MjvCamera()
    body = model.body('uav').id
    restore(states[0]); start = data.xpos[body].copy()
    restore(states[-1]); end = data.xpos[body].copy()
    camera.lookat[:] = .5*(start+end)+[.15, 0., 0.]
    camera.distance, camera.azimuth, camera.elevation = 1.2, 90, -15
    options = mujoco.MjvOption(); options.geomgroup[3] = 0
    frames = []
    with mujoco.Renderer(model, height=400, width=720, max_geom=max(10000, model.ngeom+500)) as renderer:
        for time in np.arange(states[0, 0], states[-1, 0]+1e-9, .05):
            index = int(np.argmin(abs(states[:, 0]-time)))
            restore(states[index]); renderer.update_scene(data, camera=camera, scene_option=options)
            image = Image.fromarray(renderer.render()); draw = ImageDraw.Draw(image)
            draw.rectangle((0, 0, 720, 62), fill=(18, 22, 28))
            draw.text((10, 8), f'RM27 Non-RL N1-A | {source.name} | stored native states', fill='white')
            draw.text((10, 27), f't={states[index, 0]:.3f}s | {phases[index]} | fixed camera', fill='white')
            draw.text((10, 44), 'Synthetic sensors / trusted=false | non-contact exit, not contact recovery', fill='#ffd183')
            frames.append(image)
    frames[0].save(source/'replay.gif', save_all=True, append_images=frames[1:], duration=50, loop=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--render', action='store_true')
    args = parser.parse_args()
    with patch('mujoco.mj_step', side_effect=AssertionError('Offline evaluator must not integrate physics')):
        result = evaluate(args.source)
        with (args.source/'evaluation.json').open('x') as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
        if args.render:
            render(args.source)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
