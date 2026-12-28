"""Longer optical baseline with contiguous inputs. Interval averages, for diagnostics only."""
from collections import deque
from dataclasses import dataclass

import numpy as np

from .downward_flow import DownwardFlow, Flow, check_rotation


@dataclass(frozen=True)
class WindowResult:
    start_ns: int | None
    end_ns: int
    flow: Flow


class FlowWindow:
    """Use five 40 Hz observations. Keep the same correspondence and scatter tests.

    A missing exposure or abrupt range change breaks the window. This measures
    an interval, never an instantaneous endpoint speed or a second VIO state.
    """

    def __init__(self, camera, epoch):
        self.camera, self.epoch = camera, epoch
        self.history = deque(maxlen=5)
        self.last_ns = None

    def observe(self, epoch, stamp_ns, gray, range_m, R_wd):
        if (type(stamp_ns) is not int or stamp_ns < 0 or epoch != self.epoch
                or self.last_ns is not None and stamp_ns <= self.last_ns):
            self.history.clear()
            raise ValueError("bad flow epoch or time")
        if self.last_ns is not None and stamp_ns-self.last_ns != 25_000_000:
            self.history.clear()
        self.last_ns = stamp_ns
        try:
            check_rotation(R_wd)
            if gray.dtype != np.uint8 or gray.shape != (self.camera.height, self.camera.width):
                raise ValueError("wrong image shape")
        except ValueError:
            self.history.clear()
            raise
        if not np.isfinite(range_m) or not .1 < range_m < 5 or R_wd[2, 2] > -.6:
            self.history.clear()
            return WindowResult(None, stamp_ns, Flow("range_or_tilt"))
        if np.std(gray) < 4:
            self.history.clear()
            return WindowResult(None, stamp_ns, Flow("texture"))
        if self.history:
            _, _, z, attitude = self.history[-1]
            if abs(z*attitude[2, 2]-range_m*R_wd[2, 2]) > .05:
                self.history.clear()
        self.history.append((stamp_ns, gray.copy(), range_m, R_wd.copy()))
        if len(self.history) < self.history.maxlen:
            return WindowResult(None, stamp_ns, Flow("warmup"))
        start = self.history[0][0]
        # Five checked exposures at 25 ms spacing span exactly 100 ms.
        tracker = DownwardFlow(self.camera, epoch, max_interval_ns=100_000_000)
        tracker.observe(epoch, *self.history[0])
        return WindowResult(start, stamp_ns, tracker.observe(epoch, *self.history[-1]))
