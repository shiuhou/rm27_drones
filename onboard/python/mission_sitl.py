"""Loopback PX4 SIH verification of position recipes with synthetic observations."""
import argparse
import json
import math
from pathlib import Path
import time
from pymavlink import mavutil
try:
    from .mission_steps import MissionSteps, Observation
except ImportError:
    from mission_steps import MissionSteps, Observation


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    cfg = json.loads(a.config.read_text())
    a.output.mkdir(parents=True, exist_ok=False)
    (a.output/"config.json").write_text(json.dumps(cfg, indent=2))
    link = mavutil.mavlink_connection("udpin:127.0.0.1:14540", source_system=245)
    M = mavutil.mavlink
    start = time.monotonic()
    hb = pos = home = None
    landed = False
    phase = "CONNECT"
    runtime = None
    goal = None
    armed = False
    sent = False
    last_command = 0
    failed = False
    result = {"passed": False, "verification": "PX4 SIH synthetic-map closed loop"}
    try:
        with (a.output/"trace.jsonl").open("w", buffering=1) as out:
            while time.monotonic()-start < 100:
                now = time.monotonic()-start
                while (msg := link.recv_match(blocking=False)) is not None:
                    if msg.get_type() == "HEARTBEAT" and msg.autopilot == M.MAV_AUTOPILOT_PX4:
                        hb = msg
                        armed = bool(msg.base_mode & M.MAV_MODE_FLAG_SAFETY_ARMED)
                    elif msg.get_type() == "LOCAL_POSITION_NED":
                        pos = (msg.x,msg.y,msg.z)
                    elif msg.get_type() == "EXTENDED_SYS_STATE":
                        landed = msg.landed_state == M.MAV_LANDED_STATE_ON_GROUND
                if hb is None or pos is None:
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
                offboard = ((hb.custom_mode >> 16) & 255) == 6
                if armed and phase not in ("PRIME", "LAND") and not offboard:
                    failed = True
                    phase = "LAND"
                if armed and offboard and phase == "PRIME":
                    phase = "CLIMB"
                if phase == "CLIMB" and abs(pos[2]-goal[2]) < .15:
                    runtime = MissionSteps(cfg,home,0,now)
                    phase = "RECIPE"
                if phase == "RECIPE":
                    visual = None
                    if cfg["recipe"] == "green_standoff":
                        target = cfg["target"]["position_ned_m"]
                        visual = Observation(cfg["target"]["id"],now,math.atan2(target[1]-pos[1],target[0]-pos[0]))
                    d = runtime.step(now,pos,visual=visual)
                    goal = d.goal
                    if d.land:
                        failed = not d.success
                        phase = "LAND"
                if phase == "LAND":
                    if not sent:
                        link.mav.command_long_send(1,1,M.MAV_CMD_NAV_LAND,0,0,0,0,math.nan,math.nan,math.nan,math.nan)
                        sent = True
                    if landed and not armed:
                        result["passed"] = not failed
                        break
                else:
                    link.mav.set_position_target_local_ned_send(int(now*1000),1,1,M.MAV_FRAME_LOCAL_NED,
                                                               0x9F8,*goal,0,0,0,0,0,0,0,0)
                out.write(json.dumps(dict(t=now,phase=phase,mode=mavutil.mode_string_v10(hb),subphase=runtime.phase if runtime else None,
                                          pos_ned=pos,target_ned=goal,armed=armed))+"\n")
                time.sleep(.05)
    finally:
        if armed and not sent:
            link.mav.command_long_send(1,1,M.MAV_CMD_NAV_LAND,0,0,0,0,math.nan,math.nan,math.nan,math.nan)
        link.close()
        result.update(phase=phase,home_ned=home,final_position=pos)
        (a.output/"summary.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
