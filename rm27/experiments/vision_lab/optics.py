"""Registered synthetic full frames and the corresponding resampled rays."""
from dataclasses import asdict
import math

from rm27.perception.planar_target import Camera

PROFILES = {"ar0234": 92., "legacy112": 112.}


def front_camera(width, hfov):
    """Centred rectilinear 16:9 fixture. Passing a diagonal FOV here is invalid."""
    if type(width) is not int or width not in (640, 1280, 1920) or not 0 < hfov < 180:
        raise ValueError("expected a registered full-frame scale and horizontal angle")
    height = width*9//16
    focal = .5*width/math.tan(math.radians(hfov*.5))
    return Camera(width, height, focal, focal, width/2-.5, height/2-.5)


def registered(width, optics):
    if optics not in PROFILES:
        raise ValueError("unknown lens, refusing to infer field of view")
    return front_camera(width, PROFILES[optics])


def ar0234(width=1920):
    return registered(width, "ar0234")


def resize_profile(camera, width=640, height=480):
    """Same full rays after resampling, including the OpenCV pixel-centre offsets."""
    sx, sy = width/camera.width, height/camera.height
    return Camera(width, height, camera.fx*sx, camera.fy*sy, (camera.cx+.5)*sx-.5,
                  (camera.cy+.5)*sy-.5, camera.radtan)


def description(camera):
    if any(camera.radtan) or (camera.cx, camera.cy) != (camera.width/2-.5, camera.height/2-.5):
        raise ValueError("nominal field of view requires a centred undistorted lens")
    span = [camera.width/camera.fx, camera.height/camera.fy]
    h, v, d = (math.degrees(2*math.atan(.5*s)) for s in [*span, math.hypot(*span)])
    return dict(profile=asdict(camera), horizontal_deg=h, vertical_deg=v, diagonal_deg=d,
                calibration="nominal_pinhole_no_measured_distortion")
