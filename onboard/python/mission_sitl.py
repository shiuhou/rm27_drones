"""Loopback PX4 SIH verification of position recipes with synthetic observations."""
import argparse
import json
import math
from pathlib import Path
import time
from pymavlink import mavutil
if __package__:
    from . import mission_log as log
    from . import mission_mavlink as px4
    from .mission_steps import MAX_STEP_S, MissionSteps, actions, Observation, PositionStream, RecipeInput, recipe_name, validate
else:
    import mission_log as log
    import mission_mavlink as px4
    from mission_steps import MAX_STEP_S, MissionSteps, actions, Observation, PositionStream, RecipeInput, recipe_name, validate


def mapped_observation(target, pos, now):
    """Synthetic bearing from a test map and the estimate. No sensor or truth input."""
    x, y, _ = target["position_ned_m"]
    return Observation(target["id"], now, math.atan2(y-pos[1], x-pos[0]), "local_ned")


class SihTelemetry:
    """One SIH sender. Do not turn cached position into new evidence of residence."""

    def __init__(self, cfg):
        self.sender = (cfg["system_id"], cfg["component_id"])
        self.mode = None
        self.yaw = None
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
        return self.mode == "OFFBOARD"

    def observe(self, msg, now, *, steps):
        if (msg.get_srcSystem(), msg.get_srcComponent()) != self.sender:
            return
        kind = msg.get_type()
        m = mavutil.mavlink
        if kind == "HEARTBEAT" and msg.autopilot == m.MAV_AUTOPILOT_PX4:
            was_offboard, was_armed = self.offboard, self.armed
            self.mode = px4.px4_mode(msg)
            self.armed = bool(msg.base_mode & m.MAV_MODE_FLAG_SAFETY_ARMED)
            if self.landing:
                self.landing.observe(self.mode, self.armed)
            elif ((was_offboard or self.armed) and not self.offboard) or (was_armed and not self.armed):
                self.lost_control = True
        elif kind == "COMMAND_ACK" and self.landing:
            self.landing.acknowledge(msg)
        elif kind == "ATTITUDE":
            self.yaw = msg.yaw if math.isfinite(msg.yaw) else None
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

    def measured_yaw(self, now):
        if 0 <= now - self.received.get("ATTITUDE", -math.inf) <= .75:
            return self.yaw

    def landed_after(self, requested_at):
        return (self.landed and not self.armed and
                all(self.received[key] > requested_at for key in ("EXTENDED_SYS_STATE", "HEARTBEAT")))

    def receipt(self, now, phase, steps, goal, record, terminal, home):
        turn = dict(target_yaw=steps.heading, measured_yaw=self.measured_yaw(now)) if steps and steps.turns else {}
        return dict(trace_format="sih-v1", t=now, phase=phase, mode=self.mode, **turn,
                    subphase=steps.phase if steps else None, pos_ned=self.pos, target_ned=goal,
                    ground_z=home[2] if home is not None else None,
                    armed=self.armed, landed=self.landed, position_time_boot_ms=self.position_ms,
                    source=self.sender, held_position_sample=phase == "RECIPE" and record is None,
                    land_ack=self.landing.ack if self.landing else None,
                    landing_interrupted=bool(self.landing and self.landing.interrupted),
                    terminal=terminal, recipe_record=record)


class SihRecipe:
    """Keep receipt time for freshness and PX4 position time for the recipe."""

    def __init__(self, cfg, home, feed, settle_s=0., yaw=0):
        self.settle_s = settle_s
        self.steps = MissionSteps(cfg, home, yaw, feed.position_ms / 1000)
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
        visual = mapped_observation(self.target, feed.pos, stamp) if self.target else None
        # In the SIH review, leave 10 cm of the 15 cm band for estimation error
        # at timer start. After entry the shared three-second hold applies.
        settling = False
        if self.settle_s and isinstance(self.steps.action, actions.Hold):
            settling = (stamp - self.steps.entered < self.settle_s or
                        (self.steps.hold.since is None and math.dist(feed.pos, self.steps.goal) > .05))
        return self.steps.decide(RecipeInput(
            stamp, feed.pos, mode="OFFBOARD", armed=feed.armed, position_valid=True,
            measured_yaw=feed.measured_yaw(now) if self.steps.turns else None,
            visual=visual, reset_counter=0, advance=not (settling or feed.hold_interrupted)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--settle-s", type=float, default=0., help="extra SIH settling time before each hold")
    p.add_argument("--ground-s", type=float, default=2., help="SIH disarmed position averaging window")
    a = p.parse_args()
    if not 0 <= a.settle_s < math.inf:
        p.error("invalid settling time")
    if not 2 <= a.ground_s < 100:
        p.error("invalid SIH ground window")
    cfg = json.loads(a.config.read_text())
    plan = validate(cfg)
    feed = SihTelemetry(cfg)
    log.save_inputs(a.output, cfg, *log.LINK_SOURCES, __file__)
    link = mavutil.mavlink_connection("udpin:127.0.0.1:14540", source_system=245)
    M = mavutil.mavlink
    start = time.monotonic()
    pos = home = None
    ground = {}
    landed = False
    phase = "CONNECT"
    runtime = None
    goal = None
    yaw = 0
    armed = False
    land_requested = None
    last_command = 0
    failed = False
    result = {"passed": False, "verification": "PX4 SIH synthetic-map workflow",
              "independent_physical_assessment": "NOT_RUN",
              "recipe_input_scope": "SIH synthetic map, zero yaw and reset counter, timed position samples"}
    if plan.turns:
        result["recipe_input_scope"] = "SIH position and attitude samples, assumed zero reset counter"
    try:
        with (a.output/"trace.jsonl").open("w", buffering=1) as out:
            while time.monotonic()-start < 100:
                now = time.monotonic()-start
                recipe_record = None
                terminal = False
                feed.hold_interrupted = False
                while (msg := link.recv_match(blocking=False)) is not None:
                    feed.observe(msg, now, steps=runtime.steps if runtime else None)
                pos, armed, landed = feed.pos, feed.armed, feed.landed
                available = feed.available(now)
                if feed.positions.error or (home is not None and not available):
                    result["reason"] = feed.positions.error or "stale SIH telemetry"
                    break
                if not available:
                    time.sleep(.05)
                    continue
                if feed.lost_control:
                    # A pilot can still land. Record the outcome without sending
                    # another setpoint, heartbeat, arm or land command.
                    phase = "TAKEOVER"
                    result["reason"] = "control authority ended"
                    terminal = landed and not armed
                    row = feed.receipt(now, phase, None, None, None, terminal, home)
                    out.write(json.dumps(row, allow_nan=False) + "\n")
                    if terminal:
                        break
                    time.sleep(.05)
                    continue
                px4.heartbeat(link)
                if home is None and (armed or not landed):
                    time.sleep(.05)
                    continue
                if home is None:
                    if plan.turns:
                        yaw = feed.measured_yaw(now)
                        if yaw is None:
                            time.sleep(.05)
                            continue
                    phase = "PRIME"
                    prime = now
                if phase == "PRIME" and not last_command:
                    if armed or not landed:
                        result["reason"] = "ground state changed before arming"
                        break
                    # Average distinct, disarmed samples. Freeze before the first mode request.
                    ground[feed.position_ms] = pos
                    home = tuple(math.fsum(axis) / len(ground) for axis in zip(*ground.values()))
                    goal = plan.launch.target(home)
                if armed and feed.offboard and phase == "PRIME":
                    phase = "CLIMB"
                if phase == "PRIME" and now-prime > a.ground_s and now-last_command > 1:
                    link.mav.command_long_send(*feed.sender, M.MAV_CMD_DO_SET_MODE,0,1,6,0,0,0,0,0)
                    link.mav.command_long_send(*feed.sender, M.MAV_CMD_COMPONENT_ARM_DISARM,0,1,0,0,0,0,0,0)
                    last_command = now
                if phase == "CLIMB" and abs(pos[2]-goal[2]) < .15:
                    runtime = SihRecipe(cfg, home, feed, a.settle_s, yaw)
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
                        px4.request_land(link, feed.sender)
                        land_requested = now
                        feed.landing = px4.LandingEvidence(0)
                    if feed.landed_after(land_requested):
                        if feed.landing.error:
                            result.setdefault("reason", feed.landing.error)
                        result["passed"] = not failed and feed.landing.error is None
                        terminal = True
                else:
                    px4.position(link, feed.sender, int(now * 1000), goal, runtime.steps.heading if runtime else yaw)
                row = feed.receipt(now, phase, runtime.steps if runtime else None, goal, recipe_record, terminal, home)
                out.write(json.dumps(row, allow_nan=False) + "\n")
                if terminal:
                    break
                # A repeated sample at 20 Hz leaves less than a second poll before the 100 ms limit.
                time.sleep(.01 if row["held_position_sample"] else .05)
    finally:
        try:
            if armed and feed.offboard and not feed.lost_control and phase in ("CLIMB", "RECIPE") and land_requested is None:
                px4.request_land(link, feed.sender)
        finally:
            link.close()
        result.update(phase=phase, home_ned=home, final_position=pos, workflow_passed=result["passed"],
                      ground_window_s=a.ground_s, ground_samples=len(ground), landed=landed, armed=armed)
        log.finish(a.output, result)
    print(json.dumps(result))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
