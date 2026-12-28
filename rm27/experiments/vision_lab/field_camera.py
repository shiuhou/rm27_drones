"""Private full-scene optical fixture. No simulation state is returned to a detector.

Both the 80 mm tag and surrogate are depth-tested prints. Their corners, mask and
range are renderer-only diagnostics. No slot, aircraft or plate collision is edited.
"""
from dataclasses import dataclass
import math

import cv2
import mujoco as mj
import numpy as np

from .facility import DOCK
from .scale import BLACK_M, TAG_IDS, tag_image
from .scene import Floor, R_IC_LEVEL, SQUARE, graphic, rotation

FRONT = np.array([.060, 0., .008])
# Hypothetical separate lens only. Do not treat a flow module as a video camera.
DOWN = np.array([0., 0., -.029])
NEAR, FAR = .004, 65.


def optical(pitch_deg):
    return rotation(y=math.radians(pitch_deg)) @ R_IC_LEVEL


@dataclass
class Print:
    name: str
    center: np.ndarray
    R: np.ndarray
    artwork: np.ndarray
    black_m: float = BLACK_M

    def paint(self, camera, rgb, depth, origin, axes):
        """Supersample a printed decal. The underlying mesh, rim and drone occlude it."""
        center = axes.T @ (self.center-origin)
        R = axes.T @ self.R
        # A physical tag is only visible from the printed side.
        if R[:, 2]@center <= 0:
            return {"status": "back"}
        points = center + 1.25*self.black_m*SQUARE@R.T
        if np.max(points[:, 2]) <= NEAR:
            return {"status": "behind"}
        h, w = depth.shape
        if np.min(points[:, 2]) < NEAR:
            x0, y0, x1, y1 = 0, 0, w, h
        else:
            outer = camera.pixels(points)
            x0, y0 = np.maximum(0, np.floor(outer.min(axis=0)-1).astype(int))
            x1, y1 = np.minimum((w, h), np.ceil(outer.max(axis=0)+2).astype(int))
        if x0 >= x1 or y0 >= y1:
            return {"status": "outside"}
        # Inverse project pixels to the plane so a near-clipped decal cannot wrap.
        xs = (np.arange(x0, x1)-camera.cx)/camera.fx
        ys = (np.arange(y0, y1)-camera.cy)[:, None]/camera.fy
        denom = R[0, 2]*xs+R[1, 2]*ys+R[2, 2]
        z = (R[:, 2]@center)/np.maximum(denom, 1e-12)
        clear = (z >= NEAR) & (z <= FAR) & (z <= depth[y0:y1, x0:x1]+.0007)
        if not clear.any():
            return {"status": "occluded"}
        n = len(self.artwork)
        pad = n//8
        full = cv2.copyMakeBorder(self.artwork, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=244)
        H = camera.matrix @ np.column_stack((R[:, :2]*(self.black_m/n),
                           center-R[:, :2].sum(axis=1)*(self.black_m/n)*(.5*len(full)-.5)))
        A = np.array([[2., 0, .5-2*x0], [0, 2., .5-2*y0], [0., 0., 1.]])
        # Input is opaque and monochrome. Negative values mean outside the decal.
        uv = cv2.warpPerspective(full.astype(np.int16), A@H, (2*(x1-x0), 2*(y1-y0)),
                                 flags=cv2.INTER_NEAREST, borderValue=-1)
        value = cv2.resize(uv, (x1-x0, y1-y0), interpolation=cv2.INTER_AREA)
        valid = clear & (value >= 0)
        roi = rgb[y0:y1, x0:x1]
        roi[valid] = value[valid, None]
        return dict(status="painted" if valid.any() else "occluded", pixels=int(valid.sum()),
                    coverage=float(valid.sum()/max(1, (value >= 0).sum())),
                    depth_m=float(center[2]))


def prints(data, target, ids=TAG_IDS, board=True):
    result = []
    for i, ident in enumerate(ids, 1):
        site = data.site(f"{DOCK}_slot_{i}")
        result.append(Print(str(ident), site.xpos.copy(),
                            site.xmat.reshape(3, 3) @ Floor.R_id, tag_image(ident)))
    if board:
        axes = np.array([-np.array(target["across_axis"]), target["slope_axis"],
                         -np.array(target["armor_normal"])]).T
        axes[:, 2] = np.cross(axes[:, 0], axes[:, 1])
        result.append(Print("plate", np.asarray(target["armor_surface_center_m"]), axes, graphic()))
    return result


class Lens:
    """Render a rectified camera with a centred principal point. Camera axes are RDF."""
    def __init__(self, model, camera, decals):
        if (np.any(camera.distortion) or camera.cx != .5*(camera.width-1)
                or camera.cy != .5*(camera.height-1) or camera.fx != camera.fy):
            raise ValueError("rectified pinhole render required")
        self.camera = camera
        self.decals = decals
        self.option = mj.MjvOption()
        self.option.geomgroup[3] = 0
        self.option.sitegroup[:] = 0
        self.option.flags[mj.mjtVisFlag.mjVIS_TRANSPARENT] = 0
        model.vis.map.znear = NEAR/model.stat.extent
        model.vis.map.zfar = FAR/model.stat.extent
        model.vis.quality.offsamples = 0
        model.vis.global_.offwidth = max(model.vis.global_.offwidth, camera.width)
        model.vis.global_.offheight = max(model.vis.global_.offheight, camera.height)
        self.engine = mj.Renderer(model, camera.height, camera.width)

    def close(self):
        self.engine.close()

    def frame(self, data, position, R):
        self.engine.update_scene(data, scene_option=self.option)
        scene = self.engine.scene
        scene.flags[mj.mjtRndFlag.mjRND_SHADOW] = 0
        scene.flags[mj.mjtRndFlag.mjRND_REFLECTION] = 0
        for cam in scene.camera:
            cam.pos[:] = position
            cam.forward[:] = R[:, 2]
            cam.up[:] = -R[:, 1]
            cam.frustum_center = 0
            cam.frustum_top = NEAR*self.camera.height*.5/self.camera.fy
            cam.frustum_bottom = -cam.frustum_top
            cam.frustum_near = NEAR
            cam.frustum_far = FAR
        self.engine.disable_depth_rendering()
        rgb = self.engine.render()
        diagnostics = {}
        if self.decals:
            self.engine.enable_depth_rendering()
            depth = self.engine.render()
            for decal in self.decals:
                diagnostics[decal.name] = decal.paint(self.camera, rgb, depth, position, R)
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), diagnostics
