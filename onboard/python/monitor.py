"""RK3576 foreground monitor. Vision failures and telemetry age are independent."""
import argparse
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from enum import Enum
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from typing import Dict, Optional

RELEASE = Path(__file__).resolve().parents[1]
LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))


class HealthState(str, Enum):
    NOT_CONFIGURED = "NOT_CONFIGURED"
    STARTING = "STARTING"
    LIVE = "LIVE"
    STALE = "STALE"
    FAILED = "FAILED"
    STOPPED = "STOPPED"


@dataclass(frozen=True)
class ModuleHealth:
    state: HealthState
    runtime_available: bool
    last_update_monotonic_ns: Optional[int]
    update_clock_epoch: str
    update_semantics: str
    age_s: Optional[float]
    freshness_limit_s: float
    error: Optional[str]


@dataclass(frozen=True)
class SystemHealth:
    schema_version: int
    evaluated_monotonic_ns: int
    clock_domain: str
    clock_epoch: str
    modules: Dict[str, ModuleHealth]


def module_health(*, now_ns: int, configured: bool, available: bool,
                  last_update_ns: Optional[int], semantics: str, ttl_s: float,
                  clock_epoch: str, update_clock_epoch: Optional[str] = None,
                  error: Optional[str] = None, stopped: bool = False) -> ModuleHealth:
    """Evaluate local receipt/publication age. No sensor-clock mapping is implied."""
    if type(now_ns) is not int or now_ns < 0:
        raise ValueError("health evaluation requires nonnegative integer monotonic ns")
    if type(ttl_s) not in (int, float) or not math.isfinite(ttl_s) or ttl_s <= 0:
        raise ValueError("health freshness limit must be finite and positive")
    if last_update_ns is not None and (type(last_update_ns) is not int or last_update_ns < 0):
        raise ValueError("health update requires nonnegative integer monotonic ns or null")
    update_epoch = clock_epoch if update_clock_epoch is None else update_clock_epoch
    if last_update_ns is not None and update_epoch != clock_epoch:
        age_s = None
        error = error or "health update belongs to a different host boot"
    else:
        age_s = None if last_update_ns is None else (now_ns - last_update_ns) / 1e9
    if age_s is not None and age_s < 0:
        age_s = None
        error = error or "update timestamp is ahead of the local clock"
    if not configured:
        state = HealthState.NOT_CONFIGURED
    elif error:
        state = HealthState.FAILED
    elif stopped:
        state = HealthState.STOPPED
    elif last_update_ns is None and available:
        state = HealthState.STARTING
    elif not available or age_s is None or age_s >= ttl_s:
        state = HealthState.STALE
    else:
        state = HealthState.LIVE
    return ModuleHealth(state, available, last_update_ns, update_epoch, semantics, age_s, ttl_s, error)


def sample_health(state, *, now_ns, clock_epoch, vision_configured, vision_available,
                  telemetry_configured, telemetry_available, status_interval_s, telemetry_ttl_s):
    """Sample only the modules owned by this monitor, at its existing publication rate."""
    terminal = state["phase"] in ("STOPPED", "FAILED")
    vision = state.get("vision") or {}
    telemetry = state.get("telemetry") or {}
    vision_failed = state.get("vision_health") == "FAILED"
    modules = {
        "monitor": module_health(
            now_ns=now_ns, clock_epoch=clock_epoch, configured=True,
            available=not terminal, last_update_ns=now_ns,
            semantics="status_publication", ttl_s=max(3.0, 3 * status_interval_s),
            error=state.get("error"), stopped=terminal),
        "vision": module_health(
            now_ns=now_ns, clock_epoch=clock_epoch, configured=vision_configured,
            available=vision_available and not terminal,
            last_update_ns=vision.get("last_received_ns"), semantics="input_frame_receipt",
            ttl_s=3.0, error="vision worker failed" if vision_failed else None, stopped=terminal),
        "telemetry": module_health(
            now_ns=now_ns, clock_epoch=clock_epoch, configured=telemetry_configured,
            available=telemetry_available and not terminal,
            last_update_ns=telemetry.get("heartbeat_received_monotonic_ns"),
            semantics="px4_heartbeat_receipt", ttl_s=telemetry_ttl_s, stopped=terminal),
    }
    state["system_health"] = asdict(SystemHealth(1, now_ns, "linux_monotonic", clock_epoch, modules))


def refresh_health(state, *, now_ns, clock_epoch, runtime_available):
    """Read-only status view. Recorded snapshots keep their original evaluation time."""
    snapshot = state.get("system_health")
    if snapshot is None:  # P1 recordings predate the versioned health snapshot.
        return
    if snapshot["schema_version"] != 1 or snapshot["clock_domain"] != "linux_monotonic":
        raise ValueError("unsupported monitor health schema or clock domain")
    same_boot = snapshot["clock_epoch"] == clock_epoch
    modules = {}
    for name, previous in snapshot["modules"].items():
        configured = previous["state"] != HealthState.NOT_CONFIGURED
        error = previous["error"]
        if configured and not same_boot:
            error = "health snapshot belongs to a different host boot"
        elif configured and not runtime_available and previous["state"] != HealthState.STOPPED:
            error = error or "monitor is no longer running"
        modules[name] = module_health(
            now_ns=now_ns, clock_epoch=clock_epoch, configured=configured,
            update_clock_epoch=previous["update_clock_epoch"],
            available=previous["runtime_available"] and runtime_available,
            last_update_ns=previous["last_update_monotonic_ns"],
            semantics=previous["update_semantics"], ttl_s=previous["freshness_limit_s"],
            error=error, stopped=previous["state"] == HealthState.STOPPED)
    monitor_health = modules["monitor"]
    if state["phase"] not in ("STOPPED", "FAILED") and monitor_health.state != HealthState.LIVE:
        if monitor_health.state == HealthState.FAILED:
            state.update(phase="FAILED", passed=False, error=monitor_health.error)
        else:
            state.update(phase="DEGRADED", error="monitor status publication expired")
        invalidate_sources(state)
    if monitor_health.state == HealthState.LIVE:
        if state["phase"] == "RUNNING" and any(
                module.state not in (HealthState.LIVE, HealthState.NOT_CONFIGURED)
                for name, module in modules.items() if name != "monitor"):
            state["phase"] = "DEGRADED"
        invalidate_sources(state, vision_invalid=modules["vision"].state != HealthState.LIVE,
                           telemetry_invalid=modules["telemetry"].state != HealthState.LIVE)
    if state.get("vision"):
        state["vision"]["age_s"] = modules["vision"].age_s
    telemetry = state.get("telemetry", {})
    if "heartbeat_age_s" in telemetry:
        telemetry["heartbeat_age_s"] = modules["telemetry"].age_s
    for field in telemetry.get("fields", {}).values():
        receipt = field.get("received_monotonic_ns")
        age = (now_ns - receipt) / 1e9 if same_boot and receipt is not None else None
        field["age_s"] = age if age is not None and age >= 0 else None
        if age is None or not 0 <= age < modules["telemetry"].freshness_limit_s:
            field.update(valid=False, values=None)
    state["system_health"] = asdict(SystemHealth(1, now_ns, "linux_monotonic", clock_epoch, modules))
    if state.get("runtime") is not None:
        from runtime_coordinator import refresh_cached_snapshot
        from runtime_contracts import Timestamp
        state["runtime"] = refresh_cached_snapshot(
            state["runtime"], Timestamp(now_ns, "linux_monotonic", clock_epoch, "status_query"),
            max_age_s=modules["monitor"].freshness_limit_s,
            health=typed_health(state["system_health"]),
            force_invalid=state["phase"] in ("STOPPED", "FAILED") or
                          modules["monitor"].state != HealthState.LIVE)


def runtime_health(state, *, now_ns, clock_epoch, configured, recording=False, vio_configured=False):
    """Extend original health with observable producer and passive builder lifecycle."""
    modules = state["system_health"]["modules"]
    terminal = state["phase"] in ("STOPPED", "FAILED")
    camera = state.get("vision") or {}
    for name in ("camera", "perception", "tracking"):
        modules[name] = asdict(module_health(
            now_ns=now_ns, clock_epoch=clock_epoch, configured=configured,
            available=modules["vision"]["runtime_available"],
            last_update_ns=camera.get("last_received_ns"),
            semantics="frame_receipt_process_liveness", ttl_s=3.0, stopped=terminal,
            error=modules["vision"]["error"]))
    for name, enabled in (("state_builder", True), ("observation_builder", True),
                          ("navigation", False), ("policy", False),
                          ("runtime_recording", recording), ("vio", vio_configured)):
        modules[name] = asdict(module_health(
            now_ns=now_ns, clock_epoch=clock_epoch, configured=enabled,
            available=enabled and not terminal,
            last_update_ns=now_ns if enabled and name != "vio" else None,
            semantics="passive_runtime_evaluation" if name != "vio" else "typed_snapshot_receipt",
            ttl_s=3.0, stopped=terminal))


def typed_health(snapshot):
    return SystemHealth(snapshot["schema_version"], snapshot["evaluated_monotonic_ns"],
                        snapshot["clock_domain"], snapshot["clock_epoch"],
                        {name: ModuleHealth(**{**value, "state": HealthState(value["state"])})
                         for name, value in snapshot["modules"].items()})


def load_config(path):
    def object_pairs(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate configuration key")
        return result

    with path.open("rb") as source:
        raw = source.read(8193)
    if len(raw) > 8192:
        raise ValueError("monitor configuration exceeds 8192 bytes")
    values = json.loads(raw, object_pairs_hook=object_pairs)
    limits = {"duration_s": (1, 600), "max_frames": (1, 36000),
              "record_max_bytes": (1, 2**30), "queue_capacity": (1, 8),
              "tracking_timeout_s": (0.1, 5), "status_interval_s": (0.25, 5)}
    if not isinstance(values, dict) or set(values) != set(limits) | {"camera", "telemetry"}:
        raise ValueError("monitor config has missing or unknown keys")
    for name, (minimum, maximum) in limits.items():
        value = values[name]
        if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
            raise ValueError(f"{name} outside [{minimum}, {maximum}]")
        if name in ("max_frames", "record_max_bytes", "queue_capacity") and type(value) is not int:
            raise ValueError(f"{name} must be an integer")
    return values, hashlib.sha256(raw).hexdigest()


def camera_config(values):
    from rm27_tracking.camera import CameraConfig
    values = dict(values)
    device = values.get("device", "")
    if not isinstance(device, str) or not device.startswith("/dev/v4l/by-id/"):
        raise ValueError("live camera requires a stable /dev/v4l/by-id/ device")
    for key in ("required_driver", "strict_mode"):
        if key in values:
            raise ValueError(f"{key} is fixed by the monitor")
    camera = CameraConfig(**values, strict_mode=True, required_driver="uvcvideo")
    if camera.width is None or camera.timeout_s > 5 or camera.restart_attempts > 3 or camera.restart_delay_s > 2:
        raise ValueError("live camera requires dimensions and bounded timeout/restart settings")
    return camera


def proc_stats(pid):
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] == "Z":
            return None
        return {"start_ticks": int(fields[19]), "cpu_ticks": int(fields[11]) + int(fields[12]),
                "rss_bytes": int(fields[21]) * os.sysconf("SC_PAGE_SIZE")}
    except (FileNotFoundError, ProcessLookupError):
        return None


def temperatures():
    result = {}
    for path in Path("/sys/class/thermal").glob("thermal_zone*"):
        try:
            result[(path / "type").read_text().strip()] = int((path / "temp").read_text()) / 1000
        except (OSError, ValueError):
            continue
    return result


def json_file(path):
    return json.loads(path.read_text())


def publish(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, allow_nan=False) + "\n")
    temp.replace(path)


def monitor(args, config, config_hash):
    live_camera = args.command != "replay" and config["camera"] is not None
    vision = live_camera or args.command == "replay"
    if args.command == "record" and not live_camera:
        raise ValueError("record requires a configured USB camera")
    if args.command == "record" and config["duration_s"] > 60:
        raise ValueError("record profile duration must be <=60 seconds")
    receiver = None
    if args.command != "replay" and config["telemetry"] is not None:
        from telemetry import Telemetry
        receiver = Telemetry(**config["telemetry"])
    if not vision and receiver is None:
        raise ValueError("configure at least one monitor source")

    if RELEASE == args.out or RELEASE in args.out.parents:
        raise ValueError("run data must be outside the installed release")
    args.out.mkdir(parents=True)
    # The child uses this snapshot, so edits to the source config cannot race startup.
    publish(args.out / "effective-config.json", config)
    clock_epoch = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    state = {"pid": os.getpid(), "pid_start_ticks": proc_stats(os.getpid())["start_ticks"],
             "config_sha256": config_hash, "release": args.release, "phase": "STARTING"}
    status = args.out / "status.json"

    from runtime_coordinator import RuntimeCoordinator
    from runtime_contracts import Timestamp, VIOState, contract_to_dict, contract_from_dict
    from runtime_adapters import perception_from_monitor, telemetry_from_monitor, vehicle_from_monitor
    from runtime_events import RuntimeEventWriter
    event_writer = (RuntimeEventWriter(args.out, max_bytes=16 * 1024 * 1024, max_events=10000)
                    if getattr(args, "runtime_record", False) or args.command == "record" else None)
    runtime = RuntimeCoordinator(writer=event_writer)
    telemetry_epoch = None

    def update_health():
        nonlocal telemetry_epoch
        sample_health(
            state, now_ns=time.monotonic_ns(), clock_epoch=clock_epoch,
            vision_configured=vision, vision_available=child is not None and child.poll() is None,
            telemetry_configured=receiver is not None,
            telemetry_available=receiver is not None and receiver.sock is not None,
            status_interval_s=config["status_interval_s"],
            telemetry_ttl_s=receiver.ttl / 1e9 if receiver else 3.0)
        now_ns = time.monotonic_ns()
        runtime_health(state, now_ns=now_ns, clock_epoch=clock_epoch,
                       configured=vision, recording=event_writer is not None,
                       vio_configured=getattr(args, "vio_state", None) is not None)
        current_epoch = (state.get("telemetry") or {}).get("epoch")
        if current_epoch is not None:
            if telemetry_epoch is not None and current_epoch != telemetry_epoch:
                runtime.reset_channel("vehicle",
                    Timestamp(now_ns, "linux_monotonic", clock_epoch, "source_reset_observed"),
                    "telemetry_epoch_changed")
            telemetry_epoch = current_epoch
        inputs = {"perception": perception_from_monitor(state.get("vision"), clock_epoch),
                  "telemetry": telemetry_from_monitor(state.get("telemetry"), clock_epoch),
                  "vehicle": vehicle_from_monitor(state.get("telemetry"),
                      host_clock_epoch=clock_epoch if (config.get("telemetry") or {}).get("timesync") else None)}
        vio_path = getattr(args, "vio_state", None)
        if vio_path is not None:
            try:
                with vio_path.open("rb") as stream:
                    raw = stream.read(65537)
                if len(raw) > 65536:
                    raise ValueError("VIO state snapshot exceeds 64 KiB")
                value = contract_from_dict(json.loads(raw))
                if type(value) is not VIOState:
                    raise ValueError("VIO input requires VIOState")
                inputs["vio"] = value
                state.pop("vio_input_error", None)
            except (OSError, ValueError, TypeError) as failure:
                state["vio_input_error"] = str(failure)
        for channel, value in inputs.items():
            if value is not None:
                runtime.ingest(channel, value)
        if "vio" in inputs:
            value = inputs["vio"]
            receipt = value.stamp.timestamp_ns if (value.stamp.clock_domain == "linux_monotonic" and
                                                   value.stamp.clock_epoch == clock_epoch) else None
            state["system_health"]["modules"]["vio"] = asdict(module_health(
                now_ns=now_ns, clock_epoch=clock_epoch, configured=True, available=True,
                last_update_ns=receipt, semantics="source_time_if_host_clock_mapped", ttl_s=3.0,
                stopped=state["phase"] in ("STOPPED", "FAILED")))
        if state.get("vio_input_error"):
            state["system_health"]["modules"]["vio"]["error"] = state["vio_input_error"]
            state["system_health"]["modules"]["vio"]["state"] = HealthState.FAILED
        state["runtime"] = runtime.evaluate(
            Timestamp(now_ns, "linux_monotonic", clock_epoch, "runtime_evaluation"),
            typed_health(state["system_health"]))
        if runtime.recording_error is not None:
            state["system_health"]["modules"]["runtime_recording"]["state"] = HealthState.FAILED
            state["system_health"]["modules"]["runtime_recording"]["error"] = runtime.recording_error


    child = None
    update_health()
    publish(status, state)
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    began = time.monotonic()
    ever_live = False
    error = None
    observed_exit = False
    try:
        with ExitStack() as stack:
            if receiver:
                stack.enter_context(receiver)
            samples = stack.enter_context((args.out / "samples.jsonl").open("x"))
            if vision:
                child_args = [sys.executable, "-IB", __file__, "_vision", "--config",
                              args.out / "effective-config.json", "--out", args.out / "vision",
                              "--mode", args.command, "--release", args.release,
                              "--detector", args.detector, "--green-config", args.green_config]
                if args.command == "replay":
                    child_args += ["--input", args.input]
                stderr = stack.enter_context((args.out / "vision.stderr").open("x"))
                child = subprocess.Popen(child_args, start_new_session=True, stderr=stderr)
            next_sample = began
            while not stopped:
                if receiver:
                    receiver.poll()
                now = time.monotonic()
                elapsed = now - began
                child_code = child.poll() if child else None
                if now >= next_sample or (child_code is not None and not observed_exit):
                    observed_exit |= child_code is not None
                    camera = None
                    path = args.out / "vision/vision.json"
                    if path.is_file():
                        camera = json_file(path)
                        age = (time.monotonic_ns() - camera["last_received_ns"]) / 1e9
                        camera["age_s"] = age
                        if child_code is not None or not 0 <= age < 3:
                            camera["result"] = None
                    camera_health = ("NOT_CONFIGURED" if not vision else "FAILED" if child_code not in (0, None)
                                     else "LIVE" if camera and camera["result"] is not None else "STALE")
                    telemetry = receiver.status() if receiver else {"link": "NOT_CONFIGURED"}
                    good = camera_health in ("LIVE", "NOT_CONFIGURED") and telemetry["link"] in ("LIVE", "NOT_CONFIGURED")
                    ever_live |= good
                    state.update(phase="RUNNING" if good else "DEGRADED",
                                 vision_health=camera_health, vision=camera, telemetry=telemetry,
                                 elapsed_s=elapsed, temperatures_c=temperatures(),
                                 cpu_ticks_per_second=os.sysconf("SC_CLK_TCK"),
                                 resources={"monitor": proc_stats(os.getpid()),
                                            "vision": proc_stats(child.pid) if child else None,
                                            "detector": proc_stats(camera["detector_pid"]) if camera else None})
                    update_health()
                    publish(status, state)
                    if now >= next_sample:
                        samples.write(json.dumps(state, allow_nan=False) + "\n")
                        samples.flush()
                        next_sample = now + config["status_interval_s"]
                if child_code is not None and (not receiver or args.command == "record"):
                    break
                if elapsed >= config["duration_s"] + (3 if vision else 0):
                    break
                time.sleep(0.025)
    except Exception as failure:
        error = str(failure)
    finally:
        if child is not None:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=7)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
                    error = "vision exceeded shutdown deadline"
            # A detector must not survive an unexpected exit of its Python parent.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            if child.returncode != 0:
                error = error or f"vision exited {child.returncode}, see vision.stderr"
        if not ever_live and not stopped and not (vision and child and child.returncode == 0 and not receiver):
            error = error or "configured sources did not become healthy together"
        state.update(phase="FAILED" if error else "STOPPED", passed=error is None, error=error)
        invalidate_sources(state)
        update_health()
        if event_writer is not None:
            event_writer.finish(complete=error is None, reason=error or "completed")
        publish(status, state)
    if error:
        raise RuntimeError(error)


def invalidate_sources(state, *, vision_invalid=True, telemetry_invalid=True):
    vision = state.get("vision")
    if vision and vision_invalid:
        vision["result"] = None
        state["vision_health"] = "STALE" if state["vision_health"] != "FAILED" else "FAILED"
    if telemetry_invalid:
        telemetry = state.get("telemetry", {})
        if telemetry.get("link") == "LIVE":
            telemetry["link"] = "STALE"
        for field in telemetry.get("fields", {}).values():
            field.update(valid=False, values=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "record", "replay", "_vision"):
        sub = commands.add_parser(name)
        sub.add_argument("--config", type=Path, default=RELEASE / "configs/monitor.json")
        sub.add_argument("--out", type=Path, required=True)
        sub.add_argument("--detector", type=Path, default=RELEASE / "bin/dart_rgb_stream")
        sub.add_argument("--green-config", type=Path, default=RELEASE / "configs/green.conf")
        sub.add_argument("--release", default="development")
        sub.add_argument("--runtime-record", action="store_true")
        sub.add_argument("--vio-state", type=Path)

        if name == "replay":
            sub.add_argument("--input", type=Path, required=True)
        elif name == "_vision":
            sub.add_argument("--input", type=Path)
            sub.add_argument("--mode", required=True)
    for name in ("status", "stop"):
        commands.add_parser(name).add_argument("--out", type=Path, required=True)
    commands.add_parser("replay-events").add_argument("--out", type=Path, required=True)
    commands.add_parser("check-monitor")
    args = parser.parse_args()
    if args.command != "check-monitor":
        args.out = args.out.resolve()
    try:
        if args.command == "check-monitor":
            import cv2
            import numpy
            from telemetry import mav
            from vision import CameraSource
            subprocess.run([RELEASE / "bin/dart_rgb_stream", "--help"], check=True)
            print(f"PASS monitor dependencies OpenCV={cv2.__version__} NumPy={numpy.__version__} MAVLink={mav.WIRE_PROTOCOL_VERSION}")
        elif args.command == "replay-events":
            from runtime_coordinator import replay_runtime
            print(json.dumps(replay_runtime(args.out), indent=2))
        elif args.command in ("status", "stop"):
            state = json_file(args.out / "status.json")
            if args.command == "stop" and state["phase"] not in ("STOPPED", "FAILED"):
                health = state.get("system_health")
                boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
                if health is not None and health["clock_epoch"] != boot:
                    raise ValueError("recorded monitor belongs to a different host boot")
                process = os.pidfd_open(state["pid"])
                try:
                    stats = proc_stats(state["pid"])
                    if not stats or stats["start_ticks"] != state["pid_start_ticks"]:
                        raise ValueError("recorded monitor PID is no longer running")
                    signal.pidfd_send_signal(process, signal.SIGTERM)
                finally:
                    os.close(process)
            if args.command == "status" and state["phase"] not in ("STOPPED", "FAILED"):
                stats = proc_stats(state["pid"])
                if not stats or stats["start_ticks"] != state["pid_start_ticks"]:
                    state.update(phase="FAILED", passed=False, error="monitor is no longer running")
                    invalidate_sources(state)
            if args.command == "status":
                stats = proc_stats(state["pid"])
                refresh_health(
                    state, now_ns=time.monotonic_ns(),
                    clock_epoch=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                    runtime_available=bool(stats and stats["start_ticks"] == state["pid_start_ticks"]))
            print(json.dumps(state, indent=2))
        else:
            config, config_hash = load_config(args.config)
            if args.command == "_vision":
                from vision import run_vision
                camera = camera_config(config["camera"]) if args.input is None else None
                run_vision(config, args.out, args.detector, args.green_config, mode=args.mode, camera=camera,
                           replay=args.input.resolve() if args.input else None,
                           source_id=camera.device if camera else "replay", version=args.release)
            else:
                monitor(args, config, config_hash)
    except (ImportError, ValueError, OSError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{args.command}: {error}\n")


if __name__ == "__main__":
    main()
