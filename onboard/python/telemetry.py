"""Receive-only by default, single peer, UDP MAVLink monitor."""
import ipaddress
import math
import socket
import time

try:
    import rm27_mavlink as mav
except ModuleNotFoundError:
    from pymavlink.dialects.v20 import common as mav


mav.MAVLINK_IGNORE_CRC = False


class Telemetry:
    observations = {
        "ATTITUDE": ("roll", "pitch", "yaw", "rollspeed", "pitchspeed", "yawspeed"),
        "ATTITUDE_QUATERNION": ("q1", "q2", "q3", "q4", "rollspeed", "pitchspeed", "yawspeed"),
        "LOCAL_POSITION_NED": ("x", "y", "z", "vx", "vy", "vz"),
        "ODOMETRY": ("x", "y", "z", "vx", "vy", "vz", "rollspeed", "pitchspeed", "yawspeed"),
        "ESTIMATOR_STATUS": ("flags",),
    }
    allowed = {"HEARTBEAT": mav.MAVLink_heartbeat_message, "TIMESYNC": mav.MAVLink_timesync_message}

    def __init__(self, *, bind, peer, system, component=1, ttl_s=3, allow_tx=(), timesync=None):
        self.bind = self.endpoint(bind)
        self.peer = self.endpoint(peer)
        if ipaddress.IPv4Address(self.peer[0]).is_unspecified or ipaddress.IPv4Address(self.peer[0]).is_multicast:
            raise ValueError("MAVLink requires an explicit unicast peer")
        if any(type(value) is not int or not 1 <= value <= 255 for value in (system, component)):
            raise ValueError("system/component must be in [1,255]")
        if type(ttl_s) not in (float, int) or not math.isfinite(ttl_s) or not 0 < ttl_s <= 30:
            raise ValueError("telemetry ttl_s must be in (0,30]")
        if not isinstance(allow_tx, (tuple, list)) or any(key not in self.allowed for key in allow_tx):
            raise ValueError("only HEARTBEAT and TIMESYNC can be enabled")
        self.system, self.component = system, component
        self.ttl = int(ttl_s * 1e9)
        self.allow_tx = frozenset(allow_tx)
        if timesync is not None and "TIMESYNC" not in self.allow_tx:
            raise ValueError("clock mapping requires explicit TIMESYNC transmit permission")
        self.clock_sync = None
        if timesync is not None:
            from timesync import ClockSync
            self.clock_sync = ClockSync(timesync)
        self.sock = None
        self.encoder = mav.MAVLink(None, srcSystem=255, srcComponent=191)
        self.epoch = 0
        self.heartbeat = None
        self.boot_ms = None
        self.fields = {}
        self.received = self.rejected = self.sent = self.blocked = 0
        self.last_heartbeat_sent = 0

    @staticmethod
    def endpoint(value):
        host, port = value
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("UDP port must be in [1,65535]")
        return str(ipaddress.IPv4Address(host)), port

    def __enter__(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
            sock.setblocking(False)
            sock.bind(self.bind)
        except BaseException:
            sock.close()
            raise
        self.sock = sock
        return self

    def __exit__(self, *_):
        self.sock.close()
        self.sock = None

    def send(self, message):
        """The only socket write. Reject arbitrary frames and subclasses before packing."""
        if type(message) not in {self.allowed[key] for key in self.allow_tx}:
            self.blocked += 1
            return False
        self.sock.sendto(message.pack(self.encoder), self.peer)
        self.encoder.seq = (self.encoder.seq + 1) & 255
        self.sent += 1
        return True

    def poll(self):
        for _ in range(32):
            try:
                data, address = self.sock.recvfrom(2049)
            except BlockingIOError:
                break
            if address != self.peer or len(data) > 2048:
                self.rejected += 1
                continue
            try:
                messages = mav.MAVLink(None).parse_buffer(data) or []
            except mav.MAVError:
                self.rejected += 1
                continue
            for message in messages:
                self.observe(message, time.monotonic_ns())
        now = time.monotonic_ns()
        if ("HEARTBEAT" in self.allow_tx and self.heartbeat is not None
                and now - self.heartbeat < self.ttl and now - self.last_heartbeat_sent >= 10**9):
            self.send(mav.MAVLink_heartbeat_message(
                mav.MAV_TYPE_ONBOARD_CONTROLLER, mav.MAV_AUTOPILOT_INVALID, 0, 0,
                mav.MAV_STATE_ACTIVE, 3))
            self.last_heartbeat_sent = now
        if self.clock_sync is not None:
            live = self.heartbeat is not None and 0 <= now - self.heartbeat < self.ttl
            self.clock_sync.poll(now, live, lambda stamp: self.send(mav.MAVLink_timesync_message(0, stamp)))

    def reset_epoch(self):
        self.epoch += 1
        self.fields.clear()
        self.boot_ms = None
        if self.clock_sync is not None:
            self.clock_sync.reset(self.epoch, "source_epoch_reset")

    def observe(self, message, now):
        if (message.get_srcSystem(), message.get_srcComponent()) != (self.system, self.component):
            self.rejected += 1
            return
        kind = message.get_type()
        if kind == "HEARTBEAT":
            if message.autopilot != mav.MAV_AUTOPILOT_PX4:
                self.rejected += 1
                return
            if self.heartbeat is not None and now - self.heartbeat >= self.ttl:
                self.reset_epoch()
            self.heartbeat = now
        elif self.heartbeat is None or now - self.heartbeat >= self.ttl:
            return
        self.received += 1
        if kind == "SYSTEM_TIME" and message.time_boot_ms > 0:
            if self.boot_ms is not None and message.time_boot_ms + 1000 < self.boot_ms:
                self.reset_epoch()
            self.boot_ms = message.time_boot_ms
        if kind in self.observations:
            microseconds = kind in ("ODOMETRY", "ESTIMATOR_STATUS")
            time_key = "fc_boot_us" if microseconds else "fc_boot_ms"
            timestamp = message.time_usec if microseconds else message.time_boot_ms
            previous = self.fields.get(kind)
            if (kind == "ODOMETRY" and previous and
                    (timestamp < previous[time_key] or message.reset_counter != previous["reset_counter"])):
                # Invalidate health and paired fields with the native estimator
                # reset. FlightLink already clears these before calling us.
                self.reset_epoch()
                previous = None
            if previous and (timestamp < previous[time_key] or
                             kind == "ODOMETRY" and timestamp == previous[time_key]):
                return
            values = {name: getattr(message, name) for name in self.observations[kind]}
            field = {"received_ns": now, time_key: timestamp, "epoch": self.epoch}
            if kind == "ODOMETRY":
                field["epoch_start_us"] = previous["epoch_start_us"] if previous else timestamp
                values["q"] = tuple(message.q)
                core = [values[name] for name in ("x", "y", "z", "vx", "vy", "vz")] + list(message.q)
                for name in ("rollspeed", "pitchspeed", "yawspeed"):
                    if not math.isfinite(values[name]):
                        values[name] = None
                field.update({name: getattr(message, name) for name in
                              ("frame_id", "child_frame_id", "estimator_type", "reset_counter", "quality")})
                # PX4 publishes only covariance diagonals; preserve unknown
                # entries as null instead of fabricating zero cross terms.
                for name in ("pose_covariance", "velocity_covariance"):
                    field[name] = [value if math.isfinite(value) else None for value in getattr(message, name)]
                valid_values = all(map(math.isfinite, core))
            else:
                valid_values = all(map(math.isfinite, values.values()))
            field["values"] = values if valid_values else None
            self.fields[kind] = field
        if kind == "TIMESYNC" and message.tc1 == 0 and "TIMESYNC" in self.allow_tx:
            self.send(mav.MAVLink_timesync_message(now, message.ts1))
        elif kind == "TIMESYNC" and self.clock_sync is not None:
            accepted = self.clock_sync.observe(message.tc1, message.ts1, now)
            if not accepted and self.clock_sync.reason in ("source_clock_reversed", "offset_interval_inconsistent"):
                # The discontinuity also invalidates native samples. Otherwise
                # a new proof could re-date old odometry from the prior segment.
                self.reset_epoch()

    def status(self):
        now = time.monotonic_ns()
        age = None if self.heartbeat is None else (now - self.heartbeat) / 1e9
        link = age is not None and 0 <= age < self.ttl / 1e9
        fields = {}
        for kind in self.observations:
            field = self.fields.get(kind)
            fresh = link and field is not None and 0 <= now - field["received_ns"] < self.ttl
            time_key = "fc_boot_us" if kind in ("ODOMETRY", "ESTIMATOR_STATUS") else "fc_boot_ms"
            metadata = {} if field is None else {key: value for key, value in field.items()
                                                 if key not in ("received_ns", "values")}
            fields[kind] = {**metadata, "valid": bool(fresh and field["values"] is not None),
                            "epoch": field["epoch"] if field is not None else None,
                            time_key: field[time_key] if field is not None else None,
                            "received_monotonic_ns": field["received_ns"] if field is not None else None,
                            "age_s": (now - field["received_ns"]) / 1e9 if field is not None else None,
                            "values": field["values"] if fresh else None}
        return {"link": "LIVE" if link else "STALE", "heartbeat_age_s": age,
                "heartbeat_received_monotonic_ns": self.heartbeat,
                "epoch": self.epoch, "system": self.system, "component": self.component, "ttl_s": self.ttl / 1e9,
                "peer": self.peer, "fields": fields, "received": self.received,
                "rejected": self.rejected, "sent": self.sent, "blocked": self.blocked,
                "clock_sync": None if self.clock_sync is None else self.clock_sync.status(now, link)}
