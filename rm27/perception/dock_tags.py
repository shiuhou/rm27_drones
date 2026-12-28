"""Known AprilTags on the parking deck. Diagnostic pixels/pose only, no control output."""
from collections import Counter
from dataclasses import dataclass

import cv2
import numpy as np

from .planar_target import Camera, FixedGraphic, Observation, UNIT, measure_square, solve_plane

FAMILIES = ("16h5", "25h9", "36h10", "36h11")


@dataclass(frozen=True)
class TagFrame:
    epoch: int
    stamp_ns: int
    family: str
    decoded: tuple[int, ...]
    observations: dict[int, Observation]


class DockTags:
    """One ordered mono stream. Unknown IDs never substitute for a missing parking slot.

    Sizes are outer black edges, excluding the white quiet zone. None means
    unmeasured size and suppresses metric output. Use new instances after a reset.
    """
    def __init__(self, sizes_m: dict[int, float | None], *, family="36h11",
                 camera: Camera | None = None, epoch=0, refine=False):
        if family not in FAMILIES:
            raise ValueError("unknown AprilTag family")
        if type(epoch) is not int or epoch < 0 or not sizes_m:
            raise ValueError("need an epoch and at least one expected ID")
        self.family = family
        self.camera = camera
        self.epoch = epoch
        ar = cv2.aruco
        self.dictionary = ar.getPredefinedDictionary(getattr(ar, "DICT_APRILTAG_"+family))
        for ident, side in sizes_m.items():
            if type(ident) is not int or not 0 <= ident < len(self.dictionary.bytesList):
                raise ValueError("ID out of family range")
            if side is not None and (type(side) not in (float, int) or not np.isfinite(side) or side <= 0):
                raise ValueError("invalid tag side")
        self.sizes = dict(sizes_m)
        self.art = ({i: FixedGraphic(ar.generateImageMarker(self.dictionary, i, 192))
                     for i in sizes_m} if refine else {})
        parameters = ar.DetectorParameters()
        parameters.cornerRefinementMethod = ar.CORNER_REFINE_SUBPIX
        parameters.minMarkerPerimeterRate = .018
        parameters.minDistanceToBorder = 3
        self.detector = ar.ArucoDetector(self.dictionary, parameters)
        self.last = None

    def detect(self, gray, *, epoch, stamp_ns):
        if (type(epoch) is not int or epoch != self.epoch or type(stamp_ns) is not int or stamp_ns < 0
                or (self.last is not None and stamp_ns <= self.last)):
            raise ValueError("parking frame epoch or timestamp mismatch")
        if gray.dtype != np.uint8 or gray.ndim != 2 or min(gray.shape) < 32:
            raise ValueError("expected grayscale uint8")
        if self.camera and gray.shape != (self.camera.height, self.camera.width):
            raise ValueError("camera resolution mismatch")
        corners, ids, _ = self.detector.detectMarkers(gray)
        self.last = stamp_ns
        decoded = tuple(map(int, ids.ravel())) if ids is not None else ()
        counts = Counter(decoded)
        observations = {}
        for ident, size in self.sizes.items():
            if counts[ident] != 1:
                obs = Observation("duplicate" if counts[ident] else "unseen")
            else:
                q = corners[decoded.index(ident)].reshape(4, 2)
                corrected = None
                if ident in self.art:
                    corrected = self.art[ident].refine_verified(gray, q)
                if corrected is None:
                    obs = measure_square(q, self.camera, size)
                else:
                    correlation, fitted = corrected
                    obs = measure_square(fitted, self.camera, size, correlation)
            observations[ident] = obs
        return TagFrame(epoch, stamp_ns, self.family, decoded, observations)

    def localise(self, frame: TagFrame, layout):
        """Joint fit using measured tag centres in a common right/down deck frame.

        Layout axes are the same as every print. Never changes 'unseen' or
        'duplicate' at an individual ID. A missing tag is not counted as decoded.
        """
        if (frame.epoch != self.epoch or frame.stamp_ns != self.last or frame.family != self.family
                or set(frame.observations) != set(self.sizes)):
            raise ValueError("stale or unrelated tag frame")
        if self.camera is None or any(self.sizes.get(i) is None for i in layout):
            return Observation("uncalibrated")
        points, pixels = [], []
        for ident, center in layout.items():
            center = np.asarray(center, dtype=float)
            if center.shape != (2,) or not np.isfinite(center).all():
                raise ValueError("invalid centre map")
            obs = frame.observations[ident]
            if obs.status == "duplicate":
                return Observation("duplicate")
            if obs.corners is None or obs.status == "insufficient_pixels":
                continue
            points.append(center+self.sizes[ident]*UNIT.astype(float))
            pixels.append(obs.corners)
        if len(points) < 2:
            return Observation("insufficient_tags")
        xy = np.vstack(points)
        obj = np.column_stack((xy, np.zeros(len(xy))))
        measured = Observation("inconsistent_geometry", corners=np.vstack(pixels))
        return solve_plane(obj, measured, self.camera)
