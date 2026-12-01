"""Adapt owned Tracking frames to the owning detector's bounded RGB stream."""
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time

import cv2

from rm27_tracking.camera import CameraSource
from rm27_tracking.pipeline import ProcessingConfig, open_replay
from rm27_tracking.recording import RecordingWriter
from rm27_tracking.runtime import RuntimeConfig, run_pipeline


class Detector:
    def __init__(self, binary, config, timeout):
        self.binary, self.config, self.timeout = binary, config, timeout
        self.process = None
        self.last = None

    def __enter__(self):
        self.process = subprocess.Popen([self.binary, "--config", self.config], bufsize=0,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        os.set_blocking(self.process.stdin.fileno(), False)
        os.set_blocking(self.process.stdout.fileno(), False)
        return self

    def __exit__(self, *_):
        self.process.stdin.close()
        self.process.stdout.close()
        try:
            self.process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()

    def __call__(self, frame, image):
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        height, width = rgb.shape[:2]
        stamp = frame.original_received_monotonic_ns
        if stamp is None:
            stamp = frame.received_monotonic_ns
        stamp //= 1000
        if self.last is not None and self.last[0] == frame.stream_id and stamp <= self.last[1]:
            raise ValueError("detector receipt timestamp did not advance")
        self.last = (frame.stream_id, stamp)
        header = {"protocol": "rm27-camera-rgb-v1", "stream_epoch": frame.stream_id,
                  "source_sequence": frame.sequence, "receipt_timestamp_us": stamp,
                  "width": width, "height": height, "stride": width * 3}
        data = [memoryview((json.dumps(header) + "\n").encode()), memoryview(rgb).cast("B")]
        deadline = time.monotonic() + self.timeout
        with selectors.DefaultSelector() as poll:
            poll.register(self.process.stdin, selectors.EVENT_WRITE)
            for chunk in data:
                while chunk:
                    if time.monotonic() >= deadline or not poll.select(max(0, deadline - time.monotonic())):
                        raise TimeoutError("green detector input deadline")
                    chunk = chunk[os.write(self.process.stdin.fileno(), chunk):]
            poll.unregister(self.process.stdin)
            poll.register(self.process.stdout, selectors.EVENT_READ)
            reply = bytearray()
            while not reply.endswith(b"\n"):
                if time.monotonic() >= deadline or not poll.select(max(0, deadline - time.monotonic())):
                    raise TimeoutError("green detector response deadline")
                chunk = os.read(self.process.stdout.fileno(), 8192)
                if not chunk or len(reply) + len(chunk) > 65536:
                    raise RuntimeError("green detector exited or reply exceeds 64 KiB")
                reply.extend(chunk)
        result = json.loads(reply)
        identity = result["rgb_stream"]
        if any(identity.get(key) != value for key, value in header.items()):
            raise RuntimeError("green detector returned a different frame identity")
        green = result["green"]
        pixel = result["pixel_measurement"]
        center = pixel["center"]
        observed = pixel["valid"] and pixel["new_measurement"] and center["valid"]
        predicted = green["valid"] and green["predicted"]
        return {"state": green["state"], "kind": "measured" if observed else "predicted" if predicted else "none",
                "center_px": ([center["x"], center["y"]] if observed else
                              [green["center_x"], green["center_y"]] if predicted else None),
                "bbox_px": ([green["bbox_x"], green["bbox_y"], green["bbox_w"], green["bbox_h"]]
                            if observed and green["bbox_w"] > 0 and green["bbox_h"] > 0 else None),
                "quality": pixel["quality"] if observed else None,
                "detector_processing_ms": identity["processing_ms"]}


def run_vision(config, out, binary, detector_config, *, mode, camera, replay, source_id, version):
    recorder = None
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    if replay is not None:
        source = open_replay(replay)
        if source.path == out or source.path in out.parents:
            raise ValueError("output must be outside the replay input")
    else:
        if mode == "record":
            recorder = RecordingWriter(out / "recording", config["record_max_bytes"])
        source = CameraSource(camera, recorder=recorder)
    runtime = RuntimeConfig(queue_capacity=config["queue_capacity"],
                            queue_policy="block" if replay or recorder else "latest",
                            duration_s=config["duration_s"], log_every=1 if recorder or replay else 30,
                            hash_frames=bool(replay))
    green_hash = hashlib.sha256(detector_config.read_bytes()).hexdigest()
    replay_manifest = replay / "manifest.json" if replay and replay.is_dir() else None
    manifest_hash = (hashlib.sha256(replay_manifest.read_bytes()).hexdigest()
                     if replay_manifest and replay_manifest.is_file() else None)
    # Keep publication faster than the monitor's three-second freshness gate.
    status_period_ns = int(min(config["status_interval_s"], 1.0) * 1e9)
    next_status_ns = 0
    pending_status = None
    host_epoch = Path("/proc/sys/kernel/random/boot_id").read_text().strip()

    def publish_status(status):
        temporary = out / ".vision.tmp"
        temporary.write_text(json.dumps(status, allow_nan=False))
        temporary.replace(out / "vision.json")

    try:
        with Detector(binary, detector_config, config["tracking_timeout_s"]) as detector:
            def process(frame, image, queue_summary):
                nonlocal next_status_ns, pending_status
                result = detector(frame, image)
                pending_status = {"last_received_ns": frame.host_received_monotonic_ns, "stream_epoch": frame.stream_id,
                          "sequence": frame.sequence, "source_sequence": frame.source_sequence,
                          "source_time": {"timestamp_ns": frame.timestamp_ns,
                                          "clock_domain": frame.clock_domain,
                                          "clock_epoch": ("recording:" + manifest_hash if manifest_hash else host_epoch),
                                          "semantic": frame.timestamp_semantic},
                          "host_clock_epoch": host_epoch,
                          "processing_completed_monotonic_ns": time.monotonic_ns(),
                          "original_received_ns": frame.original_received_monotonic_ns,
                          "source_id": source_id, "calibration_id": None, "detector_pid": detector.process.pid,
                          "width": int(image.shape[1]), "height": int(image.shape[0]), "result": result,
                          "camera_reported": getattr(source, "reported", None),
                          "camera_stats": getattr(source, "stats", None), "queue": queue_summary()}
                now_ns = time.monotonic_ns()
                if now_ns >= next_status_ns:
                    publish_status(pending_status)
                    pending_status = None
                    next_status_ns = now_ns + status_period_ns
                return result

            summary = run_pipeline(source, out, ProcessingConfig(max_frames=config["max_frames"]), runtime,
                                   metadata={"mode": mode, "camera_requested": asdict(camera) if camera else None,
                                             "source_id": source_id, "calibration_id": None, "detector_pid": detector.process.pid,
                                             "build": version, "green_config_sha256": green_hash,
                                             "replay_input": str(replay) if replay else None,
                                             "replay_manifest_sha256": manifest_hash},
                                   frame_processor=process, stop_requested=lambda: stopped, borrow_input=True)
            if pending_status is not None:
                publish_status(pending_status)
        if recorder:
            recorder.finish(complete=not stopped, reason=summary["stop_reason"])
            summary["recording"] = recorder.stats
            (out / "summary.json").write_text(json.dumps(summary, allow_nan=False) + "\n")
    except BaseException as error:
        if recorder:
            recorder.finish(complete=False, reason=str(error))
        raise
