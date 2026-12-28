"""Build one fixed local target from *synchronised* independent camera poses.

The mobile light is deliberately absent. Output is a prediction in the current
camera frame, never a new pixel measurement. There is no flight interface.
"""
from collections import deque
from dataclasses import dataclass

import numpy as np

from .downward_flow import check_rotation
from .planar_target import Observation


@dataclass(frozen=True)
class AnchorPolicy:
    # Diagnostic study limits, not flight acceptance gates.
    hold_ns: int = 500_000_000
    window: int = 9
    minimum: int = 3
    translation_m: float = .055
    normal_deg: float = 12.
    max_depth_sensitivity_m: float = .04

    def __post_init__(self):
        if (type(self.hold_ns) is not int or self.hold_ns <= 0 or not 2 <= self.minimum <= self.window <= 64
                or not np.isfinite([self.translation_m, self.normal_deg, self.max_depth_sensitivity_m]).all()
                or min(self.translation_m, self.max_depth_sensitivity_m) <= 0 or not 0 < self.normal_deg < 90):
            raise ValueError("invalid anchor policy")


@dataclass(frozen=True)
class CameraPose:
    epoch: int
    stamp_ns: int
    p_wc: np.ndarray
    R_wc: np.ndarray

    def __post_init__(self):
        if (type(self.epoch) is not int or self.epoch < 0 or type(self.stamp_ns) is not int
                or self.stamp_ns < 0 or self.p_wc.shape != (3,) or not np.isfinite(self.p_wc).all()):
            raise ValueError("bad camera pose or clock")
        check_rotation(self.R_wc)


@dataclass(frozen=True)
class Prediction:
    status: str
    support: int
    age_ns: int | None = None
    position: np.ndarray | None = None
    normal: np.ndarray | None = None
    spread_m: float | None = None


class FixedReference:
    """Consensus in a single local VIO epoch with explicit reacquisition."""

    def __init__(self, epoch, policy=AnchorPolicy()):
        self.policy = policy
        self.epoch = epoch
        self.samples = deque(maxlen=policy.window)
        self.last_input = None

    def _consensus(self):
        points, normals = zip(*[(p, n) for _, p, n in self.samples])
        p = np.median(points, axis=0)
        n = np.mean(normals, axis=0)
        spread = float(np.max(np.linalg.norm(points-p, axis=1)))
        return p, n/np.linalg.norm(n), spread

    def observe(self, stamp_ns, pose: CameraPose, graphic: Observation):
        if (pose.epoch != self.epoch or stamp_ns != pose.stamp_ns
                or (self.last_input is not None and stamp_ns <= self.last_input)):
            raise ValueError("anchor requires matching epoch and ordered capture-time pose")
        self.last_input = stamp_ns
        if (graphic.status != "pose" or graphic.normal is None or graphic.position is None
                or graphic.depth_sensitivity_m is None or not np.isfinite(graphic.depth_sensitivity_m)
                or not 0 <= graphic.depth_sensitivity_m <= self.policy.max_depth_sensitivity_m):
            return "insufficient_geometry"
        check_rotation(graphic.R_cb)
        if (graphic.position.shape != (3,) or not np.isfinite(graphic.position).all()
                or graphic.position[2] <= 0 or graphic.normal @ graphic.position >= 0):
            raise ValueError("invalid board transform")
        p = pose.p_wc + pose.R_wc @ graphic.position
        n = pose.R_wc @ graphic.normal
        if self.samples and stamp_ns - self.samples[-1][0] > self.policy.hold_ns:
            self.samples.clear()
        if self.samples:
            origin, direction, _ = self._consensus()
            if (np.linalg.norm(p-origin) > self.policy.translation_m or
                    n@direction < np.cos(np.radians(self.policy.normal_deg))):
                if len(self.samples) >= self.policy.minimum:
                    return "inconsistent"
                self.samples.clear()
        self.samples.append((stamp_ns, p, n))
        return "acquiring" if len(self.samples) < self.policy.minimum else "accepted"

    def predict(self, pose: CameraPose):
        if pose.epoch != self.epoch or (self.last_input is not None and pose.stamp_ns < self.last_input):
            raise ValueError("prediction across epoch or from future observations")
        count = len(self.samples)
        if not count:
            return Prediction("unseen", 0)
        age = pose.stamp_ns - self.samples[-1][0]
        if age > self.policy.hold_ns:
            return Prediction("expired", count, age)
        if count < self.policy.minimum:
            return Prediction("acquiring", count, age)
        p, n, spread = self._consensus()
        return Prediction("projected", count, age, pose.R_wc.T @ (p-pose.p_wc),
                          pose.R_wc.T @ n, spread)
