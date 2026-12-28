"""Passive flat-floor optical flow diagnostic. No estimator or velocity feedback."""

from dataclasses import dataclass

import cv2
import numpy as np

from .planar_target import Camera


def check_rotation(matrix):
    if (matrix.shape != (3, 3) or not np.isfinite(matrix).all()
            or abs(np.linalg.det(matrix)-1) > 1e-5
            or np.linalg.norm(matrix.T@matrix - np.eye(3)) > 1e-5):
        raise ValueError("invalid proper rotation")


@dataclass(frozen=True)
class Flow:
    status: str
    tracks: int = 0
    velocity_xy: np.ndarray | None = None
    scatter_m_s: float | None = None


class DownwardFlow:
    """Estimate interval-mean XY velocity from two images, camera rotations and slant ranges.

    R_wd rotates down-camera rays into the gravity-aligned position frame (+Z up).
    Coherent motion of the ground can pass all image checks. Compare separately
    with a same-interval velocity source. No accepted flow is fed back to VIO.
    """

    def __init__(self, camera: Camera, epoch: int, max_interval_ns=40_000_000):
        self.camera = camera
        self.epoch = epoch
        self.limit = max_interval_ns
        self.previous = None
        self.stamp = None

    def _points(self, px, R, height):
        uv = cv2.undistortPoints(px, self.camera.matrix, self.camera.distortion).reshape(-1, 2)
        rays = np.column_stack((uv, np.ones(len(px)))) @ R.T
        if np.any(rays[:, 2] > -.2):
            return None
        return rays[:, :2] * (-height / rays[:, 2:3])

    def observe(self, epoch, stamp_ns, image, range_m, R_wd):
        if (epoch != self.epoch or type(stamp_ns) is not int or stamp_ns < 0 or
                (self.stamp is not None and stamp_ns <= self.stamp)):
            self.previous = None
            raise ValueError("optical flow epoch or clock changed")
        self.stamp = stamp_ns
        last, self.previous = self.previous, None
        check_rotation(R_wd)
        if image.dtype != np.uint8 or image.shape != (self.camera.height, self.camera.width):
            raise ValueError("flow calibration mismatch")
        if not np.isfinite(range_m) or not .1 < range_m < 5 or R_wd[2, 2] > -.6:
            return Flow("range_or_tilt")
        if np.std(image) < 4:
            return Flow("texture")
        height = -range_m * R_wd[2, 2]
        self.previous = (stamp_ns, image.copy(), R_wd.copy(), height)
        if last is None or stamp_ns-last[0] > self.limit:
            return Flow("warmup")
        t, old, R, h = last
        points = cv2.goodFeaturesToTrack(old, 64, .03, 9, blockSize=5)
        if points is None or len(points) < 10:
            return Flow("texture")
        criteria = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 15, .01)
        lk = dict(winSize=(15, 15), maxLevel=2, criteria=criteria)
        new, a, _ = cv2.calcOpticalFlowPyrLK(old, image, points, None, **lk)
        back, b, _ = cv2.calcOpticalFlowPyrLK(image, old, new, None, **lk)
        valid = ((a & b).ravel() > 0) & (np.linalg.norm(back-points, axis=2).ravel() < .65)
        valid &= (new[:, 0] >= 1).all(axis=1) & (new[:, 0] < np.array(image.shape[::-1])-1).all(axis=1)
        n = int(valid.sum())
        if n < 10:
            return Flow("correspondence", n)
        first = self._points(points[valid], R, h)
        second = self._points(new[valid], R_wd, height)
        if first is None or second is None:
            return Flow("horizon", n)
        speed = (first - second) * (1e9/(stamp_ns-t))
        v = np.median(speed, axis=0)
        scatter = float(np.median(np.linalg.norm(speed-v, axis=1)))
        if not np.isfinite(scatter) or scatter > .18:
            return Flow("scatter", n)
        return Flow("observed", n, v, scatter)
