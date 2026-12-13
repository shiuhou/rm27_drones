"""PX4 mission lifecycle and MAVLink adapter; routes live in mission_steps."""
import argparse
import json
import math
import re
import time
from pathlib import Path

from pymavlink import mavutil
try:
    from .mission_steps import MissionSteps, Observation, PositionStream, RecipeInput, recipe_name, validate as validate_recipe
except ImportError:
    from mission_steps import MissionSteps, Observation, PositionStream, RecipeInput, recipe_name, validate as validate_recipe

M = mavutil.mavlink
TOPICS = {"cs_opt_flow": "estimator_status_flags", "xy_valid": "vehicle_local_position"}


def read_observation(path):
    fields = json.loads(path.read_text())
    if not isinstance(fields, dict) or fields.get("frame") != "local_ned":
        raise ValueError("observation needs an explicit local_ned frame")
    return Observation.from_record(fields)


class LandingEvidence:
    """Track one NAV_LAND request. Physical touchdown is checked separately."""

    def __init__(self, component):
        self.component = component
        self.ack = None
        self.interrupted = False

    def observe(self, mode, armed):
        if armed and mode not in ("OFFBOARD", "LAND", "AUTO LAND"):
            self.interrupted = True

    def acknowledge(self, msg):
        if (msg.command != M.MAV_CMD_NAV_LAND or getattr(msg, "target_system", 0) not in (0, 245)
                or getattr(msg, "target_component", 0) not in (0, self.component)):
            return
        # A rejection is final, even if another ACK arrives in the same batch.
        if self.ack in (None, M.MAV_RESULT_IN_PROGRESS) or (
                self.ack == M.MAV_RESULT_ACCEPTED and msg.result != M.MAV_RESULT_IN_PROGRESS):
            self.ack = int(msg.result)

    @property
    def error(self):
        if self.interrupted:
            return "control changed during landing"
        if self.ack in (None, M.MAV_RESULT_IN_PROGRESS):
            return "landing command unconfirmed"
        if self.ack != M.MAV_RESULT_ACCEPTED:
            return f"landing rejected (MAV_RESULT {self.ack})"
        return None


class Hover:
    def __init__(self, link, config, start, execute):
        self.link, self.cfg, self.start = link, config, start
        self.execute = execute and config["execution_enabled"] is True
        self.ground_flow = config.get("ground_flow_takeoff") is True
        self.topics = dict(TOPICS)
        if self.ground_flow:
            self.topics["time_last_fuse"] = "estimator_aid_src_optical_flow"
            self.topics["local_position_invalid"] = "failsafe_flags"
        self.arm_ack = self.status_text = self.armed_seen_at = None
        self.pause_feedforward = None
        self.last_feedforward = 0.0
        self.last_fuse = self.fuse_advanced_at = self.flow_lost_at = None
        self.recipe_runtime = None
        self.recipe_record = None
        self.visual_observation = None
        self.last_output = None
        self.hover_height_reached = False
        self.target = config["system_id"], config["component_id"]
        self.phase, self.entered = "PREFLIGHT", start
        self.samples = {}
        self.positions = PositionStream()
        self.authority_loss = None
        self.hold_interrupted = False
        self.thrust = self.goal = self.stable_at = None
        self.query_at = -math.inf
        self.query_index = 0
        self.reply_complete = False
        self.flag_timestamp_us = {}
        self.buffer = b""
        self.land_sent = False
        self.landing = LandingEvidence(191)
        self.admitted_at = None
        self.home_reset_counter = None
        self.floor_lift = True
        self.clearance_stamp = None
        self.reason = None
        self.heartbeat_at = -math.inf

    @property
    def recipe_completed(self):
        decision = self.recipe_runtime.terminal if self.recipe_runtime else None
        return decision is not None and decision.success

    @property
    def mission_completed(self):
        return self.phase == "DONE" and self.recipe_completed and self.land_sent and self.landing.error is None

    @property
    def needs_frame(self):
        return self.ground_flow or self.cfg.get("position_takeoff") is True or recipe_name(self.cfg) != "hover"

    def frame_counter(self, now):
        value = self.get("xy_reset_counter", now, 2.5)
        return value if type(value) is int and value >= 0 else None

    def change(self, phase, now, reason=None):
        self.phase, self.entered, self.reason = phase, now, reason
        self.thrust = None

    def get(self, key, now, ttl=0.75):
        value, stamp = self.samples.get(key, (None, -math.inf))
        return value if 0 <= now - stamp <= ttl else None

    def receive(self, msg, now):
        if (msg.get_srcSystem(), msg.get_srcComponent()) != self.target:
            return
        kind = msg.get_type()
        values = {}
        if kind == "HEARTBEAT" and msg.autopilot == M.MAV_AUTOPILOT_PX4:
            main_mode = (msg.custom_mode >> 16) & 0xff
            mode = "OFFBOARD" if main_mode == 6 else mavutil.mode_string_v10(msg)
            values = {"mode": mode,
                      "armed": bool(msg.base_mode & M.MAV_MODE_FLAG_SAFETY_ARMED)}
            if self.land_sent:
                self.landing.observe(mode, values["armed"])
            # A later heartbeat in the same receive batch cannot restore ownership.
            if self.authority_loss is None:
                airborne = self.phase in ("CLIMB_ATTITUDE", "HOVER_POSITION")
                if (airborne or self.phase == "ARM") and mode != "OFFBOARD":
                    self.authority_loss = ("TAKEOVER", "left OFFBOARD")
                elif airborne and not values["armed"]:
                    self.authority_loss = ("ABORT", "disarmed in flight phase")
        elif kind == "COMMAND_ACK" and msg.command == M.MAV_CMD_COMPONENT_ARM_DISARM:
            self.arm_ack = int(msg.result)
        elif kind == "COMMAND_ACK" and self.land_sent:
            self.landing.acknowledge(msg)
        elif kind == "STATUSTEXT":
            self.status_text = msg.text
        elif kind == "ATTITUDE" and all(map(math.isfinite, (msg.roll, msg.pitch, msg.yaw))):
            values = {"tilt_deg": math.degrees(math.acos(math.cos(msg.roll) * math.cos(msg.pitch))),
                      "yaw": msg.yaw}
        elif kind == "SYS_STATUS":
            values["batt_v"] = msg.voltage_battery / 1000 if 0 < msg.voltage_battery < 65535 else None
        elif kind == "DISTANCE_SENSOR" and msg.orientation == M.MAV_SENSOR_ROTATION_PITCH_270:
            values["dist_m"] = (msg.current_distance / 100
                                if 0 < msg.min_distance <= msg.current_distance <= msg.max_distance else None)
        elif kind == "LOCAL_POSITION_NED":
            if not self.positions.accept(getattr(msg, "time_boot_ms", None), (msg.x, msg.y, msg.z)):
                if self.positions.error:
                    self.samples.pop("pos_ned", None)
                    self.samples.pop("up_m_s", None)
                return
            values["pos_ned"] = self.positions.position
            steps = self.recipe_runtime
            if steps and steps.hold.since is not None and not steps.within_hold(self.positions.position):
                self.hold_interrupted = True
            values["up_m_s"] = -msg.vz if math.isfinite(msg.vz) else None
        elif kind == "EXTENDED_SYS_STATE":
            values["landed"] = msg.landed_state == M.MAV_LANDED_STATE_ON_GROUND
        elif (kind == "SERIAL_CONTROL" and msg.device == M.SERIAL_CONTROL_DEV_SHELL
              and msg.flags & M.SERIAL_CONTROL_FLAG_REPLY and now - self.query_at <= (0.45 if self.ground_flow else 0.4)):
            self.buffer = (self.buffer + bytes(msg.data[:msg.count]))[-4096:]
            field = tuple(self.topics)[(self.query_index - 1) % len(self.topics)]
            body = self.buffer.replace(b"\r", b"").partition(f"TOPIC: {self.topics[field]}\n".encode())[2]
            age = re.search(rb"timestamp: (\d+) \(([\d.]+) seconds ago\)", body)
            flag = re.search(rb"(?m)^ +" + field.encode() + rb": (True|False|\d+)\r?\n", body)
            if age and flag:
                stamp = int(age[1])
                observed = self.query_at - float(age[2])
                if field == "xy_valid":
                    reset = re.search(rb"(?m)^ +xy_reset_counter: (\d+)\n", body)
                    if reset:
                        self.samples["xy_reset_counter"] = int(reset[1]), observed
                    elif self.needs_frame:
                        # xy_valid can precede the counter by several serial packets.
                        # Never renew a partial pair. The previous pair expires normally.
                        if flag[1] == b"False":
                            self.samples[field] = False, observed
                        return
                if field == "local_position_invalid":
                    signal = re.search(rb"(?m)^ +offboard_control_signal_lost: (True|False)\n", body)
                    if not signal:
                        return
                    self.samples["offboard_control_signal_lost"] = signal[1] == b"True", observed
                if field == "time_last_fuse":
                    fuse = int(flag[1])
                    if fuse > stamp:
                        self.fuse_advanced_at = None
                    elif self.last_fuse is not None and 0 < self.last_fuse < fuse:
                        # The topic's publication does not renew an old fusion.
                        self.fuse_advanced_at = observed - (stamp - fuse) / 1e6
                    elif fuse == 0 or (self.last_fuse is not None and fuse < self.last_fuse):
                        self.fuse_advanced_at = None
                    self.last_fuse = fuse
                else:
                    self.samples[field] = flag[1] == b"True", observed
                self.flag_timestamp_us[field] = stamp
                self.reply_complete = True
        self.samples.update((key, (value, now)) for key, value in values.items())

    def snapshot(self, now):
        row = {key: self.get(key, now, 2 if key in ("mode", "armed", "batt_v") else 1.0 if key in TOPICS else 0.75)
               for key in ("mode", "armed", "pos_ned", "dist_m", "cs_opt_flow", "xy_valid",
                           "tilt_deg", "batt_v")}
        if self.ground_flow:
            for field in TOPICS:
                row[field] = self.get(field, now, 2.5)
            for field in ("local_position_invalid", "offboard_control_signal_lost"):
                row[field] = self.get(field, now, 2.5)
            row.update(arm_ack=self.arm_ack, px4_status_text=self.status_text)
            row["time_last_fuse"] = self.last_fuse
            fusion_advancing = (self.fuse_advanced_at is not None
                                and 0 <= now - self.fuse_advanced_at <= 2.0)
            row["flow_recent"] = row["cs_opt_flow"] is True and fusion_advancing
            # A newer accepted fusion observation can bridge a missed flag poll
            # in flight. An explicit false flag must always win.
            last_flow_flag, _ = self.samples.get("cs_opt_flow", (None, None))
            row["flow_healthy_in_flight"] = (row["flow_recent"] or
                (row["cs_opt_flow"] is None and last_flow_flag is True and fusion_advancing
                 and self.last_fuse is not None
                 and self.last_fuse > self.flag_timestamp_us.get("cs_opt_flow", math.inf)))
        raw = row["dist_m"]
        row["range_at_floor"] = None if raw is None else raw <= 0.02
        # Bench measurements cover raw 4–13 cm (ruler 6–15 cm).
        row["calibrated_distance_m"] = (
            round(raw + 0.02, 3) if raw is not None and 0.04 <= raw <= 0.13 else None
        )
        return dict(row, trace_format="onboard-v1", t=now - self.start, phase=self.phase,
                    recipe_record=self.recipe_record, xy_reset_counter=self.frame_counter(now),
                    land_ack=self.landing.ack, landing_interrupted=self.landing.interrupted,
                    landed_disarmed=self.phase == "DONE", recipe_completed=self.recipe_completed,
                    position_source_ms=self.positions.stamp_ms, position_source_error=self.positions.error,
                    thrust_cmd=self.thrust, target_ned=self.goal, last_output=self.last_output,
                    subphase=self.recipe_runtime.phase if self.recipe_runtime else self.phase,
                    sample_ages={key: now-stamp for key, (_, stamp) in self.samples.items()},
                    floor_lift=self.floor_lift, up_m_s=self.get("up_m_s", now, 0.3), flag_timestamp_us=dict(self.flag_timestamp_us))

    def blockers(self, row, now=None):
        checks = {
            "未解鎖心跳": row["armed"] is False,
            "傾角": row["tilt_deg"] is not None and row["tilt_deg"] <= self.cfg["max_tilt_deg"],
            "測距": row["dist_m"] is not None,
            "本地位置": row["pos_ned"] is not None,
            "電壓": row["batt_v"] is not None and row["batt_v"] >= self.cfg["min_battery_voltage_v"],
        }
        if now is not None and self.ground_flow:
            checks.update({"水平位置有效": row["xy_valid"] is True,
                           "近期光流融合": row["flow_recent"],
                           "已落地": self.get("landed", now, 2) is True})
        if now is not None and self.needs_frame:
            checks["起點座標世代"] = self.frame_counter(now) is not None
        return [name for name, ok in checks.items() if not ok]

    def ready(self, row):
        return not self.blockers(row)

    def summary(self, now, *, status=False):
        """Passive reads report telemetry only. Execution preserves the original admission."""
        row = self.snapshot(now)
        ready = self.ready(row) and self.phase != "ABORT"
        admitted = self.admitted_at is not None
        blockers = [] if admitted else self.blockers(row, now)
        reason = self.reason
        if self.execute:
            preflight = admitted
        elif status:
            preflight = ready and not blockers
        else:
            preflight = None
            reason = reason or ("passive telemetry only" if ready else "basic telemetry check failed")
        return dict(row, execution=self.execute, telemetry_ready=ready, preflight=preflight,
                    preflight_status={None: "NOT_EVALUATED", True: "PASS", False: "FAIL"}[preflight],
                    preflight_blockers=blockers, admitted_at_s=self.admitted_at, reason=reason,
                    mission_completed=self.mission_completed)

    def status_line(self, row, now):
        def reading(key):
            sample = self.samples.get(key)
            if sample is None:
                return "未知"
            age = now - sample[1]
            value = row[key]
            if value is None:
                state = "無效" if sample[0] is None else "過期"
                return f"{state}({age:.1f}s)"
            if isinstance(value, float):
                value = f"{value:.2f}"
            return f"{value}({age:.1f}s)"
        fuse_age = "未知" if self.fuse_advanced_at is None else f"{now-self.fuse_advanced_at:.1f}s"
        return (f"{self.phase} | {reading('mode')} armed={reading('armed')} "
                f"V={reading('batt_v')} ToF_m={reading('dist_m')} "
                f"flow={reading('cs_opt_flow')} xy={reading('xy_valid')} 融合更新距今={fuse_age}")

    def command(self, command, first=0):
        self.link.mav.command_long_send(*self.target, command, 0, first, 0, 0, 0, 0, 0, 0)

    def attitude(self, now, thrust):
        self.thrust = thrust
        q = [math.cos(self.yaw / 2), 0, 0, math.sin(self.yaw / 2)]
        self.link.mav.set_attitude_target_send(self.ms(now), *self.target, 7, q, 0, 0, 0, thrust)

    def ground_setpoint(self, now):
        if self.cfg.get("position_takeoff") is True:
            self.send_position(now)
        else:
            self.attitude(now, 0)

    def send_position(self, now, climb_feedforward=0.0):
        self.last_feedforward = climb_feedforward
        self.link.mav.set_position_target_local_ned_send(
            self.ms(now), *self.target, M.MAV_FRAME_LOCAL_NED, 0x9D8 if climb_feedforward else 0x9F8,
            *self.goal, 0, 0, -climb_feedforward, 0, 0, 0, self.yaw, 0)
        self.last_output = dict(t=self.ms(now)/1000, kind="position", target_ned=self.goal,
                                velocity_ned=(0, 0, -climb_feedforward) if climb_feedforward else None,
                                sent=True)

    def ms(self, now):
        return int((now - self.start) * 1000)

    def query(self, now):
        interval = 0.45 if self.ground_flow else (0.20 if self.reply_complete else 0.40)
        if now - self.query_at >= interval:
            topic = tuple(self.topics.values())[self.query_index % len(self.topics)]
            data = f"\nlistener {topic} -n 1\n".encode()
            self.link.mav.serial_control_send(M.SERIAL_CONTROL_DEV_SHELL,
                                             M.SERIAL_CONTROL_FLAG_RESPOND, 0, 0,
                                             len(data), data.ljust(70, b"\0"))
            self.query_index += 1
            self.query_at, self.buffer = now, b""
            self.reply_complete = False

    def tick(self, now):
        self.recipe_record = None
        if not self.execute or self.phase in ("DONE", "ABORT", "TAKEOVER"):
            return
        if self.authority_loss:
            phase, reason = self.authority_loss
            self.change(phase, now, reason)
            return
        cfg, row = self.cfg, self.snapshot(now)
        mode, armed = row["mode"], row["armed"]
        elapsed = now - self.entered
        estimation_ok = (row["xy_valid"] is True and row["pos_ned"] is not None
                         and row["dist_m"] is not None)
        px4_ready = (row.get("local_position_invalid") is False
                     and row.get("offboard_control_signal_lost") is False)
        if self.ground_flow and armed is not None and self.phase != "LAND":
            self.query(now)
        if self.phase == "PREFLIGHT":
            if not self.blockers(row, now):
                self.admitted_at = now - self.start
                self.home_reset_counter = self.frame_counter(now)
                self.yaw = self.get("yaw", now)
                self.ground_z = row["pos_ned"][2]
                self.ground_distance = row["dist_m"]
                if cfg.get("position_takeoff") is True:
                    self.goal = tuple(row["pos_ned"])
                self.change("PRIME_OFFBOARD", now)
            elif elapsed >= 5:
                self.change("ABORT", now, "preflight timeout")
            return
        if mode is None:
            self.change("ABORT", now, "heartbeat timeout")
            return
        if self.phase in ("ARM", "CLIMB_ATTITUDE", "HOVER_POSITION") and mode != "OFFBOARD":
            self.change("TAKEOVER", now, "left OFFBOARD")
            return
        if self.phase in ("CLIMB_ATTITUDE", "HOVER_POSITION") and not armed:
            self.change("ABORT", now, "disarmed in flight phase")
            return
        if self.phase != "LAND" and now - self.heartbeat_at >= 1:
            self.link.mav.heartbeat_send(M.MAV_TYPE_ONBOARD_CONTROLLER, M.MAV_AUTOPILOT_INVALID, 0, 0, 0)
            self.heartbeat_at = now
        unsafe = (row["batt_v"] is None or row["batt_v"] < cfg["min_battery_voltage_v"]
                  or row["tilt_deg"] is None or row["tilt_deg"] > cfg["max_tilt_deg"])
        if self.needs_frame and self.phase in ("PRIME_OFFBOARD", "WAIT_OFFBOARD", "ARM"):
            if self.home_reset_counter is None or self.frame_counter(now) != self.home_reset_counter:
                self.change("LAND" if armed else "ABORT", now, "home frame missing or reset before admission")
                if not armed:
                    return
        if self.phase not in ("LAND", "PRIME_OFFBOARD", "WAIT_OFFBOARD"):
            if unsafe or now - self.start >= cfg["mission_timeout_s"]:
                self.change("LAND" if armed else "ABORT", now, "flight limit")
        if self.phase == "PRIME_OFFBOARD":
            if unsafe or armed:
                self.change("ABORT", now, "preflight changed")
                return
            self.ground_setpoint(now)
            if elapsed >= 1.1:
                self.link.mav.set_mode_send(self.target[0], M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, 6 << 16)
                self.change("WAIT_OFFBOARD", now)
        elif self.phase == "WAIT_OFFBOARD":
            if unsafe or armed or elapsed >= 3:
                self.change("ABORT", now, "OFFBOARD admission failed")
                return
            self.ground_setpoint(now)
            if mode == "OFFBOARD" and (not self.ground_flow or
                                      (estimation_ok and row["flow_recent"] and px4_ready and
                                       self.get("landed", now, 2) is True)):
                self.arm_ack = None
                self.command(M.MAV_CMD_COMPONENT_ARM_DISARM, 1)
                self.change("ARM", now)
        elif self.phase == "ARM":
            if self.arm_ack not in (None, M.MAV_RESULT_ACCEPTED, M.MAV_RESULT_IN_PROGRESS) and not armed:
                self.change("ABORT", now, f"arm rejected (MAV_RESULT {self.arm_ack})")
                return
            if armed and self.ground_flow:
                if self.armed_seen_at is None:
                    self.armed_seen_at = now
                _, observed = self.samples.get("local_position_invalid", (None, -math.inf))
                if not (px4_ready and estimation_ok and row["flow_recent"] and observed >= self.armed_seen_at):
                    if now - self.armed_seen_at >= 3:
                        self.change("LAND", now, "post-arm position admission timeout")
                    else:
                        self.ground_setpoint(now)
                        return
            if self.phase != "ARM":
                pass
            elif armed and cfg.get("position_takeoff") is True:
                self.final_z = self.ground_z - cfg["target_height_m"]
                self.reference_at = now
                self.floor_lift = False
                self.change("HOVER_POSITION", now)
            elif armed:
                self.change("CLIMB_ATTITUDE", now)
                self.attitude(now, cfg.get("launch_thrust_start", cfg["climb_thrust_init"]))
            elif elapsed >= 3:
                self.change("ABORT", now, "arm timeout")
            else:
                self.ground_setpoint(now)
        elif self.phase == "CLIMB_ATTITUDE":
            pos, distance = row["pos_ned"], row["dist_m"]
            up = self.get("up_m_s", now, 0.3)
            if pos is None or distance is None or up is None:
                self.change("LAND", now, "climb telemetry unavailable")
            elif max(distance, self.ground_z - pos[2]) + max(0, up) * 0.4 >= min(cfg.get("pre_handoff_ceiling_m", 0.40), cfg["target_height_m"]):
                self.change("LAND", now, "climb height margin exhausted")
            elif elapsed >= cfg["climb_timeout_s"]:
                self.change("LAND", now, "flow transition timeout")
            else:
                self.query(now)
                distance, pos = row["dist_m"], row["pos_ned"]
                stamp = self.samples["dist_m"][1]
                if distance < 0.04:
                    self.clearance_stamp = None
                elif self.clearance_stamp is None:
                    self.clearance_stamp = stamp
                clearance_confirmed = self.clearance_stamp is not None and stamp > self.clearance_stamp
                continuous = cfg.get("continuous_climb") is True
                if not continuous and "launch_thrust_start" in cfg and self.floor_lift:
                    start = cfg["launch_thrust_start"]
                    cap = cfg["climb_thrust_max"]
                    duration = cfg.get("launch_ramp_s", 3.0)
                    if distance < 0.10 and elapsed < duration:
                        self.attitude(now, start + (cap - start) * elapsed / duration)
                        return
                    self.floor_lift = False
                    self.launch_transfer = True
                    self.control_at = now
                valid = (row["range_at_floor"] is False and distance >= cfg["transition_distance_m"]
                         and pos is not None and row["cs_opt_flow"] and row["xy_valid"])
                if not valid:
                    self.stable_at = None
                elif self.stable_at is None:
                    self.stable_at = now
                elif now - self.stable_at >= 0.2 and (not self.floor_lift or clearance_confirmed):
                    self.floor_lift = False
                    self.goal = tuple(pos)
                    self.final_z = self.ground_z - cfg["target_height_m"]
                    self.reference_at = now
                    self.change("HOVER_POSITION", now)
                if self.phase == "CLIMB_ATTITUDE":
                    initial, cap = cfg["climb_thrust_init"], cfg["climb_thrust_max"]
                    ramp = initial + (cap - initial) * min(1, elapsed / 2)
                    # Approach the staging height with a diminishing vertical speed demand.
                    remaining = 0.30 - distance
                    # Taper within a stopping-distance envelope (0.5 m/s² nominal).
                    desired_up = min(0.12, 0.08 * elapsed, math.sqrt(max(0.0, 2 * 0.5 * remaining)))
                    if remaining < 0:
                        desired_up = max(-0.12, 1.5 * remaining)
                    if continuous:
                        dt = max(0, min(0.1, now - getattr(self, "control_at", self.entered)))
                        self.control_at = now
                        if clearance_confirmed:
                            self.floor_lift = False
                        max_rise = (cap - cfg["launch_thrust_start"]) / cfg["launch_ramp_s"]
                        rate = max(-0.15, min(max_rise, desired_up - up))
                        command = self.thrust + rate * dt
                        self.attitude(now, max(cfg["launch_thrust_start"], min(cap, command)))
                        return
                    demand = initial + 0.10 * (desired_up - up)
                    # Accumulate lift bias slowly to support the actual vehicle weight.
                    dt = max(0, min(0.1, now - getattr(self, "control_at", now)))
                    self.control_at = now
                    bias = getattr(self, "lift_bias", 0.0)
                    candidate = max(-0.06, min(cap - initial, bias + 0.09 * (desired_up - up) * dt))
                    if initial - 0.08 <= demand + candidate <= ramp:
                        bias = candidate
                    if self.floor_lift:
                        rising = up > 0.02
                        if clearance_confirmed:
                            self.floor_lift = False
                            # Match the previous thrust on transfer; velocity feedback follows.
                            bias = max(-0.06, min(cap - initial, self.thrust - demand))
                        else:
                            # Build lift only while still at the floor and not rising.
                            previous = self.thrust
                            increment = 0.035 * dt if distance < 0.04 and not rising else 0
                            self.attitude(now, min(ramp, previous + increment))
                            return
                    self.lift_bias = bias
                    command = max(0.0, initial - 0.08, min(ramp, demand + bias))
                    if getattr(self, "launch_transfer", False):
                        if elapsed >= cfg.get("launch_ramp_s", 3.0) and distance < 0.10 and dt == 0:
                            self.thrust = cap
                        command = max(self.thrust - 0.15 * dt, min(self.thrust + 0.15 * dt, command))
                    self.attitude(now, command)
        if self.phase == "HOVER_POSITION" and self.ground_flow:
            if not estimation_ok or row["local_position_invalid"] is True or row["offboard_control_signal_lost"] is True:
                self.change("LAND", now, "position or range unavailable")
            else:
                near_hover = cfg["target_height_m"] - 0.15
                self.hover_height_reached |= max(self.ground_z - row["pos_ned"][2],
                                                 row["dist_m"] - self.ground_distance) >= near_hover
            if (self.phase == "HOVER_POSITION" and not row["flow_healthy_in_flight"]
                    and (self.hover_height_reached or self.goal[2] <= self.final_z)):
                if self.flow_lost_at is None:
                    self.flow_lost_at = now
                if now - self.flow_lost_at >= 2.5:
                    self.change("LAND", now, "optical flow loss")
            elif self.phase == "HOVER_POSITION":
                self.flow_lost_at = None
        if self.phase == "HOVER_POSITION":
            pos = row["pos_ned"]
            dt = min(0.1, now - self.reference_at)
            self.reference_at = now
            reference_speed = min(0.12, 0.08 * (now - self.entered))
            if self.ground_flow:
                # Build the initial position demand faster, then taper to hover speed.
                reference_height = self.ground_z - self.goal[2]
                launch_speed = max(0.12, min(0.20, 0.12 + 0.8 * (0.20 - reference_height)))
                reference_speed = min(launch_speed, 0.20 * (now - self.entered))
            step = reference_speed * dt
            dz = max(-step, min(step, self.final_z - self.goal[2]))
            self.goal = (self.goal[0], self.goal[1], self.goal[2] + dz)
            range_in_band = (not self.ground_flow or
                             abs(row["dist_m"] - self.ground_distance - cfg["target_height_m"]) <= 0.15)
            recipe = recipe_name(cfg)
            reference_ready = abs(self.goal[2] - self.final_z) < .001
            # Hover may begin its timer as soon as measured height enters the band.
            # Routes wait for the ascent reference before any horizontal motion.
            if self.recipe_runtime is None:
                home = (self.goal[0], self.goal[1], self.ground_z)
                self.recipe_runtime = MissionSteps(cfg, home, self.yaw, now,
                                                  self.home_reset_counter)
            reset = self.frame_counter(now) if self.needs_frame else self.home_reset_counter
            frame_ok = not self.needs_frame or reset is not None
            decision, self.recipe_record = self.recipe_runtime.decide(RecipeInput(
                now, pos, mode=mode, armed=armed, position_valid=pos is not None and frame_ok,
                reset_counter=reset, visual=self.visual_observation,
                position_source_ms=self.positions.stamp_ms,
                advance=(not self.hold_interrupted and range_in_band and (recipe == "hover" or reference_ready)
                         and pos is not None and abs(pos[2] - self.final_z) <= .15
                         and (not self.ground_flow or row["flow_healthy_in_flight"]))))
            self.hold_interrupted = False
            if decision.phase == "TAKEOVER":
                self.change("TAKEOVER", now, decision.reason)
                return
            self.goal = (*decision.goal[:2], self.goal[2])
            if decision.land:
                self.change("LAND", now, decision.reason)
            else:
                climb_feedforward = 0.0
                if self.ground_flow and cfg.get("launch_velocity_feedforward") is True:
                    ramp_speed = min(0.60, 0.20 + 0.40 * (now - self.entered))
                    remaining_height = max(0.0, pos[2] - self.final_z)
                    climb_feedforward = min(ramp_speed, 2.0 * remaining_height)
                if self.flow_lost_at is not None:
                    climb_feedforward = min(climb_feedforward, self.last_feedforward)
                    self.pause_feedforward = climb_feedforward
                elif self.pause_feedforward is not None:
                    limit = self.last_feedforward + 0.4 * dt
                    if climb_feedforward <= limit:
                        self.pause_feedforward = None
                    else:
                        climb_feedforward = limit
                self.send_position(now, climb_feedforward)
        if self.phase == "LAND":
            self.landing.observe(mode, armed)
            if not self.land_sent:
                self.link.mav.command_long_send(
                    *self.target, M.MAV_CMD_NAV_LAND, 0, 0, 0, 0,
                    math.nan, math.nan, math.nan, math.nan)
                self.land_sent = True
            if (armed is False and self.get("landed", now, 2) is True
                    and all(self.samples[key][1] > self.entered for key in ("armed", "landed"))):
                self.change("DONE", now, self.reason or self.landing.error)
            elif now - self.entered >= 20:
                self.change("ABORT", now, "landing confirmation timeout")


def validate_config(cfg):
    """Validate only active controls; position takeoff has no thrust-ramp knobs."""
    validate_recipe(cfg)
    keys = ["min_battery_voltage_v", "max_tilt_deg"]
    if cfg.get("position_takeoff") is not True:
        keys += ["climb_timeout_s", "transition_distance_m"]
        initial, maximum = cfg["climb_thrust_init"], cfg["climb_thrust_max"]
        if not 0 <= initial <= maximum <= 1:
            raise ValueError("climb thrust must be ordered within [0, 1]")
    for key in keys:
        value = cfg[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key} must be positive and finite")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "status", "run"):
        command = commands.add_parser(name)
        command.add_argument("--config", type=Path, required=True)
        command.add_argument("--observation", type=Path, help="Atomic latest calibrated observation JSON")
        if name != "run":
            command.add_argument("--seconds", type=float, default=25 if name == "status" else 5)
        else:
            command.add_argument("--output", type=Path, required=True)
            command.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text())
    try:
        validate_config(cfg)
    except (ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    seconds = getattr(args, "seconds", 5)
    if not math.isfinite(seconds) or seconds <= 0:
        parser.error("--seconds must be positive and finite")
    if getattr(args, "execute", False) and cfg.get("execution_enabled") is not True:
        parser.error("execution disabled by config")
    output = getattr(args, "output", None)
    if output:
        output.mkdir(parents=True, exist_ok=True)
    if cfg.get("recipe") == "green_standoff" and getattr(args, "execute", False) and args.observation is None:
        parser.error("green_standoff requires --observation with calibrated NED bearings")
    link = mavutil.mavlink_connection(cfg["device"], baud=cfg["baud"], source_system=245, source_component=191)
    flight = Hover(link, cfg, time.monotonic(), getattr(args, "execute", False))
    trace = (output / "trace.jsonl").open("x") if output else None
    last_event = wait_state = None
    next_print = wait_start = flight.start
    try:
        while flight.phase not in ("DONE", "ABORT", "TAKEOVER"):
            now = time.monotonic()
            for _ in range(128):
                msg = link.recv_match(blocking=False)
                if msg is None:
                    break
                flight.receive(msg, now)
            if args.command == "status" and flight.get("armed", now, 2) is False:
                flight.query(now)
            flight.last_output = None
            if args.observation:
                try:
                    flight.visual_observation = read_observation(args.observation)
                except (OSError, ValueError, TypeError):
                    flight.visual_observation = None
            flight.tick(now)
            if args.command == "status" or flight.execute:
                row = flight.snapshot(now)
                event = (flight.phase, row["mode"], row["armed"], flight.reason)
                waiting = tuple(flight.blockers(row, now)) if flight.phase == "PREFLIGHT" else ()
                if waiting != wait_state:
                    wait_state, wait_start = waiting, now
                if now >= next_print or event != last_event:
                    detail = flight.reason or (f"等待 {','.join(waiting)} {now-wait_start:.1f}s"
                                               if waiting else "預檢就緒" if flight.phase == "PREFLIGHT" else "")
                    print(f"{flight.status_line(row, now)} | {detail}", flush=True)
                    next_print, last_event = now + 1, event
            if trace:
                trace.write(json.dumps(flight.snapshot(now)) + "\n")
            if not flight.execute and now - flight.start >= seconds:
                break
            time.sleep(max(0, now + 0.05 - time.monotonic()))
    except (OSError, KeyboardInterrupt) as exc:
        flight.change("ABORT", time.monotonic(), str(exc) or "interrupted")
    finally:
        if trace:
            trace.close()
        link.close()
    result = flight.summary(time.monotonic(), status=args.command == "status")
    if args.command == "status":
        return int(not result["preflight"])
    if output:
        (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    if output is not None and flight.ground_flow:
        armed = {True: "已解鎖", False: "未解鎖", None: "解鎖狀態未知"}[result["armed"]]
        if not flight.execute:
            detail = " | 基本遙測通過" if result["telemetry_ready"] else " | 基本遙測失敗"
            detail += " | 完整准入未評估"
        else:
            detail = f" | {flight.reason}" if flight.reason else ""
        print(f"{flight.phase} | {result['mode'] or '模式未知'} | {armed}{detail}")
    else:
        print(json.dumps(result, indent=2))
    return int(not result["mission_completed" if flight.execute else "telemetry_ready"])


if __name__ == "__main__":
    raise SystemExit(main())
