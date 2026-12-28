"""Passive measurements of a fixed, square centre graphic. No light or vehicle input.

Pixels follow OpenCV (x right, y down), range is in metres. Board axes point
right, down and into the printed face. R_cb maps board vectors to camera axes.
A detected centre is usable as a pixel observation even if metric pose is unknown.
"""
from dataclasses import dataclass
import math

import cv2
import numpy as np


@dataclass(frozen=True)
class Camera:
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    radtan: tuple[float, ...] = (0., 0., 0., 0.)

    def __post_init__(self):
        if (type(self.width) is not int or type(self.height) is not int
                or self.width <= 0 or self.height <= 0 or self.fx <= 0 or self.fy <= 0
                or not (0 <= self.cx < self.width and 0 <= self.cy < self.height)
                or len(self.radtan) not in (4, 5)
                or not np.isfinite((self.fx, self.fy, self.cx, self.cy, *self.radtan)).all()):
            raise ValueError("invalid pinhole/radtan profile")

    @property
    def matrix(self):
        return np.array([[self.fx, 0., self.cx], [0., self.fy, self.cy], [0., 0., 1.]])

    @property
    def distortion(self):
        return np.asarray(self.radtan, dtype=float)

    def pixels(self, xyz):
        return cv2.projectPoints(np.asarray(xyz, dtype=float), np.zeros(3), np.zeros(3),
                                 self.matrix, self.distortion)[0].reshape(-1, 2)


@dataclass(frozen=True)
class Observation:
    status: str
    center: np.ndarray | None = None
    corners: np.ndarray | None = None
    correlation: float | None = None
    position: np.ndarray | None = None
    R_cb: np.ndarray | None = None
    rms_px: float | None = None
    depth_sensitivity_m: float | None = None

    @property
    def normal(self):
        return None if self.R_cb is None else -self.R_cb[:, 2]


UNIT = np.array([[-.5, -.5], [.5, -.5], [.5, .5], [-.5, .5]], np.float32)


def _homography(points, to):
    return cv2.getPerspectiveTransform(points.astype(np.float32), to.astype(np.float32))


def _center(corners, camera):
    # Averages of perspective-distorted corners do not give the square's centre.
    points = np.asarray(corners, dtype=float)
    if camera:
        points = cv2.undistortPoints(points, camera.matrix, camera.distortion).reshape(4, 2)
    c = _homography(UNIT, points)[:2, 2]
    return camera.pixels([[*c, 1.]])[0] if camera else c


def measure_square(corners, camera=None, side=None, correlation=None):
    """Use ordered, identity-verified corners. Side is the outer black edge in metres."""
    corners = np.ascontiguousarray(corners, dtype=np.float32)
    if corners.shape != (4, 2) or not np.isfinite(corners).all() or not cv2.isContourConvex(corners):
        raise ValueError("invalid square image geometry")
    if cv2.contourArea(corners, oriented=True) <= 0:
        raise ValueError("invalid winding")
    if side is not None and (type(side) not in (int, float) or not np.isfinite(side) or side <= 0):
        raise ValueError("invalid square side length")
    if camera and not _valid_quad(corners, (camera.height, camera.width)):
        if (corners < 3).any() or (corners >= (camera.width-3, camera.height-3)).any():
            return Observation("clipped")
        return Observation("insufficient_pixels", _center(corners, camera), corners, correlation)
    observation = Observation("pixel", _center(corners, camera), corners, correlation)
    if side is None or camera is None:
        return observation
    obj = np.column_stack((side * UNIT.astype(float), np.zeros(4)))
    return solve_plane(obj, observation, camera)


def solve_plane(obj, observation, camera):
    """Estimate a plane from matched metric points at Z=0. Accept no reflected solution."""
    corners = np.asarray(observation.corners, dtype=float, order="C")
    if (obj.shape != (len(corners), 3) or len(corners) < 4 or corners.shape != (len(corners), 2)
            or not np.isfinite(corners).all() or not np.isfinite(obj).all() or np.any(obj[:, 2])):
        raise ValueError("invalid plane correspondences")
    k, d = camera.matrix, camera.distortion
    _, rotations, positions, _ = cv2.solvePnPGeneric(obj, corners, k, d, flags=cv2.SOLVEPNP_IPPE)
    poses = []
    for rv, tv in zip(rotations, positions):
        if not np.isfinite([rv, tv]).all():
            continue
        axes = cv2.Rodrigues(rv)[0]
        p = tv.ravel()
        if np.min((obj @ axes.T + p)[:, 2]) <= 0 or axes[:, 2] @ p <= 0:
            continue
        projected, jac = cv2.projectPoints(obj, rv, tv, k, d)
        rms = np.sqrt(np.mean(np.sum((projected.reshape(-1, 2)-corners)**2, axis=1)))
        if np.isfinite(rms):
            poses.append((float(rms), p, axes, jac[:, :6]))
    poses.sort(key=lambda x: x[0])
    if not poses or poses[0][0] > 1.5:
        return observation
    rms, p, axes, jac = poses[0]
    # Local first-order sensitivity to 0.5 px corner noise, not calibrated confidence.
    if np.linalg.matrix_rank(jac) < 6:
        return observation
    sensitivity = float(.5 * np.linalg.norm(np.linalg.pinv(jac)[5]))
    status = "pose"
    if len(poses) > 1:
        other_rms, other_p, other_axes, _ = poses[1]
        if other_rms - rms < .4 and axes[:, 2] @ other_axes[:, 2] < math.cos(math.radians(8)):
            axes = None
            status = "ambiguous_normal"
            if np.linalg.norm(p-other_p) > max(.01, .015*p[2]):
                p = None
    return Observation(status, observation.center, observation.corners, observation.correlation,
                       p, axes, rms, sensitivity)


def _valid_quad(corners, shape):
    h, w = shape
    if (not np.isfinite(corners).all() or not (corners >= 3).all()
            or not (corners < (w-3, h-3)).all()):
        return False
    edges = np.linalg.norm(corners - np.roll(corners, 1, axis=0), axis=1)
    return (edges.min() >= 10 and edges.max() < 5 * edges.min()
            and cv2.isContourConvex(corners)
            and cv2.contourArea(corners, oriented=True) >= 220)


def _proposal_image(gray):
    """Keep fine edges unless high-frequency noise threatens contour extraction."""
    # Sample a diagonal high-pass response. A linear brightness ramp cancels.
    # The median limits the influence of corners in the graphic itself.
    response = (gray[:-1:4, :-1:4].astype(np.int16) + gray[1::4, 1::4]
                - gray[:-1:4, 1::4] - gray[1::4, :-1:4])
    return cv2.GaussianBlur(gray, (3, 3), .85) if np.median(abs(response)) >= 4 else gray


def quadrilaterals(gray):
    """Geometry proposals only. A quadrilateral alone cannot identify the target."""
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                   cv2.THRESH_BINARY_INV, 23, 8)
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    if len(contours) > 12000:
        raise OverflowError("fragmented image")
    count = 0
    for contour in contours:
        if len(contour) < 4 or cv2.contourArea(contour) < 200:
            continue
        poly = cv2.approxPolyDP(contour, .035*cv2.arcLength(contour, True), True)
        if len(poly) != 4:
            continue
        corners = poly.reshape(4, 2).astype(np.float32)
        if cv2.contourArea(corners, oriented=True) < 0:
            corners = corners[::-1].copy()
        if _valid_quad(corners, gray.shape):
            count += 1
            if count > 96:
                raise OverflowError("too many board candidates")
            yield corners


def quiet_zone_quads(gray):
    """A bright margin can localise a dark boundary without enumerating texture."""
    _, peak, _, _ = cv2.minMaxLoc(gray)
    binary = cv2.threshold(gray, round(.84*peak), 255, cv2.THRESH_BINARY)[1]
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    if len(contours) > 16000:
        raise OverflowError("fragmented quiet zone")
    proposals = 0
    for contour in contours:
        if len(contour) < 4 or cv2.contourArea(contour, oriented=True) < 220:
            continue
        poly = cv2.approxPolyDP(contour, .035*cv2.arcLength(contour, True), True)
        if len(poly) == 4:
            q = poly.reshape(4, 2).astype(np.float32)
            if _valid_quad(q, gray.shape):
                proposals += 1
                if proposals > 96:
                    raise OverflowError("too many board candidates")
                # Hole contours run on the outer side of a black edge.
                inward = q.mean(axis=0)-q
                yield q+inward/np.linalg.norm(inward, axis=1, keepdims=True)


class FixedGraphic:
    """Known artwork with its square outer boundary. No dimensions inferred from RGB."""

    def __init__(self, artwork, side_m=None, *, method="quad"):
        if (artwork.dtype != np.uint8 or artwork.ndim != 2 or artwork.shape[0] < 32
                or artwork.shape[0] != artwork.shape[1] or np.std(artwork) < 15):
            raise ValueError("expected a square grayscale template with contrast")
        if side_m is not None and (not np.isfinite(side_m) or side_m <= 0):
            raise ValueError("invalid graphic size")
        if method not in ("quad", "features", "aligned", "margin", "filtered"):
            raise ValueError("unknown matching method")
        self.side = side_m
        self.method = method
        self.align_template = method in ("aligned", "margin", "filtered")
        self.square = (UNIT + .5) * 64 - .5
        target = cv2.resize(artwork, (64, 64), interpolation=cv2.INTER_AREA)
        self.templates = [np.ascontiguousarray(np.rot90(target, k)) for k in range(4)]
        self.padded = cv2.copyMakeBorder(target, 6, 6, 6, 6, cv2.BORDER_CONSTANT, value=244)
        if method == "features":
            self.orb = cv2.ORB_create(nfeatures=650, scaleFactor=1.15, nlevels=8,
                                      edgeThreshold=10, patchSize=21, fastThreshold=12)
            self.features, self.desc = self.orb.detectAndCompute(artwork, None)
            self.boundary = (UNIT + .5) * len(artwork) - .5

    def _feature_quads(self, gray):
        if self.desc is None:
            return
        points, desc = self.orb.detectAndCompute(gray, None)
        if desc is None or len(desc) < 2:
            return
        matches = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(self.desc, desc, k=2)
        pairs = [a for a, b in matches if a.distance < .78*b.distance]
        if len(pairs) < 8:
            return
        src = np.float32([self.features[m.queryIdx].pt for m in pairs])
        dst = np.float32([points[m.trainIdx].pt for m in pairs])
        matrix, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 2.0, maxIters=500)
        if matrix is None or inliers.sum() < 8 or inliers.mean() < .5:
            return
        corners = cv2.perspectiveTransform(self.boundary[None], matrix)[0]
        if _valid_quad(corners, gray.shape):
            yield corners

    def _align(self, gray, q):
        # Optimise the whole graphic, including the printed quiet zone. Fitting
        # only four quantised corners causes large errors along the optical axis.
        square = self.square + 6
        H = _homography(square, q)
        patch = cv2.warpPerspective(gray, H, (76, 76), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        try:
            corr, refine = cv2.findTransformECC(
                self.padded, patch, np.eye(3, dtype=np.float32), cv2.MOTION_HOMOGRAPHY,
                (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 12, 1e-5), None, 5)
        except cv2.error:
            return None
        corners = cv2.perspectiveTransform(square[None], H @ refine)[0]
        if (not np.isfinite(corr) or corr < .78 or not _valid_quad(corners, gray.shape)
                or np.max(np.linalg.norm(corners-q, axis=1)) > 4.):
            return None
        return self._verify(gray, corners)

    def refine_verified(self, gray, corners):
        """Align an already-identified, ordered marker without changing its orientation."""
        if not _valid_quad(corners, gray.shape):
            return None
        result = self._align(gray, corners)
        if result is None or np.max(np.linalg.norm(result[1]-corners, axis=1)) > 4.:
            return None
        return result

    def _verify(self, gray, corners, *, proposal=False):
        patch = cv2.warpPerspective(gray, _homography(corners, self.square), (64, 64))
        if np.std(patch) < 18:
            return None
        scores = np.array([cv2.matchTemplate(patch, t, cv2.TM_CCOEFF_NORMED)[0, 0]
                           for t in self.templates])
        best = int(scores.argmax())
        cutoff = .54 if proposal and self.align_template else .72
        if scores[best] < cutoff or scores[best] - np.partition(scores, -2)[-2] < .09:
            return None
        return float(scores[best]), np.roll(corners, best, axis=0)

    def detect(self, gray, camera=None):
        if gray.ndim != 2 or gray.dtype != np.uint8 or min(gray.shape) < 32:
            raise ValueError("expected grayscale uint8 image")
        if camera and gray.shape != (camera.height, camera.width):
            raise ValueError("calibration resolution mismatch")
        if self.method == "features":
            proposals = self._feature_quads(gray)
        elif self.method == "margin":
            proposals = quiet_zone_quads(gray)
        else:
            # Suppress isolated sensor speckles before contour extraction only.
            # Verify identity and refine on the untouched full-resolution frame.
            image = _proposal_image(gray) if self.method == "filtered" else gray
            proposals = quadrilaterals(image)
        candidates = []
        try:
            for q in proposals:
                result = self._verify(gray, q, proposal=True)
                if result is not None and self.align_template:
                    result = self._align(gray, result[1])
                if result is not None:
                    candidates.append(result)
        except OverflowError:
            return Observation("overload")
        if not candidates:
            return Observation("unseen")
        candidates.sort(key=lambda x: -x[0])
        score, corners = candidates[0]
        for _, other in candidates[1:]:
            if np.max(np.linalg.norm(corners-other, axis=1)) > 4:
                return Observation("duplicate")
        if self.method == "quad":
            # Subpixel refinement only with bounded displacement and renewed identity.
            refined = cv2.cornerSubPix(gray, corners.copy(), (3, 3), (-1, -1),
                                       (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 15, .01))
            if np.max(np.linalg.norm(refined-corners, axis=1)) <= 2.5 and _valid_quad(refined, gray.shape):
                checked = self._verify(gray, refined)
                if checked is not None:
                    score, corners = checked
        return measure_square(corners, camera, self.side, score)
