"""Run one local PX4 SIH roundtrip and check both the decision trace and simulator truth."""
import argparse
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time

from onboard.python import actions, mission_log as log, mission_replay, mission_sitl, mission_steps
from .sih_review import check_flight_modes, flight_samples, range_fusion_age, roundtrip_holds, sensor_gaps

ROOT = Path(__file__).resolve().parents[2]
# SIH quadx only. Never write this profile to a vehicle or to the mission JSON.
PROFILE = {
    "IMU_INTEG_RATE": 1000, "IMU_GYRO_RATEMAX": 1000,
    "EKF2_ACC_NOISE": 1., "EKF2_GYR_NOISE": .1, "EKF2_ASP_DELAY": 0., "EKF2_DELAY_MAX": 40,
    # The native GNSS generator reports 0.9 m for 0.2 m injected position noise.
    # PX4 uses NOAID_NOISE as an upper bound when GNSS is the sole horizontal aid.
    "EKF2_NOAID_NOISE": .5, "EKF2_TAU_POS": .1, "EKF2_TAU_VEL": .1,
    "EKF2_HGT_REF": 2, "EKF2_RNG_CTRL": 2, "EKF2_RNG_NOISE": .02,
    # SensorBaroSim injects 1 Pa RMS and no rotor wash. Keep both signs of
    # pressure innovation while the raw SIH range is below zero on the ground.
    "EKF2_BARO_NOISE": .15, "EKF2_GND_EFF_DZ": 0.,
    "MC_ROLL_P": 6.5, "MC_PITCH_P": 6.5, "MPC_XY_P": 2., "MPC_XY_VEL_P_ACC": 4.,
}
SETTLE_S = 3.  # Extra settling only. The original three-second joint hold still follows.
GROUND_S = 26.  # Average distinct disarmed measurements across about 208 SIH GNSS intervals.


def check_plan(cfg):
    plan = mission_steps.validate(cfg)
    hold = actions.Hold(3.)
    expected = (actions.Takeoff(.6), hold, actions.MoveForward(1.2, .4), hold,
                actions.ReturnHome(.4), hold, actions.Land())
    route = tuple(action for _, action in plan.steps)
    if cfg["recipe"] != "custom":
        route = (plan.launch, *route)
    if route != expected or cfg["mission_timeout_s"] != 90:
        raise ValueError("this SIH review requires the original 0.6 m / 1.2 m roundtrip")


def require_idle():
    if subprocess.run(["pgrep", "-x", "px4"], stdout=subprocess.DEVNULL).returncode != 1:
        raise ValueError("another PX4 instance may be active")


@contextmanager
def lockstep_cpu():
    """Let only the new PX4 process inherit one CPU. Restore the launcher on every exit."""
    allowed = os.sched_getaffinity(0)
    cpu = min(allowed)
    os.sched_setaffinity(0, {cpu})
    try:
        yield cpu
    finally:
        os.sched_setaffinity(0, allowed)


def run_px4(firmware, out, config):
    require_idle()
    for port in (14540, 14580, 14550):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("127.0.0.1", port))
    env = {k: v for k, v in os.environ.items() if not k.startswith("PX4_")}
    env.update({f"PX4_PARAM_{k}": str(v) for k, v in PROFILE.items()}, PX4_SIM_MODEL="sihsim_quadx")
    with (out/"px4.log").open("w") as log:
        # Only this emulator and its worker threads share a CPU. Multi-core
        # lockstep intermittently stalled the SIH GPS, barometer and magnetometer.
        with lockstep_cpu() as cpu:
            px4 = subprocess.Popen([firmware/"bin/px4", "-d", firmware/"etc", "-w", out],
                                   cwd=out, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            time.sleep(20)  # Let the native GNSS estimator initialise before collecting home.
            if px4.poll() is not None:
                raise ValueError("PX4 exited during startup")
            with (out/"px4-params.txt").open("w") as params:
                subprocess.run([firmware/"bin/px4-param", "show", "-a"], cwd=out, env=env,
                               check=True, stdout=params, timeout=5)
            subprocess.run([sys.executable, "-m", "onboard.python.mission_sitl", "--config", config,
                            "--output", out/"mission", "--settle-s", str(SETTLE_S),
                            "--ground-s", str(GROUND_S)], cwd=ROOT, check=True,
                           stdout=log, stderr=subprocess.STDOUT)
        finally:
            px4.send_signal(signal.SIGINT)
            try:
                px4.wait(timeout=10)
            except subprocess.TimeoutExpired:
                px4.kill()
                px4.wait()
                raise
    return cpu


def check_home(rows, summary, window):
    """Reconstruct the frozen SIH start point before the first mode request."""
    positions = {}
    previous = -1.
    for row in rows:
        now = row["t"]
        if (row["phase"] != "PRIME" or row["armed"] is not False or row["landed"] is not True
                or not previous < now < math.inf):
            raise ValueError("invalid disarmed averaging window")
        previous = now
        positions[row["position_time_boot_ms"]] = row["pos_ned"]
        if now-rows[0]["t"] > window:
            break
    else:
        raise ValueError("incomplete disarmed averaging window")
    mean = [math.fsum(axis)/len(positions) for axis in zip(*positions.values(), strict=True)]
    if (len(positions) < 2 or len(positions) != summary["ground_samples"]
            or summary["ground_window_s"] != window or summary["home_ned"] != mean):
        raise ValueError("ground samples or home reference mismatch")


def assess(out):
    from pyulog import ULog

    mission = out/"mission"
    cfg = json.loads((mission/"config.json").read_text())
    check_plan(cfg)
    summary = json.loads((mission/"summary.json").read_text())
    rows = list(map(json.loads, (mission/"trace.jsonl").read_text().splitlines()))
    check_home(rows, summary, GROUND_S)
    end = rows[-1]
    if not (summary["passed"] is True and end["terminal"] and end["phase"] == "LAND"
            and end["land_ack"] == 0 and end["landed"] and not end["armed"]):
        raise ValueError("incomplete SIH landing")
    replay = mission_replay.replay_trace(cfg, rows, out/"replay")
    log, = out.glob("log/*/*.ulg")
    ulog = ULog(str(log))
    expected = dict(PROFILE, SYS_AUTOSTART=10040)
    if (any(not math.isclose(ulog.initial_parameters[k], v, abs_tol=1e-6) for k, v in expected.items())
            or any(k in expected and not math.isclose(value, expected[k], abs_tol=1e-6)
                   for _, k, value in ulog.changed_parameters)):
        raise ValueError("unexpected SIH parameters")
    samples, start, stop, _ = flight_samples(ulog)
    check_flight_modes(ulog, start, stop)
    holds = roundtrip_holds(samples, start, stop, rows, summary["home_ned"])
    failed = [phase for phase, duration in holds.items() if duration < 3.]
    gaps, interrupted = sensor_gaps(ulog, start, stop)
    errors = [] if replay["passed"] else ["decision replay failed"]
    if failed:
        errors.append("truth hold below 3 s at " + ", ".join(failed))
    if interrupted:
        errors.append("sensor gap in " + ", ".join(interrupted))
    return dict(passed=not errors, truth_hold_s=holds, reason=" / ".join(errors) or None,
                max_sensor_gap_ms=gaps, max_range_fusion_age_ms=range_fusion_age(ulog, start, rows),
                replay_decisions=replay["compared_decisions"], landed=True, armed=False)


def run(recipe, output, firmware):
    if recipe not in ("roundtrip", "custom"):
        raise ValueError("SIH evidence requires roundtrip or custom")
    out, firmware = output.resolve(), firmware.resolve()
    config = ROOT/f"configs/rk3576/{recipe}.json"
    check_plan(json.loads(config.read_text()))
    out.mkdir(parents=True, exist_ok=False)
    result = dict(passed=False, recipe=recipe, verification="closed-loop PX4 SIH quadx",
                  profile=PROFILE, settle_s=SETTLE_S, ground_window_s=GROUND_S,
                  hardware_execution=False)
    try:
        result["firmware_sha256"] = log.sha256(firmware/"bin/px4")
        shutil.copyfile(mission_sitl.__file__, out/"probe_source.py")
        result["simulator_cpu"] = run_px4(firmware, out, config)
        result.update(assess(out))
    except (ValueError, LookupError, TypeError, OSError, ImportError, subprocess.SubprocessError) as exc:
        result["reason"] = str(exc)
        summary = out/"mission/summary.json"
        if isinstance(exc, subprocess.CalledProcessError) and summary.is_file():
            result["reason"] = json.loads(summary.read_text()).get("reason") or str(exc)
    log.write_json(out/"summary.json", result)
    files = [out/"summary.json", out/"probe_source.py", out/"px4-params.txt", out/"px4.log",
             *out.glob("mission/*"), *out.glob("replay/*"), *out.glob("log/*/*.ulg")]
    log.manifest(out, files)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--firmware", type=Path, required=True, help="local px4_sitl_default build")
    parser.add_argument("--recipe", choices=("roundtrip", "custom"), default="roundtrip")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.recipe, args.output, args.firmware)
    print(json.dumps(result))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
