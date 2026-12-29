"""Fixed-graphic local frame. The outgoing absolute VIO position is never integrated.

While VIO is healthy, propagate inter-exposure displacement by integrating velocity.
A verified graphic fixes *relative* position at its capture time. Under a stale
VIO correction, only a newer metric graphic can authorize the short IMU bridge.
An expired graphic or inertial fault ends that authorization.
"""
from collections import deque
import numpy as np
from scipy.spatial.transform import Rotation

from rm27.perception.fixed_reference import FixedReference, AnchorPolicy
from .runtime.fusion import as_graphic, camera_pose, DELIVERY_NS
from .scene import GRAVITY, ORIGIN, STEP


class PlateLocal:
    def __init__(self, rig, *, direct_graphic=False, plate_velocity=False):
        self.rig = rig
        self.anchor = FixedReference(rig["epoch"], AnchorPolicy(window=5))
        self.poses = deque(maxlen=1+DELIVERY_NS//STEP)
        self.displacement = np.zeros(3)
        self.last = None
        self.last_live = None
        self.bias = None
        self.origin = None
        self.direct_graphic = direct_graphic
        self.plate_velocity = plate_velocity
        self.velocity_window = deque(maxlen=3)
        self.velocity_stamp = None
        self.lock = None
        self.mask_end = None
        self.last_return = None
        self.confirmed = False

    def _lock_plate(self, now, target, masked):
        """Latch the adopted geometry once. Never change its clock on propagation."""
        if self.lock is None:
            if not masked:
                return
            if target is None or self.origin is None or self.bias is None or not self.poses:
                raise ValueError("missing terminal reference")
            fix = self.anchor.predict(self.poses[-1])
            if fix.status != "projected" or fix.age_ns+STEP > self.anchor.policy.hold_ns:
                raise ValueError("expired terminal reference")
            self.lock = (target.position.copy(), target.normal.copy())
        if (target is None or not np.array_equal(self.lock[0], target.position)
                or not np.array_equal(self.lock[1], target.normal)):
            raise ValueError("terminal reference changed")
        if masked:
            self.mask_end = now
            self.last_return = None
            self.confirmed = False
            self.velocity_window.clear()
            self.velocity_stamp = None

    def _correct_velocity(self, diagnostic):
        """Velocity from measured drift of a stationary landmark.

        The samples are in the same inertial displacement chart. Its unknown
        translation cancels. Use disjoint windows to avoid counting a correction
        twice. The final exposure, never packet delivery, dates the measurement.
        """
        stamp, center, _ = self.anchor.samples[-1]
        window = self.velocity_window
        if window and stamp-window[-1][0] != 10*STEP:
            window.clear()
        window.append((stamp, center))
        if len(window) < 3 or not self.confirmed:
            return
        (t0, a), (_, b), (t1, c) = window
        dv = (a-c)/((t1-t0)*1e-9)
        diagnostic["velocity_innovation_m_s"] = dv
        if np.linalg.norm(b-.5*(a+c)) > .005 or np.linalg.norm(dv) > .15:
            diagnostic["velocity_update"] = "inconsistent"
            return
        now, v, R, imu = self.last
        self.last = now, v+dv, R, imu
        self.velocity_stamp = t1
        diagnostic["velocity_update"] = "accepted"
        window.clear()

    def _return_fix(self, stamp, captured, graphic):
        """Test a delivered pose against the frozen plate in the exposure frame."""
        if stamp <= self.mask_end:
            return "masked_exposure"
        if graphic.status == "pose":
            center, normal = self.lock
            p = self.origin + captured.p_wc + captured.R_wc@graphic.position
            n = captured.R_wc@graphic.normal
            if (np.linalg.norm(p-center) > self.anchor.policy.translation_m or
                    n@normal < np.cos(np.deg2rad(self.anchor.policy.normal_deg))):
                return "outside_lock"
        return self.anchor.observe(stamp, captured, graphic)

    def _motion(self, now, imu, e, status, masked):
        if self.last is not None and now-self.last[0] != STEP:
            raise ValueError("gap in local inertial state")
        if imu.shape != (6,) or not np.isfinite(imu).all() or max(abs(imu[3:])) >= 16*9.81:
            return None
        if status["usable"] and e is not None and not masked:
            v, R = np.asarray(e["v"]), np.asarray(e["R"])
            self.last_live = now
            self.velocity_window.clear()
            self.velocity_stamp = None
            source = "relative_vio_imu"
        elif (self.last is not None and self.bias is not None and self.origin is not None
              and ((masked and status["usable"]) or tuple(status["reasons"]) == ("VISUAL_CORRECTION_STALE",)
                   or (self.direct_graphic and tuple(status["reasons"]) ==
                       ("VISUAL_CORRECTION_STALE", "VISUAL_STREAM_STOPPED")))
              and now-max(self.last_live, self.velocity_stamp or 0) <= self.anchor.policy.hold_ns):
            _, last_v, last_R, previous = self.last
            dt = STEP*1e-9
            corrected = .5*(previous+imu)-self.bias
            half = Rotation.from_rotvec(.5*dt*corrected[:3]).as_matrix()
            R = last_R@half@half
            v = last_v+dt*(last_R@half@corrected[3:]-GRAVITY)
            source = "locked_imu" if masked and status["usable"] else "graphic_imu"
        else:
            return None
        if self.last is not None:
            self.displacement += .5*(v+self.last[1])*(STEP*1e-9)
        self.last = (now, v, R, imu.copy())
        capture = camera_pose(self.rig, now, self.displacement, R)
        self.poses.append(capture)
        return source, capture

    def update(self, packet, e, status, events, target, *, masked=False):
        now = ORIGIN+packet.index*STEP
        if self.last is None and not status["usable"]:
            return e, {}
        self._lock_plate(now, target, masked)
        motion = self._motion(now, packet.imu, e, status, masked)
        if motion is None:
            return None, dict(reason="invalid_local_motion")
        source, pose = motion
        diagnostic = dict(decision="no_exposure")
        for item in events:
            row = item["native"]
            if masked or item["decision"]["status"] == "withheld":
                diagnostic["decision"] = "withheld"
                continue
            if item["decision"]["status"] == "accepted":
                self.bias = np.r_[row["state"]["bg"], row["state"]["ba"]]
            age = now-row["ts"]
            if (not 0 < age <= DELIVERY_NS or item["decision"]["received_ns"] != now
                    or age % STEP != 0):
                raise ValueError("local exposure time mismatch")
            if age//STEP >= len(self.poses):
                continue
            captured = self.poses[-1-age//STEP]
            if row.get("strip_status") == "pose":
                # A fragment cannot initialize, rescue a stale identity or
                # bypass the existing pose consistency checks.
                if target is None or self.anchor.predict(pose).status != "projected":
                    diagnostic["decision"] = "strip_without_recent_lock"
                    continue
                diagnostic["strip"] = True
            graphic = as_graphic(row["board"])
            if self.lock is None:
                diagnostic["decision"] = self.anchor.observe(row["ts"], captured, graphic)
            else:
                verdict = self._return_fix(row["ts"], captured, graphic)
                diagnostic["decision"] = verdict
                if verdict == "accepted":
                    if self.last_return is not None and row["ts"]-self.last_return == 10*STEP:
                        self.confirmed = True
                    self.last_return = row["ts"]
                    if self.plate_velocity and source == "graphic_imu":
                        self._correct_velocity(diagnostic)
        if self.lock is not None:
            diagnostic["lock"] = "masked" if masked else ("confirmed" if self.confirmed else "pending")
            diagnostic["last_return_ns"] = self.last_return
            if self.velocity_stamp is not None:
                diagnostic["velocity_exposure_ns"] = self.velocity_stamp
        fix = self.anchor.predict(pose)
        if (source == "graphic_imu" or (self.lock is not None and not self.confirmed)) and fix.status != "projected":
            return None, dict(reason="expired_graphic_and_vio")
        if source == "graphic_imu" and "VISUAL_STREAM_STOPPED" in status["reasons"]:
            # The VIO watchdog times accepted corrections. Independent metric
            # image fixes can still arrive. Require a measured pose within two
            # camera periods and never renew the timestamp from prediction.
            if not self.direct_graphic or fix.age_ns > DELIVERY_NS:
                return None, dict(reason="missing_direct_graphic")
            diagnostic["independent_graphic"] = True
        _, v, R, _ = self.last
        # Before adoption, produce a relative target in the instantaneous VIO chart.
        # After adoption the controller's plan and the measurement share one fixed origin.
        delta = None
        if fix.status == "projected":
            delta = R@self.rig["p_ic"] + pose.R_wc@fix.position
            diagnostic.update(delta=delta, age_ns=fix.age_ns, spread_m=fix.spread_m)
        if target is None:
            if source != "relative_vio_imu":
                return None, dict(reason="no_local_reference")
            candidate = dict(e, anchor=None)
        else:
            if delta is not None and (self.lock is None or self.confirmed):
                self.origin = target.position-delta-self.displacement
            if self.origin is None:
                return None, dict(reason="missing_adoption_fix")
            if self.bias is None:
                return None, dict(reason="missing_imu_bias")
            candidate = dict(p=self.origin+self.displacement, v=v, R=R, source=source,
                             omega=packet.imu[:3]-self.bias[:3], anchor=None)
        if delta is not None:
            candidate["anchor"] = dict(p=candidate["p"]+delta, n=pose.R_wc@fix.normal,
                                       support=fix.support, spread_m=fix.spread_m, age_ns=fix.age_ns)
            if self.lock is not None:
                candidate["anchor"].update(p=self.lock[0], n=self.lock[1])
        return candidate, diagnostic
