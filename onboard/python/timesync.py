"""Bounded MAVLink TIMESYNC exchanges; policy bounds are explicit assumptions.

PX4 replies with its HRT boot clock in nanosecond units. A matched exchange
bounds host-minus-PX4 offset by the request/receipt interval plus the declared
source quantum. Neither the midpoint nor protocol units establish accuracy.
The rate bound limits offset change per source-clock second; it is not fitted.
The quantum is an absolute error bound on each native clock reading; mapping
a separate native sample must also include that sample's quantization.
"""
import math


class ClockSync:
    def __init__(self, policy, source_epoch=0):
        required = {"request_interval_s", "max_rtt_s", "valid_for_s",
                    "source_quantum_ns", "max_rate_error_ppm"}
        if not isinstance(policy, dict) or set(policy) != required:
            raise ValueError("TIMESYNC requires all five explicit clock policy fields")
        for key in required - {"source_quantum_ns"}:
            if type(policy[key]) not in (float, int) or not math.isfinite(policy[key]):
                raise ValueError(f"TIMESYNC {key} must be finite")
        if not 0 < policy["max_rtt_s"] <= policy["request_interval_s"] <= policy["valid_for_s"] <= 30:
            raise ValueError("TIMESYNC requires 0 < max RTT <= request interval <= validity <= 30 s")
        if (type(policy["source_quantum_ns"]) is not int or
                not 0 <= policy["source_quantum_ns"] <= 30_000_000_000 or
                not 0 <= policy["max_rate_error_ppm"] < 1_000_000):
            raise ValueError("TIMESYNC requires a bounded source quantum and rate-error assumption")
        self.policy = dict(policy)
        self.interval_ns = int(policy["request_interval_s"] * 1e9)
        self.max_rtt_ns = int(policy["max_rtt_s"] * 1e9)
        self.valid_for_ns = int(policy["valid_for_s"] * 1e9)
        if self.max_rtt_ns < 1:
            raise ValueError("TIMESYNC max RTT must be at least one nanosecond")
        self.revision = self.request_count = self.rejected_samples = 0
        self.last_request_ns = None
        self.reset(source_epoch)

    def reset(self, source_epoch, reason="waiting_for_timesync"):
        self.source_epoch = source_epoch
        self.pending = self.proof = self.feasible_interval = None
        self.accepted_samples = 0
        self.reason = reason
        self.state = "NOT_INITIALIZED"

    def _invalidate(self, reason):
        self.pending = self.proof = self.feasible_interval = None
        self.accepted_samples = 0
        self.state, self.reason = "INVALID", reason

    def _expire(self, now):
        if self.proof is not None and now >= self.proof["expires_host_ns"]:
            # An expired mapping cannot admit data. Keep the last exchange
            # solely to detect discontinuities when replies resume.
            self.accepted_samples = 0
            self.state, self.reason = "STALE", "timesync_mapping_expired"

    def poll(self, now, live, send_request):
        """Keep at most one request; the caller owns the allowlisted socket write."""
        if not live:
            if self.proof is not None or self.pending is not None:
                self._invalidate("heartbeat_not_live")
            return
        if self.last_request_ns is not None and now < self.last_request_ns:
            self._invalidate("host_clock_reversed")
            return
        self._expire(now)
        if self.pending is not None and now - self.pending[0] > self.max_rtt_ns:
            self.pending = None
            self.rejected_samples += 1
        if self.pending is None and (self.last_request_ns is None or now - self.last_request_ns >= self.interval_ns):
            if send_request(now):
                self.pending = (now, self.source_epoch)
                self.last_request_ns = now
                self.request_count += 1

    def observe(self, fc_ns, echoed_h0_ns, now):
        """Accept a single correlated reply after the transport validates its peer."""
        if self.pending is None or self.pending != (echoed_h0_ns, self.source_epoch):
            self.rejected_samples += 1
            return False
        h0, _ = self.pending
        self.pending = None
        if type(fc_ns) is not int or fc_ns <= 0 or not 0 <= now - h0 <= self.max_rtt_ns:
            self.rejected_samples += 1
            if now < h0:
                self._invalidate("host_clock_reversed")
            return False
        self._expire(now)
        previous = self.proof
        quantum = self.policy["source_quantum_ns"]
        lower, upper = h0 - fc_ns - quantum, now - fc_ns + quantum
        feasible_lower, feasible_upper = lower, upper
        if previous is not None:
            elapsed = fc_ns - previous["fc_ns"]
            if elapsed < 0:
                self.rejected_samples += 1
                self._invalidate("source_clock_reversed")
                return False
            growth = math.ceil((elapsed + 2 * quantum) * self.policy["max_rate_error_ppm"] / 1_000_000)
            feasible_lower = max(lower, self.feasible_interval[0] - growth)
            feasible_upper = min(upper, self.feasible_interval[1] + growth)
            if feasible_lower > feasible_upper:
                self.rejected_samples += 1
                self._invalidate("offset_interval_inconsistent")
                return False
        self.accepted_samples = min(3, self.accepted_samples + 1)
        self.revision += 1
        # Retain a joint feasibility check, but publish the full latest raw
        # exchange bound. Qualification does not promise a narrower error.
        self.feasible_interval = (feasible_lower, feasible_upper)
        self.proof = dict(h0_ns=h0, fc_ns=fc_ns, h2_ns=now,
                          offset_lower_ns=lower, offset_upper_ns=upper,
                          source_quantum_ns=quantum,
                          max_rate_error_ppm=self.policy["max_rate_error_ppm"],
                          expires_host_ns=now + self.valid_for_ns)
        self.state = "VALID" if self.accepted_samples == 3 else "NOT_INITIALIZED"
        self.reason = None if self.state == "VALID" else "insufficient_consistent_timesync_samples"
        return True

    def status(self, now, live):
        state, reason = self.state, self.reason
        if not live:
            state, reason = "STALE", "heartbeat_not_live"
        elif self.proof is not None:
            if now < self.proof["h2_ns"]:
                state, reason = "INVALID", "host_clock_reversed"
            elif now >= self.proof["expires_host_ns"]:
                state, reason = "STALE", "timesync_mapping_expired"
        return dict(state=state, reason=reason, source_epoch=self.source_epoch,
                    revision=self.revision, accepted_samples=self.accepted_samples,
                    pending_h0_ns=None if self.pending is None else self.pending[0],
                    request_count=self.request_count, rejected_samples=self.rejected_samples,
                    policy=dict(self.policy),
                    bound_semantic="configured assumptions, not measured clock accuracy",
                    **(self.proof or {}))
