"""Generated images, motion reference and IMU. Only pixels and sensor packets leave the renderer."""
from dataclasses import dataclass
import math

import cv2
import numpy as np

from rm27.perception.planar_target import Camera

ORIGIN = 10**9
STEP = 5_000_000
SHAPE = (480, 640)
SQUARE = np.array([[-.5, -.5, 0], [.5, -.5, 0], [.5, .5, 0], [-.5, .5, 0]])
# Research surrogate, not an official marker, board or camera calibration.
SIDE = .24
R_IC_LEVEL = np.array([[0., 0., 1.], [-1., 0., 0.], [0., -1., 0.]])
GRAVITY = np.array([0., 0., 9.81])


def rotation(x=0., y=0., z=0.):
    """Active Rz @ Ry @ Rx in radians."""
    sx, cx = math.sin(x), math.cos(x)
    sy, cy = math.sin(y), math.cos(y)
    sz, cz = math.sin(z), math.cos(z)
    return np.array([[cy*cz, sx*sy*cz-cx*sz, cx*sy*cz+sx*sz],
                     [cy*sz, sx*sy*sz+cx*cz, cx*sy*sz-sx*cz],
                     [-sy, sx*cy, cx*cy]])


def graphic(variant=0):
    # Non-repeating asymmetric artwork inside one continuous black frame.
    rng = np.random.default_rng(852+variant)
    tiles = rng.integers(0, 2, (10, 10), np.uint8)
    tiles[:4, :4] = 1
    tiles[1:3, 1:3] = 0
    tiles[6:, 8] = 1
    tiles[8, 5:] = 1
    return cv2.resize(14 + 218*np.pad(tiles, 1), (192, 192), interpolation=cv2.INTER_NEAREST)


def texture(seed, width=960, height=720):
    rng = np.random.default_rng(seed)
    base = np.zeros((height, width), np.float32)
    for scale, strength in ((1, 8), (4, 40), (12, 23), (36, 19)):
        a = rng.normal(0, strength, (height//scale, width//scale)).astype(np.float32)
        base += cv2.resize(a, (width, height), interpolation=cv2.INTER_LINEAR)
    return np.clip(base+103, 10, 203).astype(np.uint8)


def print_square(gray, image, corners):
    """Paint a finite plane with a white margin, clipping in the image plane."""
    n = len(image)
    src = ((SQUARE[:, :2] + .5)*n - .5).astype(np.float32)
    matrix = cv2.getPerspectiveTransform(src, corners.astype(np.float32))
    pad = n//8
    full = cv2.copyMakeBorder(image, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=244)
    margin = np.array([[1., 0., -pad], [0., 1., -pad], [0., 0., 1.]])
    extent = cv2.perspectiveTransform((src*1.25-n*.125)[None], matrix)[0]
    x, y, w, h = cv2.boundingRect(extent)
    left, top = max(0, x-2), max(0, y-2)
    roi = gray[top:max(0, y+h+2), left:max(0, x+w+2)]
    if not roi.size:
        return
    shift = np.array([[1., 0., -left], [0., 1., -top], [0., 0., 1.]])
    cv2.warpPerspective(full, shift @ matrix @ margin, roi.shape[::-1], dst=roi,
                        borderMode=cv2.BORDER_TRANSPARENT)


def distortion_map(camera):
    yy, xx = np.indices((camera.height, camera.width), np.float32)
    xy = np.stack((xx, yy), axis=-1)
    rays = cv2.undistortPoints(xy.reshape(-1, 2), camera.matrix,
                               camera.distortion, P=camera.matrix)
    return cv2.convertMaps(rays.reshape(xy.shape), None, cv2.CV_16SC2)


@dataclass(frozen=True)
class Motion:
    p: np.ndarray
    v: np.ndarray
    a: np.ndarray
    R: np.ndarray
    omega: np.ndarray


class Scene:
    """An IMU/camera rig looking forward and down in an abstract NWU room."""
    def __init__(self, seed, degraded, *, wide=False, pitch=12., side=SIDE, near_field=False):
        self.seed = seed
        self.degraded = degraded
        f = 320/math.tan(math.radians(56)) if wide else 400.
        self.camera = Camera(640, 480, f, f, 319.5, 239.5)
        self.R_ic = rotation(y=math.radians(pitch)) @ R_IC_LEVEL
        if not .02 <= side <= .3:
            raise ValueError("invalid motif side")
        self.side = side
        self.p_ic = np.array([.060, 0., .008]) if near_field else np.array([.038, 0., -.012])
        self.target = np.array([1.29, .15, -.25]) if near_field else np.array([2.12, .18, -.50])
        self.axes = rotation(y=math.radians(62.5)) @ R_IC_LEVEL
        self.art = graphic()
        self.back = texture(seed)
        self.near = texture(seed+89, 480, 360)
        self.rng = np.random.default_rng(seed+146)
        rng = np.random.default_rng(seed)
        self.scale = rng.uniform(.95, 1.06, 3)
        self.sign = 1 if rng.random() > .5 else -1
        self.gyro_bias = rng.normal(0, .001, 3)
        self.acc_bias = rng.normal(0, .014, 3)

    def _angles(self, u):
        a, b, c = self.scale
        return np.array([.057*(1-math.cos(2.2*u*a)),
                         .067*(1-math.cos(2.8*u*b)),
                         self.sign*.075*(1-math.cos(2.6*u*c))])

    def motion(self, stamp):
        u = (stamp - ORIGIN)*1e-9 - 2.5
        if u < 0:
            return Motion(np.zeros(3), np.zeros(3), np.zeros(3), np.eye(3), np.zeros(3))
        w = np.array([3.8, 2.9, 3.4])*self.scale
        amp = np.array([.415, .155, .105])
        p = amp*(1-np.cos(w*u))
        v = amp*w*np.sin(w*u)
        a = amp*w*w*np.cos(w*u)
        angles = self._angles(u)
        rates = (self._angles(u+1e-5)-self._angles(u-1e-5))/.00002
        roll, pitch, _ = angles
        omega = np.array([rates[0]-math.sin(pitch)*rates[2],
                          math.cos(roll)*rates[1]+math.sin(roll)*math.cos(pitch)*rates[2],
                          -math.sin(roll)*rates[1]+math.cos(roll)*math.cos(pitch)*rates[2]])
        return Motion(p, v, a, rotation(*angles), omega)

    def imu(self, stamp, rng):
        m = self.motion(stamp)
        gyro = m.omega + self.gyro_bias + rng.normal(0, .0024, 3)
        accel = m.R.T @ (m.a+GRAVITY) + self.acc_bias + rng.normal(0, .028, 3)
        return np.r_[gyro, accel]

    def camera_pose(self, stamp):
        m = self.motion(stamp)
        return m.p + m.R @ self.p_ic, m.R @ self.R_ic

    def geometry(self, stamp):
        p, R = self.camera_pose(stamp)
        return R.T @ (self.target-p), R.T @ self.axes

    def render(self, stamp):
        t = (stamp-ORIGIN)*1e-9
        camera = self.camera
        p, R = self.camera_pose(stamp)
        # Two static planes at distinct depths. Constants below map texture pixels to metres.
        def plane(img, center, size, background):
            h, w = img.shape
            A = np.column_stack((R_IC_LEVEL[:, 0]*(size/w), R_IC_LEVEL[:, 1]*(size/w),
                                 center - p - R_IC_LEVEL[:, 0]*size/2 - R_IC_LEVEL[:, 1]*size*h/(2*w)))
            matrix = camera.matrix @ R.T @ A
            if background is None:
                return cv2.warpPerspective(img, matrix, SHAPE[::-1], borderMode=cv2.BORDER_REFLECT)
            cv2.warpPerspective(img, matrix, SHAPE[::-1], dst=background,
                                borderMode=cv2.BORDER_TRANSPARENT)

        gray = plane(self.back, np.array([3.8, .1, -.35]), 7.6, None)
        plane(self.near, np.array([2., -1.18, -.47]), 1.25, gray)
        pos, axes = self.geometry(stamp)
        corners = camera.pixels(pos+self.side*SQUARE@axes.T)
        # Occlusion schedules affect the rendered inputs, never the detector.
        dark = self.degraded and 5.15 <= t < 5.45
        covered = self.degraded and (4.35 <= t < 4.65 or 5. <= t < 5.55 or 7.2 <= t < 8.2)
        if not covered:
            print_square(gray, self.art, corners)
        bgr = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        bulb = self.target + [.08, .23*math.sin(2.6*t), .42+.04*math.sin(3.9*t)]
        vec = R.T @ (bulb-p)
        uv = camera.pixels([vec])[0]
        radius = round(.034*camera.fx/vec[2])
        if not dark:
            cv2.circle(bgr, tuple(np.rint(uv).astype(int)), radius, (16, 240, 13), -1, cv2.LINE_AA)
            if self.degraded and 3.8 <= t < 4.7:
                bgr = cv2.convertScaleAbs(bgr, alpha=.46)
            if self.degraded and 6.05 <= t < 6.45:
                bgr = cv2.blur(bgr, (9, 3))
            bgr = cv2.GaussianBlur(bgr, (3, 3), .65)
            bgr = cv2.add(bgr, self.rng.integers(0, 5, bgr.shape, np.uint8))
        else:
            bgr.fill(12)
        visible = bool(not covered and (corners > 0).all() and (corners < (640, 480)).all())
        bulb_visible = bool(not dark and (uv >= radius).all() and (uv < (640-radius, 480-radius)).all())
        truth = dict(position=pos.tolist(), normal=(-axes[:, 2]).tolist(), center=camera.pixels([pos])[0].tolist(),
                     graphic=visible, lamp=uv.tolist() if bulb_visible else None, dark=dark)
        return bgr, truth


class Floor:
    """Downward optical-flow/range proxy. Its optics are not MTP-M2P calibration."""
    R_id = np.array([[0., -1., 0.], [-1., 0., 0.], [0., 0., -1.]])
    camera = Camera(160, 120, 120., 120., 79.5, 59.5)
    height = 1.32

    def __init__(self, scene):
        self.scene = scene
        self.wall = texture(scene.seed+331, 800, 800)
        self.rng = np.random.default_rng(scene.seed+790)

    def render(self, stamp):
        m = self.scene.motion(stamp)
        R = m.R @ self.R_id
        # Moving floor is a counterexample to trusting good texture alone.
        t = (stamp-ORIGIN)*1e-9
        moving = self.scene.degraded and 6.65 <= t < 7.15
        texture_loss = self.scene.degraded and 4.85 <= t < 5.55
        dropout = self.scene.degraded and 7.55 <= t < 7.85
        drift = np.clip((t-6.65)*.75, 0, .375) if self.scene.degraded else 0.
        center = np.array([drift, 0., -self.height])
        basis = self.R_id[:, :2] * .00625
        H = self.camera.matrix @ R.T @ np.column_stack((basis, center-m.p-400*basis.sum(axis=1)))
        floor = cv2.warpPerspective(self.wall, H, (160, 120), borderMode=cv2.BORDER_REFLECT)
        if texture_loss:
            floor.fill(100)
        floor = cv2.GaussianBlur(floor, (3, 3), .7)
        distance = (self.height+m.p[2]) / -R[2, 2] + self.rng.normal(0., .003)
        if dropout:
            distance = 0.
        label = "moving" if moving else "texture_loss" if texture_loss else "range_loss" if dropout else "static"
        return floor, distance, label
