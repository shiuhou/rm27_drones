"""Causal, sensor-only replay of native snapshots under a specified delivery schedule.

Uses the VIO owner's actual propagation/validity implementation. Time provenance
is verified only within this synthetic clock. No controller consumes these rows.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from components.rm27_vio.rm27.perception.vision.localization import (
    LocalizationEstimate, ScaleState, TimestampEvidence, TrackingState,
)
from components.rm27_vio.rm27.perception.vision.localization.experiments.trajectory import rotation_wxyz
from components.rm27_vio.rm27.perception.vision.localization.state_output import (
    NativeCorrectionEvidence, PropagationSample, StateOutputPolicy, StateOutputTracker,
)
from rm27.perception.planar_target import Camera, Observation
from rm27.perception.downward_flow import DownwardFlow
from rm27.perception.fixed_reference import CameraPose, FixedReference
from .native import ARCHIVE, probe
from .replay import Inputs, encode

# Input delivery and prediction are different clocks/limits. Research policy only.
DELIVERY_NS = 100_000_000
POLICY = StateOutputPolicy(500_000_000, 6_000_000, 15_000_000, 500_000_000, 64)


def clock(n, semantic):
    return TimestampEvidence(n, "ns", "synthetic_ns", semantic, "VERIFIED")


def camera_pose(rig, stamp, p, R):
    return CameraPose(rig["epoch"], stamp, np.asarray(p)+R @ rig["p_ic"], R @ rig["R_ic"])


def admission(row, now):
    """Require a current accepted feature, not just a delayed EKF update."""
    stamp = row["ts"]
    if not stamp < row["imu_end_ns"] <= now:
        raise ValueError("native future IMU or clock mismatch")
    if now-stamp > DELIVERY_NS:
        return "late"
    if row.get("skipped"):
        return "quality_exclusion"
    if not row["updated"] or row["state"] is None:
        return "no_update"
    if row["newest_feature_ns"] != stamp or row["current_features"] < 1:
        return "historical_features"
    if not row["image_usable"]:
        return "low_image_quality"
    return "accepted"


def correction(row, received, epoch):
    s = row["state"]
    time = clock(row["ts"], "STATE_ESTIMATE")
    # OpenVINS JPL G->I xyzw gives the same coefficients in Hamilton I->G wxyz.
    estimate = LocalizationEstimate(
        source_time=time, publish_time=received, parent_frame="vio_local", child_frame="synthetic_imu",
        translation=s["p"], orientation_wxyz=s["q_wxyz"], velocity=s["v"], velocity_frame="vio_local",
        tracking_state=TrackingState.TRACKING, valid=True, initialized=True, relocalizing=False,
        localization_epoch=epoch, scale_state=ScaleState.METRIC, translation_unit="m", velocity_unit="m/s")
    return NativeCorrectionEvidence(
        estimate, clock(row["newest_feature_ns"], "ACCEPTED_VISUAL_OBSERVATION"), f"probe-{row['seq']}",
        "OpenVINS initialized + matching timestamp", "OpenVINS metric IMU snapshot",
        "OpenVINS posterior bg/ba", "synthetic profile gravity_mag 9.81",
        s["bg"], s["ba"], (0., 0., -9.81), "VERIFIED")


def schedule(rows, fps, delay):
    if delay == "recorded":
        path = ARCHIVE/f"board01/results/{fps}-1-rows-C/frames.jsonl"
        historical = [json.loads(s) for s in path.read_text().splitlines()]
        if len(rows) != len(historical) or any(
                a["ts"] != b["ts"] or a["seq"] != b["seq"] for a, b in zip(rows, historical)):
            raise ValueError("wrong delay trace")
        lags = [r["age_us"]*1000 for r in historical]
    elif delay == "measured":
        # Join only same-exposure results. A missing or expired latest-only
        # colour result cannot delay or invalidate an ordered VIO correction.
        lags = []
        for row in rows:
            if row["available_ns"] != row["imu_end_ns"]+row["vio_elapsed_ns"]:
                raise ValueError("bad measured completion time")
            lag = row["available_ns"]-row["ts"]
            if "board" in row:
                branch = row["tracking_elapsed_ns"]
                if not 0 <= branch <= DELIVERY_NS:
                    row.pop("board")
                else:
                    lag = max(lag, branch)
            lags.append(lag)
    else:
        lags = [int(delay)*1_000_000]*len(rows)
    last = -1
    for row, lag in zip(rows, lags):
        if lag < 0:
            raise ValueError("negative lag")
        # Preserve producer ordering. Never use the state until the last IMU
        # bracketing its camera stamp and the recorded processing time have passed.
        last = max(last, row["ts"]+lag, row["imu_end_ns"])
        yield last, row


def as_graphic(data):
    return Observation(**{k: np.asarray(v) if isinstance(v, list) else v for k, v in data.items()})


class Perception:
    """Own state for one synthetic epoch. Reset by creating a new session."""

    def __init__(self, rig):
        self.rig = rig
        self.tracker = StateOutputTracker(POLICY)
        self.anchor = FixedReference(rig["epoch"])
        self.flow = DownwardFlow(Camera(**rig["flow_camera"]), rig["epoch"])
        self.last = None
        self.last_v = None
        self.last_flow_t = None
        self.last_saturation_ns = None

    def inertial(self, t, i, imu, *, saturated=False):
        sample = PropagationSample(clock(t, "IMU_SAMPLE"), i, "lab_200Hz", "synthetic_imu",
                                   imu[:3].tolist(), imu[3:].tolist(), "synthetic_si", "VERIFIED")
        self.tracker.push_imu(sample, received_time=clock(t, "RECEIVE"))
        if saturated:
            # Explicit clipping evidence only. No assumed hardware range.
            self.last_saturation_ns = t
            self.tracker.mark_lost("IMU_SATURATED")
            self.anchor = FixedReference(self.rig["epoch"])

    def camera(self, t, row):
        reason = admission(row, t)
        status = "not_admitted"
        if (reason == "accepted" and self.last_saturation_ns is not None
                and row["ts"] <= self.last_saturation_ns):
            reason = "predates_imu_fault"
        if reason == "accepted":
            received = clock(t, "RECEIVE")
            c = correction(row, received, self.rig["epoch"])
            self.tracker.accept_correction(c, received_time=received)
            self.last = row
            if "board" in row:
                state = c.estimate
                capture = camera_pose(self.rig, row["ts"], state.translation, rotation_wxyz(state.orientation_wxyz))
                status = self.anchor.observe(row["ts"], capture, as_graphic(row["board"]))
        return dict(seq=row["seq"], ts=row["ts"], received_ns=t, status=reason, board=status)

    def state(self, now):
        result = self.tracker.output(publish_time=clock(now, "PUBLISH"), now_receive_time=clock(now, "RECEIVE"),
                                     sensor_now=clock(now, "SENSOR_NOW"))
        state = result.estimate
        entry = dict(ts=now, usable=result.usable, reasons=result.reasons)
        if state is None:
            return entry
        if state.source_time.raw_value != now:
            if not result.usable:
                return entry
            raise ValueError("state time failed to advance")
        R = rotation_wxyz(state.orientation_wxyz)
        last = self.last["state"]
        t0 = self.last["ts"]
        dt = (now-t0)*1e-9
        cv = np.array(last["p"])+dt*np.array(last["v"])
        # Retain expired estimates only for independent error analysis.
        entry.update(visual_ns=t0, age_ms=dt*1000, p=state.translation, v=state.velocity, R=R.tolist(),
                     hold=last["p"], hold_v=last["v"], constant_velocity=cv.tolist(),
                     anchor=encode(self.anchor.predict(camera_pose(self.rig, now, state.translation, R))))
        if not result.usable:
            entry["anchor"] = {"status": "state_unusable"}
        return entry

    def downward(self, state, gray, distance):
        t = state["ts"]
        if not state["usable"]:
            self.last_v = None
            return dict(ts=t, status="no_state")
        R_wd = np.asarray(state["R"]) @ self.rig["R_id"]
        observation = self.flow.observe(self.rig["epoch"], t, gray, distance, R_wd)
        v = np.asarray(state["v"][:2])
        result = dict(ts=t, **encode(observation))
        if observation.velocity_xy is not None and self.last_v is not None:
            midpoint = .5*(self.last_v+v)
            residual = float(np.linalg.norm(midpoint-observation.velocity_xy))
            result.update(residual_m_s=residual, consistent=residual < .28,
                          interval_ns=t-self.last_flow_t, local_xy=midpoint.tolist())
        self.last_v = v
        self.last_flow_t = t
        return result


def estimate(inputs, run, out, delay="recorded", flow=True):
    cv2.setNumThreads(1)
    src = Inputs(inputs)
    receipt = json.loads((run/"receipt.json").read_text())
    if receipt["sources"] != src.hashes or receipt.get("observation_sha256") != probe.digest(run/"observations.jsonl"):
        raise ValueError("observation sources differ")
    rows = [json.loads(s) for s in (run/"observations.jsonl").read_text().splitlines()]
    if (len(rows) != len(src.t) or any(
            r["seq"] != i or r["ts"] != src.t[i] or r["imu_end_ns"] != src.imu_t[r["imu"]-1]
            or "newest_feature_ns" not in r for i, r in enumerate(rows))):
        raise ValueError("missing or misaligned snapshot")
    queue = iter(schedule(rows, src.fps, delay))
    pending = next(queue, None)
    runtime = Perception(src.rig)
    out.mkdir()
    j = 0
    with (out/"events.jsonl").open("x") as events, (out/"state.jsonl").open("x") as states, \
            (out/"flow.jsonl").open("x") as flows:
        for i, sensor_time in enumerate(src.imu_t):
            t = int(sensor_time)
            runtime.inertial(t, i, src.imu[i])
            while pending and pending[0] <= t:
                event = runtime.camera(t, pending[1])
                events.write(json.dumps(event, allow_nan=False)+"\n")
                pending = next(queue, None)
            output = (t-probe.ORIGIN_NS) % 10_000_000 == 0
            frame = flow and j < len(src.flow_t) and src.flow_t[j] == t
            if output or frame:
                state = runtime.state(t)
                if output:
                    states.write(json.dumps(state, allow_nan=False)+"\n")
                if frame:
                    row = runtime.downward(state, src.floor[j], src.ranges[j])
                    flows.write(json.dumps(row, allow_nan=False)+"\n")
                    j += 1
        if pending:
            for _, r in [pending, *queue]:
                events.write(json.dumps(dict(seq=r["seq"], ts=r["ts"], status="outside_window"))+"\n")
    if flow and j != len(src.flow_t):
        raise ValueError("missing flow exposure")
    (out/"schedule.json").write_text(json.dumps(dict(synthetic=True, delay=delay,
        sensor_sha256=receipt["sensor_sha256"], observation_sha256=receipt["observation_sha256"],
        delivery_limit_ns=DELIVERY_NS,
        visual_age_limit_ns=POLICY.max_visual_age_ns))+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("inputs", "run", "out"):
        p.add_argument(key, type=Path)
    p.add_argument("--delay", default="recorded")
    p.add_argument("--no-flow", dest="flow", action="store_false")
    estimate(**vars(p.parse_args()))
