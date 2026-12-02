"""Kinematic concept animation: no controller, physics stepping or flight evidence.

Build: python -m rm27.experiments.concept_mission build --output artifacts/concept-mission
View:  python -m rm27.experiments.concept_mission view artifacts/concept-mission --camera fpv
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

import mujoco
import numpy as np

SOURCE = Path('artifacts/dart-interception-aligned-20261009-v1/model.mjb')
DURATION = 28.0


def ease(x):
    x = np.clip(x, 0, 1)
    return x*x*x*(10+x*(-15+6*x))


def trajectory(model, t):
    """C2-continuous position and yaw, level roll/pitch throughout."""
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    start = model.qpos0[:3].copy()
    target = data.geom_xpos[model.geom('intercept_target_proxy').id].copy()
    normal = data.geom_xmat[model.geom('intercept_target_proxy').id].reshape(3, 3)[:, 2]
    # Support distance of the level 120 mm guard against the target plane.
    support = .058*(abs(normal[0])+abs(normal[1]))+.018*abs(normal[2])+.002
    contact = target+normal*(support+.003)
    hover = start+np.array([0, 0, .65])
    depart = contact+np.array([1.5, 0, .9])
    times = np.array([0, 3, 14, 15, 18, 21, 27, 28.])
    points = np.array([start, hover, contact, contact, depart, depart, hover, hover])
    heading = np.arctan2(contact[1]-start[1], contact[0]-start[0])
    yaws = np.array([heading]*5+[heading+np.pi]*3)
    i = min(np.searchsorted(times, t, side='right')-1, len(times)-2)
    i = max(0, i)
    s = ease((t-times[i])/(times[i+1]-times[i]))
    p = points[i]+s*(points[i+1]-points[i])
    yaw = yaws[i]+s*(yaws[i+1]-yaws[i])
    phase = ['TAKEOFF', 'APPROACH', 'TOUCH', 'SEPARATE', 'TURN', 'RETURN', 'HOVER'][i]
    return p, yaw, phase


def pose(model, data, t):
    p, yaw, phase = trajectory(model, t)
    data.qpos[:] = model.qpos0
    data.qpos[:3] = p
    data.qpos[3:7] = [np.cos(yaw/2), 0, 0, np.sin(yaw/2)]
    data.qvel[:] = 0
    data.ctrl[:] = 0
    data.time = t
    mujoco.mj_forward(model, data)
    return p, yaw, phase


def camera(p, yaw, mode):
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    if mode == 'fpv':
        forward = np.array([np.cos(yaw), np.sin(yaw), 0])
        cam.lookat[:] = p+.09*forward+np.array([0, 0, .035])
        cam.distance = .001
        cam.azimuth = np.degrees(yaw)
        cam.elevation = -12
    elif mode == 'follow':
        cam.lookat[:] = p
        cam.distance, cam.azimuth, cam.elevation = 2.5, 110, -22
    else:
        cam.lookat[:] = [-5.4, .5, 1.5]
        cam.distance, cam.azimuth, cam.elevation = 18, 90, -35
    return cam


def load(path):
    model = mujoco.MjModel.from_binary_path(str(path))
    for i in range(model.ngeom):
        if 'dart' in model.geom(i).name:
            model.geom_rgba[i, 3] = 0
    model.vis.global_.offwidth = 960
    model.vis.global_.offheight = 540
    model.vis.global_.fovy = 65
    return model


def build(output):
    import cv2
    from PIL import Image, ImageDraw
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    model = load(SOURCE)
    mujoco.mj_saveModel(model, str(output/'model.mjb'), None)
    data = mujoco.MjData(model)
    option = mujoco.MjvOption()
    option.geomgroup[3] = 0
    fps = 30
    positions, quaternions = [], []
    writers = {mode: cv2.VideoWriter(str(output/f'{mode}.mp4'), cv2.VideoWriter_fourcc(*'mp4v'), fps, (960, 540)) for mode in ('follow', 'fpv')}
    try:
        if not all(w.isOpened() for w in writers.values()):
            raise RuntimeError('MP4 encoder unavailable')
        with mujoco.Renderer(model, height=540, width=960) as renderer:
            for frame in range(int(DURATION*fps)+1):
                t = frame/fps
                p, yaw, phase = pose(model, data, t)
                positions.append(p.copy())
                quaternions.append(data.qpos[3:7].copy())
                for mode, writer in writers.items():
                    renderer.update_scene(data, camera=camera(p, yaw, mode), scene_option=option)
                    image = Image.fromarray(renderer.render())
                    draw = ImageDraw.Draw(image)
                    draw.rectangle((0, 0, 960, 38), fill=(20, 25, 30))
                    draw.text((12, 12), f'CONCEPT ANIMATION | NO FLIGHT PHYSICS | {phase} | {t:.1f}s', fill='white')
                    if mode == 'follow':
                        inset = image.resize((288, 162))
                    else:
                        image.paste(inset, (660, 366))
                    writer.write(np.asarray(image)[:, :, ::-1].copy())
                    if frame in (0, 330, 420, 540, 810):
                        image.save(output/f'{mode}-{frame:04d}.png')
    finally:
        for writer in writers.values():
            writer.release()
    positions, quaternions = np.array(positions), np.array(quaternions)
    np.savez(output/'animation.npz', time=np.arange(len(positions))/fps, position=positions, quaternion=quaternions)
    video_checks = {}
    for mode in writers:
        cap = cv2.VideoCapture(str(output/f'{mode}.mp4'))
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        ok, _ = cap.read()
        cap.release()
        video_checks[mode] = bool(ok and count == len(positions))
    passed = all(video_checks.values()) and np.isfinite(positions).all() and np.all(quaternions[:, 1:3] == 0)
    report = dict(passed=bool(passed), mode='kinematic concept animation; no physics stepping, SITL or flight validation',
                  source_model=str(SOURCE.resolve()), source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                  duration_s=DURATION, fps=fps, frames=len(positions), roll_pitch_radians=0,
                  max_frame_translation_m=float(np.linalg.norm(np.diff(positions, axis=0), axis=1).max()),
                  video_checks=video_checks, contact='staged geometric touch, no contact forces',
                  endpoint='hover near dock; no landing', camera='illustrative forward camera; not calibrated hardware')
    (output/'summary.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))
    if not passed:
        raise RuntimeError('Animation verification failed')


def view(path, mode):
    import mujoco.viewer
    model = load(Path(path)/'model.mjb')
    data = mujoco.MjData(model)
    state = dict(mode=mode, paused=False)
    def key(k):
        if k == 32:
            state['paused'] = not state['paused']
        elif k in (49, 50, 54):
            state['mode'] = {49:'follow', 50:'overview', 54:'fpv'}[k]
    with mujoco.viewer.launch_passive(model, data, key_callback=key) as viewer:
        viewer.opt.geomgroup[3] = 0
        t, previous = 0., time.monotonic()
        while viewer.is_running():
            now = time.monotonic()
            if not state['paused']:
                t = min(DURATION, t+now-previous)
            previous = now
            with viewer.lock():
                p, yaw, phase = pose(model, data, t)
                cam = camera(p, yaw, state['mode'])
                viewer.cam.type = cam.type
                viewer.cam.lookat[:] = cam.lookat
                viewer.cam.distance, viewer.cam.azimuth, viewer.cam.elevation = cam.distance, cam.azimuth, cam.elevation
            viewer.set_texts((mujoco.mjtFontScale.mjFONTSCALE_150, mujoco.mjtGridPos.mjGRID_TOPLEFT,
                              'CONCEPT - NO PHYSICS\nPhase\nControls', f'{t:.1f}s\n{phase}\nSpace pause | 1 follow | 2 overview | 6 FPV'))
            viewer.sync()
            time.sleep(.005)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build')
    b.add_argument('--output', required=True)
    v = sub.add_parser('view')
    v.add_argument('input')
    v.add_argument('--camera', choices=['fpv','follow','overview'], default='fpv')
    args = parser.parse_args()
    if args.command == 'build':
        build(args.output)
    else:
        view(args.input, args.camera)
