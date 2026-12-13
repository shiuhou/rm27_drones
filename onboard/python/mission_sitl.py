"""Loopback PX4 SIH verification of position recipes with synthetic observations."""
import argparse
import json
import math
from pathlib import Path
import time
from pymavlink import mavutil
try:
    from .simple_hover import LandingEvidence
    from .mission_steps import MAX_STEP_S, MissionSteps, Observation, PositionStream, RecipeInput, recipe_name, validate
except ImportError:
    from simple_hover import LandingEvidence
    from mission_steps import MAX_STEP_S, MissionSteps, Observation, PositionStream, RecipeInput, recipe_name, validate


class SihTelemetry:
    """One SIH sender. Do not turn cached position into new evidence of residence."""

    def __init__(self, cfg):
        self.sender = (cfg["system_id"], cfg["component_id"])
        self.hb = None
        self.landing = None
        self.positions = PositionStream()
        self.armed = self.landed = False
        self.received = {}
        self.lost_control = self.hold_interrupted = False

    @property
    def pos(self):
        return self.positions.position

    @property
    def position_ms(self):
        return self.positions.stamp_ms

    @property
    def offboard(self):
        return self.hb is not None and ((self.hb.custom_mode >> 16) & 255) == 6

    def observe(self, msg, now, *, in_control, steps):
        if (msg.get_srcSystem(), msg.get_srcComponent()) != self.sender:
            return
        kind = msg.get_type()
        m = mavutil.mavlink
        if kind == "HEARTBEAT" and msg.autopilot == m.MAV_AUTOPILOT_PX4:
            self.hb = msg
            self.armed = bool(msg.base_mode & m.MAV_MODE_FLAG_SAFETY_ARMED)
            if self.landing:
                self.landing.observe(mavutil.mode_string_v10(msg), self.armed)
            if in_control and not (self.armed and self.offboard):
                self.lost_control = True
        elif kind == "COMMAND_ACK" and self.landing:
            self.landing.acknowledge(msg)
        elif kind == "LOCAL_POSITION_NED":
            if not self.positions.accept(getattr(msg, "time_boot_ms", None), (msg.x, msg.y, msg.z)):
                return
            if steps and steps.hold.since is not None and not steps.within_hold(self.pos):
                self.hold_interrupted = True
        elif kind == "EXTENDED_SYS_STATE":
            self.landed = msg.landed_state == m.MAV_LANDED_STATE_ON_GROUND
        else:
            return
        self.received[kind] = now

    def available(self, now):
        # Match the position and heartbeat observation lifetimes of Hover.snapshot.
        return self.positions.error is None and all(
            name in self.received and 0 <= now - self.received[name] <= age
            for name, age in (("HEARTBEAT", 2.), ("LOCAL_POSITION_NED", .75), ("EXTENDED_SYS_STATE", 2.)))

    def landed_after(self, requested_at):
        return (self.landed and not self.armed and
                all(self.received[key] > requested_at for key in ("EXTENDED_SYS_STATE", "HEARTBEAT")))

    def receipt(self, now, phase, steps, goal, record, terminal):
        return dict(trace_format="sih-v1", t=now, phase=phase, mode=mavutil.mode_string_v10(self.hb),
                    subphase=steps.phase if steps else None, pos_ned=self.pos, target_ned=goal,
                    armed=self.armed, landed=self.landed, position_time_boot_ms=self.position_ms,
                    source=self.sender, held_position_sample=phase == "RECIPE" and record is None,
                    land_ack=self.landing.ack if self.landing else None,
                    landing_interrupted=bool(self.landing and self.landing.interrupted),
                    terminal=terminal, recipe_record=record)


class SihRecipe:
    """Keep receipt time for freshness and PX4 position time for the recipe."""

    def __init__(self, cfg, home, feed):
        self.steps = MissionSteps(cfg, home, 0, feed.position_ms / 1000)
        self.target = cfg["target"] if recipe_name(cfg) == "green_standoff" else None
        self.last_receipt = None
        self.last_stamp = None

    def sample(self, now, feed):
        if self.last_stamp is not None:
            if now - self.last_receipt > MAX_STEP_S + 1e-9:
                raise ValueError("stale SIH telemetry")
            if feed.position_ms == self.last_stamp:
                return None
            if not 0 < feed.position_ms - self.last_stamp <= MAX_STEP_S * 1000:
                raise ValueError("discontinuous SIH position time")
        self.last_stamp, self.last_receipt = feed.position_ms, now
        stamp = feed.position_ms / 1000
        visual = None
        if self.target:
            x, y, _ = self.target["position_ned_m"]
            bearing = math.atan2(y - feed.pos[1], x - feed.pos[0])
            visual = Observation(self.target["id"], stamp, bearing, "local_ned")
        return self.steps.decide(RecipeInput(
            stamp, feed.pos, mode="OFFBOARD", armed=feed.armed, position_valid=True,
            visual=visual, reset_counter=0, advance=not feed.hold_interrupted))


def _request_land(link):
    link.mav.command_long_send(1, 1, mavutil.mavlink.MAV_CMD_NAV_LAND, 0, 0, 0, 0,
                               math.nan, math.nan, math.nan, math.nan)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    cfg = json.loads(a.config.read_text())
    validate(cfg)
    feed = SihTelemetry(cfg)
    a.output.mkdir(parents=True, exist_ok=False)
    (a.output/"config.json").write_text(json.dumps(cfg, indent=2))
    link = mavutil.mavlink_connection("udpin:127.0.0.1:14540", source_system=245)
    M = mavutil.mavlink
    start = time.monotonic()
    pos = home = None
    landed = False
    phase = "CONNECT"
    runtime = None
    goal = None
    armed = False
    land_requested = None
    last_command = 0
    failed = False
    result = {"passed": False, "verification": "PX4 SIH synthetic-map workflow",
              "independent_physical_assessment": "NOT_RUN",
              "recipe_input_scope": "SIH synthetic map, zero yaw and reset counter, timed position samples"}
    try:
        with (a.output/"trace.jsonl").open("w", buffering=1) as out:
            while time.monotonic()-start < 100:
                now = time.monotonic()-start
                recipe_record = None
                terminal = False
                feed.hold_interrupted = False
                while (msg := link.recv_match(blocking=False)) is not None:
                    feed.observe(msg, now, in_control=phase in ("CLIMB", "RECIPE"),
                                 steps=runtime.steps if runtime else None)
                pos, armed, landed = feed.pos, feed.armed, feed.landed
                available = feed.available(now)
                if feed.positions.error or (home is not None and not available):
                    result["reason"] = feed.positions.error or "stale SIH telemetry"
                    break
                if not available:
                    time.sleep(.05)
                    continue
                link.mav.heartbeat_send(M.MAV_TYPE_ONBOARD_CONTROLLER, M.MAV_AUTOPILOT_INVALID, 0, 0, 0)
                if home is None and (armed or not landed):
                    time.sleep(.05)
                    continue
                if home is None:
                    home = pos
                    goal = (pos[0],pos[1],pos[2] - cfg["target_height_m"])
                    phase = "PRIME"
                    prime = now
                if phase == "PRIME" and now-prime > 2 and now-last_command > 1:
                    link.mav.command_long_send(1,1,M.MAV_CMD_DO_SET_MODE,0,1,6,0,0,0,0,0)
                    link.mav.command_long_send(1,1,M.MAV_CMD_COMPONENT_ARM_DISARM,0,1,0,0,0,0,0,0)
                    last_command = now
                if feed.lost_control and phase != "LAND":
                    failed = True
                    result["reason"] = "control authority ended"
                    phase = "LAND"
                if armed and feed.offboard and phase == "PRIME":
                    phase = "CLIMB"
                if phase == "CLIMB" and abs(pos[2]-goal[2]) < .15:
                    runtime = SihRecipe(cfg, home, feed)
                    phase = "RECIPE"
                if phase == "RECIPE":
                    try:
                        step = runtime.sample(now, feed)
                    except ValueError as exc:
                        result["reason"] = str(exc)
                        break
                    if step is not None:
                        decision, recipe_record = step
                        goal = decision.goal
                        if decision.land:
                            failed = not decision.success
                            phase = "LAND"
                if phase == "LAND":
                    if land_requested is None:
                        _request_land(link)
                        land_requested = now
                        feed.landing = LandingEvidence(0)
                    if feed.landed_after(land_requested):
                        if feed.landing.error:
                            result.setdefault("reason", feed.landing.error)
                        result["passed"] = not failed and feed.landing.error is None
                        terminal = True
                else:
                    link.mav.set_position_target_local_ned_send(int(now*1000),1,1,M.MAV_FRAME_LOCAL_NED,
                                                               0x9F8,*goal,0,0,0,0,0,0,0,0)
                row = feed.receipt(now, phase, runtime.steps if runtime else None, goal, recipe_record, terminal)
                out.write(json.dumps(row, allow_nan=False) + "\n")
                if terminal:
                    break
                time.sleep(.05)
    finally:
        try:
            if armed and land_requested is None:
                _request_land(link)
        finally:
            link.close()
        result.update(phase=phase,home_ned=home,final_position=pos,workflow_passed=result["passed"],
                      landed=landed,armed=armed)
        (a.output/"summary.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
