"""Offline bridge between Tracking pinhole-5 and a shared, rectified pinhole frame.

One native BGR input, one remap before the fork. Keep the Tracking export and
its physical-validation limitation. No inferred timing, rig pose or authorization.
"""
from dataclasses import replace

import cv2
import numpy as np

from rm27.perception.planar_target import Camera
from .optics import resize_profile


class Rectifier:
    """Build once per optical mode. A change of K must start a new stream."""

    @classmethod
    def from_tracking(cls, path, image_size, *, target=None):
        from rm27_tracking.calibrate import load_calibration
        data = load_calibration(path, image_size)
        k = data["camera_matrix"]
        raw = Camera(*image_size, k[0][0], k[1][1], k[0][2], k[1][2],
                     tuple(data["distortion_coefficients"]))
        return cls(raw, target=target)

    def __init__(self, raw, *, target=None):
        self.raw = raw
        self.full = replace(raw, radtan=(0.,)*4) if target is None else target
        shape = raw.width, raw.height
        if ((self.full.width, self.full.height) != shape or len(self.full.radtan) != 4
                or any(self.full.radtan)):
            raise ValueError("need an undistorted full-resolution target with four zero coefficients")
        # No implicit zoom, crop, or extrapolation. The chosen rays must have
        # real source support, including at the edges of the nominal 92° view.
        x, y = cv2.initUndistortRectifyMap(raw.matrix, raw.distortion, None,
                                          self.full.matrix, shape, cv2.CV_32FC1)
        for m, n in ((x, raw.width), (y, raw.height)):
            if not np.isfinite(m).all() or m.min() < -1e-4 or m.max() > n-1+1e-4:
                raise ValueError("rectified view extends outside the calibrated source")
        # A low checkerboard RMS at the centre can hide a folded edge map.
        xu, yu = np.diff(x, axis=1)[:-1], np.diff(y, axis=1)[:-1]
        xv, yv = np.diff(x, axis=0)[:, :-1], np.diff(y, axis=0)[:, :-1]
        if np.any(xu*yv - yu*xv <= 0):
            raise ValueError("folded or degenerate rectification map")
        self._maps = cv2.convertMaps(x, y, cv2.CV_16SC2)
        self.vio = resize_profile(self.full)

    def bgr(self, image):
        if (not isinstance(image, np.ndarray) or image.dtype != np.uint8
                or image.shape != (self.raw.height, self.raw.width, 3)):
            raise ValueError("expected native BGR8 at the calibrated resolution")
        return cv2.remap(image, *self._maps, interpolation=cv2.INTER_LINEAR)


class RectifiedSource:
    """Feed run_shared one corrected BGR frame with the original source identity."""

    def __init__(self, source, rectifier):
        self.source = source
        self.rectifier = rectifier

    def __iter__(self):
        for frame in self.source:
            yield replace(frame, image=self.rectifier.bgr(frame.image))

    def close(self):
        self.source.close()
