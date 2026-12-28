"""Clipped near view of a known square print with a measured white border.

For reacquisition, not initialization. Metric correspondences must come from
the current exposure. The caller owns the epoch, age and previous identity.
"""
import cv2
import numpy as np

from .planar_target import Observation, solve_plane


def _end(poly, start, step, direction):
    """Join short raster stair-steps. The next vertex must be on the actual side."""
    dx, dy = direction
    end = poly[start]
    for j in (1, 2):
        nxt = poly[(start+j*step) % len(poly)]
        ex, ey = nxt-end
        # approxPolyDP can place each end up to 2.25 px from the same line.
        if not (0 < ex*step/dx < .25 and abs(ey-ex*dy/dx) < 4.5):
            return end, nxt
        end = nxt
    return end, poly[(start+3*step) % len(poly)]


def _segments(gray):
    # Find long opposite-contrast edges. Retain their winding. Neither the frame
    # edge nor an arbitrary image crop supplies a physical correspondence.
    contours = cv2.findContours(cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1],
                                cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]
    if len(contours) > 8000:
        return
    h, w = gray.shape
    outer, inner = [], []
    for contour in contours:
        if cv2.boundingRect(contour)[2] < w*.09:
            continue
        poly = cv2.approxPolyDP(contour, 2.25, True).reshape(-1, 2)
        for i, (a, b) in enumerate(zip(poly, np.roll(poly, -1, axis=0))):
            dx, dy = b-a
            if abs(dx) < w*.09 or abs(dy) > .4*abs(dx):
                continue
            start, before = _end(poly, i, -1, (dx, dy))
            end, after = _end(poly, (i+1) % len(poly), 1, (dx, dy))
            if np.minimum(start, end).min() < 9 or np.any(np.maximum(start, end) >= (w-9, h-9)):
                continue
            if dx < 0:
                outer.append(np.array([end, start]))
            else:
                inner.append((np.array([start, end]), np.array([before, after])))
    if len(outer)*len(inner) > 160:
        return
    for a in outer:
        span = a[1, 0]-a[0, 0]
        for b, lower in inner:
            if not .68 < (b[1, 0]-b[0, 0])/span < .99:
                continue
            if abs(np.mean(b[:, 0]-a[:, 0])) > .08*span:
                continue
            if np.abs(b[0]-b[1]-(a[0]-a[1]))[1] > .04*span:
                continue
            if np.min(b[:, 1]-a[:, 1]) < 7 or np.max(b[:, 1]-a[:, 1]) > .22*span:
                continue
            yield np.float32([*a, *b]), lower


def _side_seed(camera, endpoints, lower, width):
    """The two side lines meet at the board's vertical vanishing point."""
    if np.min(lower[:, 1]-endpoints[:, 1]) < 32:
        return None
    rays = cv2.undistortPoints(np.vstack((endpoints, lower)).astype(float),
                               camera.matrix, camera.distortion).reshape(4, 2)
    rays = np.c_[rays, np.ones(4)]
    lines = np.cross(rays[:2], rays[2:])
    y = np.cross(*lines)
    size = np.linalg.norm(y)
    if size < 1e-9:
        return None
    y /= size
    if y[1] < rays[0, 1]*y[2]:
        y *= -1
    # The known horizontal edge is perpendicular to the inferred side direction.
    a, b = rays[:2]@y
    if a*b <= 0 or min(abs(a), abs(b)) < .15:
        return None
    edge = np.abs(np.array([b, a]))[:, None]*rays[:2]
    edge *= width/np.linalg.norm(edge[1]-edge[0])
    x = (edge[1]-edge[0])/width
    R = np.column_stack((x, y, np.cross(x, y)))
    return R, np.mean(edge, axis=0)+width*.5*y


def _features(gray):
    corners = cv2.goodFeaturesToTrack(gray, 160, .13, 7, blockSize=5)
    if corners is None:
        return np.empty((0, 2), np.float32)
    return cv2.cornerSubPix(gray, corners, (4, 4), (-1, -1),
                            (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 20, .01)).reshape(-1, 2)


class PrintedEdge:
    """Look for both top corners, their border and actual interior artwork."""

    def __init__(self, artwork, black_m, margin_m):
        if (not np.isfinite((black_m, margin_m)).all() or black_m <= 0
                or not .08 <= margin_m/black_m <= .18 or artwork.ndim != 2
                or artwork.dtype != np.uint8 or min(artwork.shape) < 48
                or len(artwork) != artwork.shape[1] or artwork.std() < 20):
            raise ValueError("expected known high contrast square with measured quiet zone")
        self.side = black_m
        a, b = black_m*.5+margin_m, black_m*.5
        self.top = np.array([[-a, -a, 0.], [a, -a, 0.], [-b, -b, 0.], [b, -b, 0.]])
        # The perimeter of the white margin often falls behind the physical
        # rim. Use it for a seed only. Every fitted point below is on the ink.
        binary = cv2.resize(artwork, (192, 192), interpolation=cv2.INTER_NEAREST)
        internal = ((_features(binary).astype(float)+.5)/192.-.5)*black_m
        self.landmarks = np.c_[internal, np.zeros(len(internal))]
        # Hold out interior pixel values from the corner fit.
        n = 48
        ys, xs = np.mgrid[4:n-4, 4:n-4]
        self.probes = np.c_[((xs.ravel()+.5)/n-.5)*black_m, ((ys.ravel()+.5)/n-.5)*black_m,
                            np.zeros(xs.size)]
        patch = cv2.resize(artwork, (n, n), interpolation=cv2.INTER_AREA)
        self.labels = np.stack([np.rot90(patch, i)[ys, xs].ravel() for i in range(4)]).astype(float)

    def _score(self, gray, camera, pose):
        points = self.probes@pose.R_cb.T+pose.position
        uv = camera.pixels(points).astype(np.float32)
        use = ((points[:, 2] > .005) & (uv.min(axis=1) >= 4) &
               (uv[:, 0] < camera.width-4) & (uv[:, 1] < camera.height-4))
        # Both dark and bright internal patches across a wide area are required.
        if (use.sum() < 125 or np.ptp(self.probes[use, 0]) < .65*self.side
                or np.ptp(self.probes[use, 1]) < .06*self.side):
            return None
        pixels = cv2.remap(gray, uv[use, None, :], None, cv2.INTER_LINEAR).ravel()
        patterns = self.labels[:, use]
        if pixels.std() < 30 or np.min(patterns.std(axis=1)) < 20:
            return None
        score = np.corrcoef(np.vstack((pixels, patterns)))[0, 1:]
        if score[0] < .86 or score[0]-max(score[1:]) < .22:
            return None
        return float(score[0])

    def detect(self, gray, camera):
        if gray.dtype != np.uint8 or gray.shape != (camera.height, camera.width):
            raise ValueError("expected full-resolution camera plane")
        found = []
        for k, (corners, lower_sides) in enumerate(_segments(gray)):
            if k >= 12:
                return Observation("clutter")
            refined = cv2.cornerSubPix(gray, corners.copy(), (6, 6), (-1, -1),
                                       (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 25, .01))
            seed = _side_seed(camera, refined[2:], lower_sides, self.side)
            if seed is None:
                ok, rv, tv = cv2.solvePnP(self.top, refined, camera.matrix, camera.distortion,
                                           flags=cv2.SOLVEPNP_ITERATIVE)
                if not ok:
                    continue
                seed = cv2.Rodrigues(rv)[0], tv[:, 0]
            Q, origin = seed
            if not .005 < origin[2] < .5:
                continue
            initial = self.landmarks@Q.T+origin
            uv = camera.pixels(initial)
            h, w = gray.shape
            span = refined[3, 0]-refined[2, 0]
            valid = ((initial[:, 2] > .005) & (uv.min(axis=1) > 7)
                     & (uv[:, 0] < w-7) & (uv[:, 1] < h-7))
            if valid.sum() < 4:
                continue
            lower = max(0, int(refined[:, 1].min())-10)
            landmarks = _features(gray[lower:])+[0, lower]
            distances = np.linalg.norm(uv[valid, None]-landmarks, axis=2)
            if not len(landmarks):
                continue
            nearest = distances.argmin(axis=1)
            ix = ((distances.min(axis=1) < min(25., .035*span))
                  & (distances.argmin(axis=0)[nearest] == np.arange(valid.sum())))
            if ix.sum() < 4:
                continue
            obj = np.concatenate((self.top[2:], self.landmarks[valid][ix]))
            pixels = np.vstack((refined[2:], landmarks[nearest[ix]]))
            plane, mask = cv2.findHomography(obj[:, :2], pixels, cv2.RANSAC, 1.8, maxIters=80)
            if plane is None or mask is None or mask.sum() < 6 or not np.isfinite(plane).all():
                continue
            # Some OpenCV builds report an inlier mask from before refinement.
            # Require both physical top corners under the final transform.
            predicted = cv2.perspectiveTransform(obj[None, :, :2], plane)[0]
            valid = np.linalg.norm(predicted-pixels, axis=1) <= 1.8
            if valid.sum() < 6 or not valid[:2].all() or np.ptp(obj[valid, 1]) < self.side*.07:
                continue
            fit = solve_plane(obj[valid], Observation("strip", corners=pixels[valid]), camera)
            if (fit.status != "pose" or fit.position[2] < .01 or fit.position[2] > .45
                    or fit.rms_px > 1. or fit.depth_sensitivity_m > .005):
                continue
            score = self._score(gray, camera, fit)
            if score is None:
                continue
            pixel = camera.pixels(fit.position[None])[0]
            found.append(Observation("pose", pixel, fit.corners, score, fit.position, fit.R_cb,
                                     fit.rms_px, fit.depth_sensitivity_m))
        if len(found) != 1:
            return Observation("ambiguous_strip" if found else "unverified_strip")
        return found[0]
