"""IMU startup and explicit OpenVINS configuration of an experiment copy."""
import math

import numpy as np
from scipy.spatial.transform import Rotation

from ..scene import GRAVITY, STEP, rotation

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
