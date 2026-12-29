"""T29. Paced perception only. No UART, motor, flight or physical state inputs.

A replay of dev03's sensor clock, including its recorded phase *times*. The
two landmarks are estimated anew. A stopped observer cannot be re-seeded.
Deadlines are measured from scheduled delivery, including source starvation.
"""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import struct
from time import monotonic_ns as clock, sleep
from types import SimpleNamespace

import cv2
import numpy as np

from rm27_tracking.detectors.april_tag import DockTags
from rm27_tracking.detectors.partial import PrintedEdge
from rm27_tracking.detectors.plate import FixedGraphic
from rm27_tracking.detectors.search import central_observation as central_observation, search_plate
from .runtime.fusion import Perception, DELIVERY_NS
from .flight_observer import InertialStart, Observer
from .green import TOOLS, measure, synthetic_stamp
from .native import probe
from .optics import ar0234
from .plate_local import PlateLocal
from .replay import encode, health, snapshot
from .scale import BLACK_M
from .scene import STEP, ORIGIN, graphic


def write(fp, **fields):
    print(json.dumps(fields, allow_nan=False, default=lambda x: x.tolist(), separators=(',', ':')), file=fp)


def pin(cores):
    if cores:
        os.sched_setaffinity(0, cores)


def load(path):
    start = clock()
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None or image.shape != (1080, 1920, 3):
        raise ValueError(f"bad replay frame {path}")
    return image, clock()-start


def prepare(path, j, staged, fast):
    """Model an upstream provider of three simultaneous image planes.

    Excludes PNG, resizing and plane preparation from the timed loop. These
    planes still come from one full BGR exposure, not three sensors.
    """
    bgr, ns = load(path)
    crop = bgr[300:780, 640:1280].copy()
    gray = cv2.cvtColor(cv2.resize(bgr, (640, 480), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    need_raw = not (staged or fast) or j >= 420 or (j <= 82 and (not fast or j % 4 == 0))
    raw = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if need_raw else None
    return (crop, gray, raw), ns


def obscured(image):
    """Black out the entire exposure, including all synchronized planes."""
    if isinstance(image, tuple):
        return tuple(None if v is None else np.zeros_like(v) for v in image)
    return np.zeros_like(image)


class Vision:
    def __init__(self, pack, stack, out, layout, staged, fast, separate, coarse, central, alignment_steps, compact, isolate):
        self.staged = staged or fast
        self.fast = fast
        self.separate = separate
        self.coarse = coarse
        self.central = central
        self.isolate = isolate
        self.camera = ar0234()
        self.plate = FixedGraphic(graphic(), BLACK_M, method="margin" if fast else "aligned",
                                  alignment_steps=alignment_steps)
        self.edge = PrintedEdge(graphic(), BLACK_M, .01)
        self.tags = DockTags({27: BLACK_M}, camera=self.camera, refine=True)
        loader = [str(pack/'lib/ld-linux-aarch64.so.1'), '--library-path', str(pack/'lib')]
        def command(cpus, *args):
            return (['taskset', '-c', cpus] if layout != 'default' else []) + loader + list(map(str, args))
        profile = pack/'profile'
        if compact:
            # A new posterior, not an equivalent implementation of the nominal profile.
            from shutil import copytree
            profile = copytree(profile, out.resolve()/'profile')
            cfg = profile/'estimator_config.yaml'
            data = cfg.read_text()
            for name, initial, value in (('max_clones', 11, 6), ('max_slam', 50, 32), ('num_pts', 200, 130)):
                key = f'\n{name}: {initial} '
                if data.count(key) != 1:
                    raise ValueError(f'unexpected profile for {name}')
                data = data.replace(key, f'\n{name}: {value} ')
            cfg.write_text(data)
        vio = command('4,5' if layout == 'E' else '4-6', pack/'bin/arm-observed', profile/'estimator_config.yaml', '--snapshots')
        rgb = command({'D':'7','E':'6'}.get(layout, '2,3'), pack/'bin/dart_rgb_stream', '--config', TOOLS/'simulation_green.conf', '--pixel-chroma')
        self.call = stack.enter_context(probe.probe_session(SimpleNamespace(out=out, threads=2), vio))
        self.detect = stack.enter_context(probe.pixel_session(rgb, backend='pixel-chroma'))
        self.last_imu = -1

    def tracking(self, j, bgr, scheduled):
        begin = clock()
        if begin-scheduled > DELIVERY_NS:
            return dict(expired=True), begin, begin
        stamp = synthetic_stamp(0, j, ORIGIN+j*10*STEP)
        if self.separate and j >= 420:
            light = dict(kind="inactive", xy=None)
        else:
            light = measure(self.detect, stamp, bgr[0] if isinstance(bgr, tuple) else bgr[300:780, 640:1280])
        light['horizontal_deg'] = None if light['xy'] is None else float(
            np.degrees(np.arctan((light['xy'][0]-319.5)/self.camera.fx)))
        row = dict(green=light, optical_frame=j*10)
        # The staged experiment only changes search scheduling. Frames outside
        # a task's active phase cannot supply a positive observation.
        park = j <= 82 and (not self.fast or j % 4 == 0)
        if not self.staged or j >= 420 or park:
            raw = bgr[2] if isinstance(bgr, tuple) else cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        if not self.staged or j >= 420:
            result = search_plate(self.plate, raw, self.camera, central=self.central and j < 518,
                                  edge=self.edge if j >= 525 else None, coarse=self.coarse)
            row['board'] = encode(result.selected)
            if result.partial is not None:
                row['strip_status'] = result.partial.status
        else:
            row['board'] = dict(status='unseen')
        if park:
            row['park'] = encode(self.tags.detect(raw, epoch=0, stamp_ns=stamp.timestamp_ns).observations[27])
        return row, begin, clock()

    def vio(self, j, bgr, imu, scheduled):
        begin = clock()
        if begin-scheduled > DELIVERY_NS:
            return dict(expired=True), begin, begin
        ts = ORIGIN+j*10*STEP
        end = j*10+1
        gray = bgr[1] if isinstance(bgr, tuple) else cv2.cvtColor(cv2.resize(bgr, (640, 480), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        quality = health(gray)
        isolated = self.isolate and 518 <= j < 525
        if isolated or quality['contrast'] < 6:
            return dict(seq=j, isolated=isolated, ts=ts, skipped=True, updated=False, state=None, imu_end_ns=ts+STEP,
                        **quality), begin, clock()
        count = end-self.last_imu
        if not 0 < count <= 128:
            raise BufferError('inertial backlog')
        head = bytearray(struct.pack('<qI', ts, count))
        for i in range(self.last_imu+1, end+1):
            head.extend(struct.pack('<q6d', ORIGIN+i*STEP, *imu[i]))
        reply = self.call((memoryview(head), memoryview(gray).cast('B')))
        row = snapshot(synthetic_stamp(0, j, ts), j, end+1, reply)
        self.last_imu = end
        row.update(quality, updated=probe.has_update(row), imu_end_ns=ts+STEP)
        return row, begin, clock()


class TimedObserver(Observer):
    """Feed the unchanged observer's event drain with actual finished rows."""
    def __init__(self, rig):
        self.rig = rig
        self.runtime = Perception(rig)
        self.initial = InertialStart()
        self.buffer, self.pending, self.masked_exposures = [], deque(), set()
        self.transform = self.frame = self.first_usable = None
        self.last_light_ns = self.last_bearing = None
        self.count = 0
        self.local = PlateLocal(rig, direct_graphic=True, plate_velocity=True)
        self.target = self.query = self.failure = None

    def update(self, i, imu, rows, independent=None):
        # Recorded mask and selection ticks, never a recorded position.
        now = ORIGIN+i*STEP
        optical = []
        masked = 5180 <= i < 5242
        for row in independent or ():
            if masked or 5180 <= row['optical_frame'] < 5242:
                continue
            if row['green']['xy'] is not None:
                self.last_light_ns = row['ts']
                self.last_bearing = row['green']['horizontal_deg']
            optical.append(dict(native=row, decision=dict(received_ns=now, status='optical_only')))
        for row in rows:
            if 518 <= row['seq'] < 525:
                self.masked_exposures.add(row['ts'])
            self.pending.append((now, row))
        packet = SimpleNamespace(index=i, imu=imu, down=None, bgr=None)
        estimate, status, events = self.process(packet, withhold=masked)
        self.buffer.clear()  # IMU batching is owned by the native worker.
        if independent is not None:
            # Perception.camera admitted each bias at that VIO packet's own
            # arrival. A later optical observation cannot re-date the bias.
            for event in events:
                if event['decision']['status'] == 'accepted':
                    bias = event['native']['state']
                    self.local.bias = np.r_[bias['bg'], bias['ba']]
            local_events = optical
        else:
            local_events = events
        details = {}
        state = None
        if self.failure is None:
            state, details = self.local.update(packet, estimate, status, local_events, self.target, masked=masked)
            if i >= 500 and state is None:
                self.failure = (i, details.get('reason', 'missing_state'))
            elif i >= 900 and self.transform is None:
                self.failure = (i, 'missing_visual_initialization')
            elif i in (4600, 4988, 5000):
                a = state.get('anchor')
                if not a or a['age_ns'] > 90_000_000:
                    self.failure = (i, 'missing_plate')
                else:
                    target = SimpleNamespace(position=np.array(a['p']), normal=np.array(a['n']))
                    if i == 4600:
                        self.target = target
                    elif i == 4988:
                        self.query = target
                    elif (np.linalg.norm(target.position-self.query.position) > .015 or
                          target.normal@self.query.normal < np.cos(np.radians(5))):
                        self.failure = (i, 'inconsistent_adoption')
                    else:
                        self.target = self.query
        return dict(usable=status['usable'], departure=status.get('departure_light'), stop=self.failure,
                    event=[e['decision']['status'] for e in events], detail=details,
                    state=state, target=None if self.target is None else vars(self.target))


def run(pack, images, out, frames, layout, staged, fast, prepared, separate, coarse, central, alignment_steps, compact, isolate, *, fault=None):
    cv2.setNumThreads(1)
    out.mkdir()
    rig = json.loads((pack/'optics.json').read_text())['mount']
    with (pack/'sensor_packets.jsonl').open() as fp:
        packets = [json.loads(line) for line in fp]
    imu = np.asarray([r['imu'] for r in packets])
    if (imu.shape != (6258, 6) or not np.isfinite(imu).all() or
            any(r['index'] != i or r['camera'] != (i % 10 == 0) for i, r in enumerate(packets))):
        raise ValueError('bad T28 source')
    if not 1 <= frames <= 625:
        raise ValueError('only delivered T28 frames')
    obs = TimedObserver(rig)
    with ExitStack() as stack:
        session = Vision(pack, stack, out, layout, staged, fast, separate, coarse, central, alignment_steps, compact, isolate)
        def pool(n, cpus):
            return stack.enter_context(ThreadPoolExecutor(n, initializer=pin, initargs=(cpus if layout != "default" else (),)))
        if prepared:
            src = pool(2, {4,5,6,7})  # Archive unpacking precedes the timed trial.
        else:
            src = pool(3, {0,1,2}) if layout == "D" else pool(2, {0,1})
        vi = pool(1, {4,5} if layout == 'E' else {4,5,6})
        tr = pool(1, {"D":{7},"E":{6}}.get(layout, {2,3}))
        if layout != "default":
            pin({"D":{3},"E":{7}}.get(layout, {0,1}))
        fp = stack.enter_context((out/'timing.jsonl').open('x'))
        states = stack.enter_context((out/'states.jsonl').open('x'))
        preload = clock()
        def submit(k):
            if prepared:
                return src.submit(prepare, images/f'front_{10*k:05d}.png', k, staged, fast)
            return src.submit(load, images/f'front_{10*k:05d}.png')
        pending = deque()
        delivered = {}
        window = frames if prepared else 36
        feed = {j: submit(j) for j in range(min(frames, window))}
        for item in feed.values():
            item.result()
        print('preload_s', (clock()-preload)*1e-9, 'prepared', prepared, flush=True)
        start = clock()+100_000_000
        print('start', start, layout, staged, fast, fault, flush=True)
        ticks = len(imu) if frames == 625 else frames*10+8
        overrun = 0
        for i in range(ticks):
            j, phase = divmod(i, 10)
            due = start+i*STEP
            if due > clock():
                sleep(max(0, due-clock())*1e-9)
            begin = clock()
            if phase == 0 and j < frames:
                promised = feed.pop(j)
                if j+window < frames:
                    feed[j+window] = submit(j+window)
                if not promised.done() or len(pending) >= 3:
                    overrun += 1
                    write(fp, seq=j, omitted='source' if not promised.done() else 'queue')
                    image = None
                else:
                    image, decode = promised.result()
                    if fault == 'black' and 525 <= j < 534:
                        image = obscured(image)
                    tf = tr.submit(session.tracking, j, image, due)
            if phase == 1 and j < frames and image is not None:
                scheduled = due-STEP
                vf = vi.submit(session.vio, j, image, imu, scheduled)
                pending.append((j, scheduled, decode, tf, vf))
            ready = []
            optical = [] if separate else None
            if separate:
                # Each serial worker returns rows in source order. Do not
                # make a fast VIO update wait behind a slow target search.
                for k, base, _, tj, vj in pending:
                    for job, route in ((vj, "vio"), (tj, "optical")):
                        if (k, route) in delivered or not job.done():
                            continue
                        row, _, end = job.result()
                        if end > due:
                            continue
                        timely = not row.get('expired') and max(clock(), due)-base <= DELIVERY_NS
                        delivered[k, route] = i if timely else None
                        if timely and route == 'vio':
                            ready.append(dict(**row, green=dict(xy=None)))
                        elif timely:
                            optical.append(dict(**row, ts=ORIGIN+k*10*STEP))
            while pending and pending[0][3].done() and pending[0][4].done():
                k, base, dec, tjob, vjob = pending[0]
                a, t0, t1 = tjob.result()
                b, v0, v1 = vjob.result()
                if max(t1, v1) > due or (separate and any((k, key) not in delivered for key in ("vio", "optical"))):
                    break
                pending.popleft()
                expired = a.get('expired') or b.get('expired') or max(clock(), due)-base > DELIVERY_NS
                admission = {}
                if separate:
                    admission = {key+'_tick': delivered.pop((k, key)) for key in ('vio','optical')}
                    expired = any(v is None for v in admission.values())
                write(fp, seq=k, scheduled=base, decode_ns=dec, tracking_start=t0, tracking_end=t1, **admission,
                      vio_start=v0, vio_end=v1, arrival=i, expired=bool(expired), optical=a, vio=b)
                if not expired and not separate:
                    ready.append(dict(**a, **b))
            result = obs.update(i, imu[i], ready, optical)
            write(states, i=i, late_ns=begin-due, finish_ns=clock()-due, **result)
        for k, base, dec, tjob, vjob in pending:
            a, t0, t1 = tjob.result()
            b, v0, v1 = vjob.result()
            write(fp, seq=k, scheduled=base, decode_ns=dec, tracking_start=t0, tracking_end=t1,
                  vio_start=v0, vio_end=v1, arrival=None, expired=True, optical=a, vio=b)
        print('finish', clock(), 'omitted', overrun, 'first failure', obs.failure, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('--frames', type=int, default=625)
    parser.add_argument('--layout', choices=['default', 'C', 'D','E'], default='default')
    parser.add_argument('--fast', action='store_true')
    parser.add_argument('--staged', action='store_true')
    parser.add_argument('--prepared', action='store_true')
    parser.add_argument('--separate', action='store_true')
    parser.add_argument('--coarse', action='store_true')
    parser.add_argument('--central', action='store_true')
    parser.add_argument('--alignment-steps', default=12, type=int)
    parser.add_argument('--compact', action='store_true')
    parser.add_argument('--isolate', action='store_true')
    parser.add_argument('--fault', choices=['black'])
    args = parser.parse_args()
    if args.separate and not args.fast:
        parser.error('independent arrival uses --fast')
    run(Path('pack').resolve(), Path('input/camera'), **vars(args))
