"""Camera + IMU observer for the isolated hangar experiment. No model or ground-state input."""
from collections import deque
from dataclasses import asdict
import math
import struct
from types import SimpleNamespace

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

from rm27.perception.dock_tags import DockTags
from rm27.perception.graphic_strip import PrintedEdge
from rm27.perception.planar_target import FixedGraphic
from .estimate import Perception
from .green import green_session, measure, synthetic_stamp
from .native import docker, probe
from .optics import resize_profile
from .replay import encode, health, profile, snapshot
from .scale import BLACK_M
from .scene import Floor, GRAVITY, ORIGIN, STEP, graphic, rotation

RELEASE_TICK = 500  # 2.5 s at rest after the mechanical settle
DELAY = 50_000_000


class InertialStart:
    """Stationary, approximately level fixture, zero translational speed, arbitrary yaw.

    The initial coordinate frame takes aircraft heading as X. Bias calibration is
    conditional on that setup. It cannot determine absolute location or yaw.
    """
    def __init__(self):
        self.static = []
        self.bias = None
        self.p, self.v, self.R = np.zeros(3), np.zeros(3), np.eye(3)
        self.previous = None

    def update(self, index, imu):
        if index < RELEASE_TICK:
            self.static.append(imu)
        if index == RELEASE_TICK:
            readings = np.array(self.static)
            if np.max(readings[:, :3].std(axis=0)) > .025 or np.max(readings[:, 3:].std(axis=0)) > .2:
                raise ValueError("nonstationary initial readings")
            self.bias = readings.mean(axis=0)-np.r_[np.zeros(3), GRAVITY]
        if index > RELEASE_TICK:
            mean = .5*(self.previous+imu)-self.bias
            dt = STEP*1e-9
            half = Rotation.from_rotvec(mean[:3]*dt*.5).as_matrix()
            a = self.R@half@mean[3:]-GRAVITY
            self.p += dt*(self.v+.5*dt*a)
            self.v += dt*a
            self.R = self.R@half@half
        self.previous = imu.copy()

    def state(self):
        return dict(p=self.p.copy(), v=self.v.copy(), R=self.R.copy())

    def align(self, output):
        """Resolve only free translation and yaw between IMU and VIO. No scale fit."""
        delta = self.R@np.asarray(output["R"]).T
        Q = rotation(z=math.atan2(delta[1, 0]-delta[0, 1], delta[0, 0]+delta[1, 1]))
        return self.p-Q@output["p"], Q


STARTUPS = ("jerk", "parked", "parked_raw", "parked_clahe", "jerk_raw", "parked_imu_clahe")


def stationary_profile(text, policy):
    """Select the initial zero-velocity test in this private profile only."""
    # The upstream parser intentionally spells the YAML key 'multipler'.
    expected = {"try_zupt": "true", "zupt_only_at_beginning": "true", "zupt_max_velocity": "0.1",
                "zupt_max_disparity": "0.5", "zupt_chi2_multipler": "0"}
    if policy not in ("original", "inertial"):
        raise ValueError("unknown stationary policy")
    lines = text.splitlines(keepends=True)
    for field, value in expected.items():
        matches = [i for i, line in enumerate(lines) if line.lstrip().startswith(field+":")]
        if len(matches) != 1 or lines[matches[0]].split("#", 1)[0].strip() != f"{field}: {value}":
            raise ValueError(f"unexpected startup setting {field}")
        if policy == "inertial" and field in ("zupt_max_disparity", "zupt_chi2_multipler"):
            new = "0.0" if field == "zupt_max_disparity" else "1"
            i, = matches
            lines[i] = lines[i].replace(f"{field}: {value}", f"{field}: {new}", 1)
    return "".join(lines)


def configure_start(out, startup):
    """T14 copy only. Preserve the jerk-based setting for historical comparisons."""
    if startup == "jerk":
        return
    if startup not in STARTUPS:
        raise ValueError("unsupported initialization")
    path = out/"profile/estimator_config.yaml"
    text = path.read_text()
    if "_" in startup:
        # On dark rendered backgrounds global equalization amplifies sensor noise.
        method = "CLAHE" if startup.endswith("_clahe") else "NONE"
        old = 'histogram_method: "HISTOGRAM"'
        if text.count(old) != 1:
            raise ValueError("unexpected normalization configuration")
        text = text.replace(old, f'histogram_method: "{method}"')
    fields = ("try_zupt", "zupt_only_at_beginning") if startup.startswith("parked") else ()
    for field in fields:
        old = field+": false"
        if text.count(old) != 1:
            raise ValueError("unexpected startup configuration")
        text = text.replace(old, field+": true")
    if startup == "parked_imu_clahe":
        text = stationary_profile(text, "inertial")
    path.write_text(text)


class Observer:
    """Use one shared exposure. The tag, green light and fixed artwork are separate observations."""
    def __init__(self, stack, camera, R_ic, p_ic, binary, rgb, out, *, delay_ns=DELAY, startup="jerk",
                 lamp_crop=False, printed_edge=False):
        self.camera = camera
        self.vio_cam = resize_profile(camera)
        self.rig = dict(epoch=0, R_ic=R_ic.tolist(), p_ic=p_ic.tolist(),
                        flow_camera=asdict(Floor.camera), R_id=Floor.R_id.tolist())
        self.delay = delay_ns
        self.runtime = Perception(self.rig)
        self.initial = InertialStart()
        self.transform = None
        self.buffer = []
        self.pending = deque()
        self.masked_exposures = set()
        self.frame = None
        self.count = 0
        self.first_usable = None
        self.board = FixedGraphic(graphic(), BLACK_M, method="aligned")
        self.edge = PrintedEdge(graphic(), BLACK_M, .01) if printed_edge else None
        self.tags = DockTags({27: BLACK_M}, camera=camera, refine=True)
        self.light = stack.enter_context(green_session(rgb, "chroma"))
        profile(SimpleNamespace(camera=self.vio_cam, rig=self.rig), out)
        configure_start(out, startup)
        name, command = docker(binary, out, "--snapshots")
        self.call = stack.enter_context(probe.probe_session(SimpleNamespace(out=out, threads=2), command,
                                                            docker_name=name))
        self.last_light_ns = None
        self.last_bearing = None
        self.lamp_crop = lamp_crop
        if lamp_crop and (camera.width < 640 or camera.height < 480):
            raise ValueError("the native centre crop must fit the exposure")

    def image(self, index, t, bgr, reacquire=False):
        raw_gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        image = cv2.resize(bgr, (640, 480), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        stamp = synthetic_stamp(0, index//10, t)
        if self.lamp_crop:
            # This is an explicit directional prior. A crop is *not* full-FOV search.
            h, w = raw_gray.shape
            crop = bgr[h//2-240:h//2+240, w//2-320:w//2+320]
            pixel = measure(self.light, stamp, crop)
            pixel["window"] = [w//2-320, h//2-240, 640, 480]
            fx = self.camera.fx
        else:
            pixel = measure(self.light, stamp, image)
            fx = self.vio_cam.fx
        pixel["horizontal_deg"] = (None if pixel["xy"] is None else
                                   math.degrees(math.atan((pixel["xy"][0]-319.5)/fx)))
        optics = dict(green=pixel, board=encode(self.board.detect(raw_gray, self.camera)),
                      optical_frame=index)
        if reacquire and self.edge and optics["board"]["status"] == "unseen":
            edge = self.edge.detect(raw_gray, self.camera)
            optics["strip_status"] = edge.status
            if edge.status == "pose":
                optics["full_board"] = optics["board"]
                optics["board"] = encode(edge)
        # Decode the parking label at departure only. The moving beacon is never a plate fix.
        if index <= RELEASE_TICK+320:
            f = self.tags.detect(raw_gray, epoch=0, stamp_ns=t)
            optics["park"] = encode(f.observations[27])
        return stamp, gray, optics

    def track(self, t):
        stamp, gray, optics = self.frame
        quality = health(gray)
        if len(self.buffer) > 128:
            raise ValueError("camera interruption exceeds native packet capacity")
        if quality["contrast"] < 6:
            # Only uniform frames are excluded here. The parked scene has very
            # little spatial texture. Use the stricter gate for accepting updates.
            row = dict(seq=stamp.sequence, ts=stamp.timestamp_ns, imu=self.count, updated=False,
                       skipped=True, current_features=0, newest_feature_ns=-1, state=None)
        else:
            header = bytearray(struct.pack("<qI", stamp.timestamp_ns, len(self.buffer)))
            for ts, imu in self.buffer:
                header.extend(struct.pack("<q6d", ts, *imu))
            response = self.call((memoryview(header), memoryview(gray).cast("B")))
            row = snapshot(stamp, stamp.sequence, self.count, response)
            row["updated"] = probe.has_update(row)
            self.buffer.clear()
        row.update(quality, **optics, imu_end_ns=t)
        self.pending.append((stamp.timestamp_ns+self.delay, row))
        self.frame = None

    def process(self, packet, *, withhold=False, reacquire=False):
        i, imu = packet.index, packet.imu
        t = ORIGIN+i*STEP
        if i != self.count or not np.isfinite(imu).all():
            raise ValueError("invalid inertial stream")
        self.count += 1
        self.runtime.inertial(t, i, imu)
        if self.transform is None:
            self.initial.update(i, imu)
        self.buffer.append((t, imu))
        if self.frame is not None:
            self.track(t)
        events = []
        while self.pending and self.pending[0][0] <= t:
            _, row = self.pending.popleft()
            if row["green"]["xy"] is not None:
                self.last_light_ns = row["ts"]
                self.last_bearing = row["green"]["horizontal_deg"]
            masked = row["ts"] in self.masked_exposures
            self.masked_exposures.discard(row["ts"])
            if withhold or masked:
                event = dict(seq=row["seq"], received_ns=t, status="withheld", board="not_admitted")
            else:
                event = self.runtime.camera(t, row)
            events.append(dict(native=row, decision=event))
        if packet.bgr is not None:
            if withhold:
                self.masked_exposures.add(t)
            self.frame = self.image(i, t, packet.bgr, reacquire and not withhold)
        output = self.runtime.state(t)
        if i < RELEASE_TICK:
            return None, dict(phase="stationary", usable=False), events
        if output["usable"] and self.transform is None:
            self.transform = self.initial.align(output)
            self.first_usable = t
        if self.transform is None:
            estimate = self.initial.state()
            estimate.update(omega=imu[:3]-self.initial.bias[:3], source="inertial_start", anchor=None)
        elif output["usable"]:
            shift, Q = self.transform
            p = shift+Q@output["p"]
            R = Q@output["R"]
            estimate = dict(p=p, v=Q@output["v"], R=R, source="openvins_imu",
                            omega=imu[:3]-self.runtime.last["state"]["bg"], anchor=None)
            anchor = output["anchor"]
            if anchor["status"] == "projected":
                A = R@self.rig["R_ic"]
                estimate["anchor"] = dict(p=p+R@self.rig["p_ic"]+A@anchor["position"],
                                          n=A@anchor["normal"], age_ns=anchor["age_ns"],
                                          support=anchor["support"], spread_m=anchor["spread_m"])
        else:
            estimate = None
        status = dict(usable=output["usable"], reasons=output["reasons"], age_ms=output.get("age_ms"),
                      tag_or_lamp_not_used_for_metric_anchor=True,
                      departure_light=bool(self.last_light_ns is not None and abs(self.last_bearing) < 8.
                                           and t-self.last_light_ns <= 150_000_000),
                      green_age_ms=None if self.last_light_ns is None else (t-self.last_light_ns)*1e-6)
        if packet.down is not None:
            status["flow"] = self.runtime.downward(output, packet.down, packet.range_m)
        return estimate, status, events
