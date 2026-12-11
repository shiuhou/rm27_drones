"""Deterministic position mission steps. Coordinates are metres in local NED."""
from dataclasses import dataclass
from typing import Optional
import math

ROUTES = {
    "hover": ("HOLD_HOME", "LAND"),
    "forward": ("HOLD_HOME", "MOVE_OUT", "HOLD_REMOTE", "LAND"),
    "roundtrip": ("HOLD_HOME", "MOVE_OUT", "HOLD_REMOTE", "MOVE_HOME", "HOLD_RETURN", "LAND"),
    "green_standoff": ("HOLD_HOME", "ACQUIRE", "MOVE_OUT", "HOLD_REMOTE", "MOVE_HOME", "HOLD_RETURN", "LAND"),
}
RECIPES = tuple(ROUTES)


@dataclass(frozen=True)
class Observation:
    target_id: str
    captured_s: float
    bearing_rad: float
    frame: str = "local_ned"

    def __post_init__(self):
        if not math.isfinite(self.captured_s) or not math.isfinite(self.bearing_rad):
            raise ValueError("observation timestamp and bearing must be finite")


@dataclass(frozen=True)
class Decision:
    phase: str
    goal: tuple
    reason: str
    land: bool = False
    success: bool = False


def recipe_name(config):
    """Old deployed profiles omit recipe; resolve once without a second executor."""
    return config.get("recipe", "forward" if config.get("forward_distance_m", 0) else "hover")


def validate(config):
    recipe = recipe_name(config)
    if recipe not in RECIPES:
        raise ValueError("unknown recipe")
    keys = ["target_height_m", "hover_s", "mission_timeout_s"]
    if recipe != "hover":
        keys.append("forward_speed_m_s")
    if recipe in ("forward", "roundtrip"):
        keys.append("forward_distance_m")
    for key in keys:
        value = config[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key} must be positive and finite")
    if recipe == "green_standoff":
        target = config["target"]
        for key in ("position_ned_m", "front_normal_ned"):
            if len(target[key]) != 3 or not all(math.isfinite(v) for v in target[key]):
                raise ValueError(f"invalid {key}")
        normal = target["front_normal_ned"]
        if abs(math.hypot(*normal[:2]) - 1) > 1e-6 or abs(normal[2]) > 1e-6:
            raise ValueError("target requires a horizontal unit normal")
        if not isinstance(target["id"], str) or not target["id"]:
            raise ValueError("target id required")
        if not math.isfinite(target["stand_off_m"]) or target["stand_off_m"] <= 0:
            raise ValueError("stand-off must be positive")


@dataclass
class Hold:
    """Continuous residence timer. Caller supplies arrival/health eligibility."""
    duration_s: float
    since: Optional[float] = None

    def update(self, now, eligible):
        if not eligible:
            self.since = None
        elif self.since is None:
            self.since = now
        return self.since is not None and now - self.since >= self.duration_s


@dataclass(frozen=True)
class MoveTo:
    """Bounded position-reference advance; no transport or control ownership."""
    speed_m_s: float

    def advance(self, goal, target, dt):
        distance = math.dist(goal, target)
        fraction = min(1.0, self.speed_m_s * dt / max(distance, 1e-12))
        return tuple(a + (b - a) * fraction for a, b in zip(goal, target))


class MissionSteps:
    """Position actions; runtime gates advance during ascent and owns transport."""
    def __init__(self, config, home, yaw, now, reset_counter=0):
        validate(config)
        self.cfg = config
        self.recipe = recipe_name(config)
        self.hold = Hold(config["hover_s"])
        self.move = MoveTo(config.get("forward_speed_m_s", 0.0))
        self.home = tuple(home)
        self.yaw = yaw
        self.goal = (home[0], home[1], home[2] - config["target_height_m"])
        self.origin = self.goal
        self.phase = "HOLD_HOME"
        self.started = now
        self.entered = self.last_time = now
        self.lost_since = None
        self.failure = self.terminal = None
        self.reset_counter = reset_counter
        distance = config.get("forward_distance_m", 0.0)
        self.destination = (home[0] + distance * math.cos(yaw),
                            home[1] + distance * math.sin(yaw), self.goal[2])

    def change(self, phase, now):
        self.phase, self.entered = phase, now
        self.hold.since = None

    def next_step(self, now):
        sequence = ROUTES[self.recipe]
        self.change(sequence[sequence.index(self.phase) + 1], now)

    def finish(self, reason, success=False):
        self.terminal = Decision(self.phase, self.goal, reason, True, success)
        return self.terminal

    def step(self, now, pos, *, valid=True, visual=None, reset_counter=0, advance=True):
        if self.terminal is not None:
            return self.terminal
        if not math.isfinite(now) or now < self.last_time:
            raise ValueError("nonmonotonic time")
        dt = min(.1, now - self.last_time)
        self.last_time = now
        if not valid or reset_counter != self.reset_counter:
            return self.finish("position unavailable or frame reset")
        if len(pos) != 3 or not all(math.isfinite(v) for v in pos):
            return self.finish("invalid position")
        if now - self.started >= self.cfg["mission_timeout_s"]:
            return self.finish("mission timeout")
        if not advance:
            self.hold.since = None
            return Decision(self.phase, self.goal, "waiting for flight state")
        recipe = self.recipe
        seen = False
        if recipe == "green_standoff" and visual is not None:
            target = self.cfg["target"]
            expected = math.atan2(target["position_ned_m"][1] - pos[1],
                                  target["position_ned_m"][0] - pos[0])
            error = math.atan2(math.sin(visual.bearing_rad - expected),
                               math.cos(visual.bearing_rad - expected))
            seen = (visual.target_id == target["id"] and visual.frame == "local_ned"
                    and 0 <= now - visual.captured_s <= .3
                    and abs(error) <= math.radians(10))
        if self.phase in ("ACQUIRE", "MOVE_OUT", "HOLD_REMOTE") and recipe == "green_standoff":
            if not seen:
                self.hold.since = None
                if self.lost_since is None:
                    self.lost_since = now
                timeout = 10 if self.phase == "ACQUIRE" else 3
                if now - self.lost_since < timeout:
                    return Decision(self.phase, self.goal, "waiting for mapped target")
                self.failure = "visual target unavailable; returned home"
                self.change("MOVE_HOME", now)
            else:
                self.lost_since = None
                if self.phase == "ACQUIRE":
                    target = self.cfg["target"]
                    self.destination = tuple(target["position_ned_m"][i] +
                                             target["front_normal_ned"][i] * target["stand_off_m"]
                                             for i in range(2)) + (self.origin[2],)
                    self.next_step(now)
        if self.phase in ("MOVE_OUT", "MOVE_HOME"):
            target = self.destination if self.phase == "MOVE_OUT" else self.origin
            self.goal = self.move.advance(self.goal, target, dt)
            if math.dist(self.goal, target) < 1e-6 and math.dist(pos[:2], target[:2]) <= .15 and abs(pos[2]-target[2]) <= .15:
                self.next_step(now)
                self.hold.update(now, True)
        elif self.phase.startswith("HOLD"):
            arrived = math.dist(pos[:2], self.goal[:2]) <= .15 and abs(pos[2]-self.goal[2]) <= .15
            if recipe == "hover":
                arrived = abs(pos[2] - self.goal[2]) <= .15
            if self.hold.update(now, arrived):
                self.next_step(now)
        if self.phase == "LAND":
            return self.finish(self.failure or "step complete", success=self.failure is None)
        return Decision(self.phase, self.goal, "tracking")
