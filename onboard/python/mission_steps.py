"""Deterministic position mission steps. Coordinates are metres in local NED."""
from dataclasses import asdict, dataclass
from typing import Optional
import math
import sys

if __package__:
    from . import actions
else:
    import actions

ROUTES = {
    "hover": ("HOLD_HOME", "LAND"),
    "forward": ("HOLD_HOME", "MOVE_OUT", "HOLD_REMOTE", "LAND"),
    "roundtrip": ("HOLD_HOME", "MOVE_OUT", "HOLD_REMOTE", "MOVE_HOME", "HOLD_RETURN", "LAND"),
    "green_standoff": ("HOLD_HOME", "ACQUIRE", "MOVE_OUT", "HOLD_REMOTE", "MOVE_HOME", "HOLD_RETURN", "LAND"),
}
RECIPES = (*ROUTES, "custom")
MAX_STEP_S = .100


def _angle(radians):
    return math.atan2(math.sin(radians), math.cos(radians))


def _number(value):
    return type(value) in (int, float) and abs(value) <= sys.float_info.max


@dataclass
class PositionStream:
    """Monotonic NED samples within one PX4 boot epoch. Polls do not refresh a sample."""
    stamp_ms: Optional[int] = None
    position: Optional[tuple] = None
    error: Optional[str] = None

    def accept(self, stamp, position):
        if self.error:
            return False
        if (type(stamp) is not int or stamp < 0 or not isinstance(position, (tuple, list))
                or len(position) != 3 or not all(map(_number, position))):
            self.error = "invalid position or source time"
            return False
        position = tuple(position)
        if self.stamp_ms is not None and stamp <= self.stamp_ms:
            if stamp < self.stamp_ms or position != self.position:
                self.error = "position clock reversed or conflicting sample"
            return False
        self.stamp_ms, self.position = stamp, position
        return True


@dataclass(frozen=True)
class Observation:
    target_id: str
    captured_s: float
    bearing_rad: float
    frame: str = "local_ned"

    def __post_init__(self):
        if not _number(self.captured_s) or not _number(self.bearing_rad):
            raise ValueError("observation timestamp and bearing must be finite")

    def matches(self, target_id, now):
        return (self.frame == "local_ned" and self.target_id == target_id
                and 0 <= now - self.captured_s <= .3)

    @classmethod
    def from_record(cls, fields):
        if (not isinstance(fields, dict) or set(fields) != {"target_id", "captured_s", "bearing_rad", "frame"}
                or not all(isinstance(fields[k], str) and fields[k].strip() for k in ("target_id", "frame"))):
            raise ValueError("invalid visual observation or missing frame")
        return cls(**fields)


@dataclass(frozen=True)
class RecipeInput:
    """One host's observation at a decision boundary. No transport or clock access."""
    t: float
    pos_ned: Optional[tuple]
    mode: str
    armed: bool
    position_valid: bool
    reset_counter: Optional[int]
    advance: bool
    visual: Optional[Observation] = None
    position_source_ms: Optional[int] = None
    measured_yaw: Optional[float] = None

    def __post_init__(self):
        if not _number(self.t):
            raise ValueError("invalid t")
        if self.measured_yaw is not None and not _number(self.measured_yaw):
            raise ValueError("invalid measured yaw")
        if not isinstance(self.mode, str) or not self.mode.strip():
            raise ValueError("invalid mode")
        if any(type(v) is not bool for v in (self.armed, self.position_valid, self.advance)):
            raise ValueError("invalid armed, position_valid or advance")
        if self.reset_counter is not None and (type(self.reset_counter) is not int or self.reset_counter < 0):
            raise ValueError("invalid reset_counter")
        if self.position_source_ms is not None and (type(self.position_source_ms) is not int or self.position_source_ms < 0):
            raise ValueError("invalid position source time")
        if self.pos_ned is not None:
            object.__setattr__(self, "pos_ned", tuple(self.pos_ned))

    @classmethod
    def from_record(cls, row):
        """Rebuild only explicitly recorded inputs. A missing reset counter is unknown."""
        if not isinstance(row, dict):
            raise ValueError("expected object")
        required = {"t", "pos_ned", "home_ned", "yaw", "position_valid", "reset_counter", "mode", "armed", "advance"}
        if missing := required - row.keys():
            raise ValueError(f"missing {sorted(missing)}")
        for key in ("pos_ned", "home_ned"):
            v = row[key]
            if not isinstance(v, (tuple, list)) or len(v) != 3 or not all(map(_number, v)):
                raise ValueError(f"invalid {key}")
        if not _number(row["yaw"]) or (row["reset_counter"] is None and row["position_valid"] is not False):
            raise ValueError("invalid yaw or reset_counter")
        visual = Observation.from_record(row["visual"]) if row.get("visual") is not None else None
        return cls(row["t"], row["pos_ned"], row["mode"], row["armed"], row["position_valid"],
                   row["reset_counter"], row["advance"], visual, row.get("position_source_ms"),
                   row.get("measured_yaw"))


@dataclass(frozen=True)
class Decision:
    phase: str
    goal: Optional[tuple]
    reason: str
    land: bool = False
    success: bool = False


def recipe_name(config):
    """Old deployed profiles omit recipe; resolve once without a second executor."""
    return config.get("recipe", "forward" if config.get("forward_distance_m", 0) else "hover")


def _validate_named(config, recipe):
    if "actions" in config:
        raise ValueError("actions require recipe=custom")
    keys = ["target_height_m", "hover_s"]
    if recipe != "hover":
        keys.append("forward_speed_m_s")
    if recipe in ("forward", "roundtrip"):
        keys.append("forward_distance_m")
    for key in keys:
        value = config[key]
        if not _number(value) or value <= 0:
            raise ValueError(f"{key} must be positive and finite")
    if recipe == "green_standoff":
        target = config["target"]
        for key in ("position_ned_m", "front_normal_ned"):
            if not isinstance(target[key], (list, tuple)) or len(target[key]) != 3 or not all(map(_number, target[key])):
                raise ValueError(f"invalid {key}")
        normal = target["front_normal_ned"]
        if abs(math.hypot(*normal[:2]) - 1) > 1e-6 or abs(normal[2]) > 1e-6:
            raise ValueError("target requires a horizontal unit normal")
        if not isinstance(target["id"], str) or not target["id"].strip():
            raise ValueError("target id required")
        if not _number(target["stand_off_m"]) or target["stand_off_m"] <= 0:
            raise ValueError("stand-off must be positive")


@dataclass
class Hold:
    """Require continuous residence on both the decision and position clocks when supplied."""
    duration_s: float
    since: Optional[float] = None
    source_since_ms: Optional[int] = None
    last_source_ms: Optional[int] = None

    def reset(self):
        self.since = self.source_since_ms = self.last_source_ms = None

    def _continuous(self, source_ms):
        if self.last_source_ms is None or source_ms is None:
            return source_ms is self.last_source_ms
        return 0 <= source_ms - self.last_source_ms <= MAX_STEP_S * 1000

    def update(self, now, eligible, source_ms=None):
        if not eligible:
            self.reset()
            return False
        if self.since is None or not self._continuous(source_ms):
            self.since, self.source_since_ms = now, source_ms
        self.last_source_ms = source_ms
        return (now - self.since >= self.duration_s and
                (source_ms is None or source_ms - self.source_since_ms >= self.duration_s * 1000))


@dataclass(frozen=True)
class MoveTo:
    """Bounded position-reference advance; no transport or control ownership."""
    speed_m_s: float

    def advance(self, goal, target, dt):
        distance = math.dist(goal, target)
        fraction = min(1.0, self.speed_m_s * dt / max(distance, 1e-12))
        return tuple(a + (b - a) * fraction for a, b in zip(goal, target))


@dataclass(frozen=True)
class Plan:
    launch: actions.Takeoff
    steps: tuple

    @property
    def needs_observation(self):
        return any(name == "ACQUIRE" or isinstance(a, actions.WaitUntil) for name, a in self.steps)

    @property
    def turns(self):
        return any(isinstance(a, actions.RotateYaw) for _, a in self.steps)


def validate(config):
    """Compile one validated plan for onboard, SIH or replay, preserving old phase names."""
    recipe = recipe_name(config)
    if recipe not in RECIPES:
        raise ValueError("unknown recipe")
    if not _number(config.get("mission_timeout_s")) or config["mission_timeout_s"] <= 0:
        raise ValueError("mission_timeout_s must be positive and finite")
    margin = config.get("hold_confirm_s", 0.)
    if not _number(margin) or margin < 0 or margin >= config["mission_timeout_s"]:
        raise ValueError("invalid hold_confirm_s")
    if recipe == "custom":
        if {"target_height_m", "hover_s", "forward_speed_m_s", "forward_distance_m", "target"} & config.keys():
            raise ValueError("custom actions replace legacy route parameters")
        items = actions.parse(config.get("actions"))
        steps = []
        for i, action in enumerate(items):
            name = config["actions"][i]["action"].upper()
            steps.append((name if i in (0, len(items)-1) else f"{name}_{i}", action))
        return Plan(items[0], tuple(steps))

    _validate_named(config, recipe)
    speed = config.get("forward_speed_m_s", 0.)
    hold = actions.Hold(config["hover_s"])
    by_phase = {
        "HOLD_HOME": hold, "HOLD_REMOTE": hold, "HOLD_RETURN": hold,
        "ACQUIRE": None,  # green_standoff supplies a mapped destination on acquisition
        "MOVE_OUT": (MoveTo(speed) if recipe == "green_standoff" else
                     actions.MoveForward(config.get("forward_distance_m", 0.), speed)),
        "MOVE_HOME": actions.ReturnHome(speed), "LAND": actions.Land(),
    }
    steps = tuple((phase, by_phase[phase]) for phase in ROUTES[recipe])
    return Plan(actions.Takeoff(config["target_height_m"]), steps)


class MissionSteps:
    """One cursor per sortie. References are relative to the last goal, never measured drift."""
    def __init__(self, config, home, yaw, now, reset_counter=0):
        plan = validate(config)
        self.route = plan.steps
        self.cfg = config
        self.recipe = recipe_name(config)
        self.home, self.yaw = tuple(home), yaw
        self.heading, self.turns = yaw, plan.turns
        self.altitude_changed = False
        self.origin = self.goal = plan.launch.target(home)
        self.started = self.last_time = now
        self.lost_since = None
        self.failure = self.terminal = None
        self.reset_counter = reset_counter
        self.recorded_steps = 0
        self.hold = Hold(0.)
        self.destination = self.origin
        # Legacy callers inspect the first outbound waypoint during HOLD_HOME.
        if self.recipe in ("forward", "roundtrip"):
            outbound = dict(self.route)["MOVE_OUT"]
            self.destination = outbound.target(self.origin, yaw)
        self._enter(0, now)

    def _enter(self, index, now):
        self.index, self.entered = index, now
        self.phase, self.action = self.route[index]
        self.hold.reset()
        self.move = None
        if isinstance(self.action, actions.Hold):
            self.hold.duration_s = self.action.seconds + self.cfg.get("hold_confirm_s", 0.)
        elif isinstance(self.action, actions.RotateYaw):
            self.turn_start, self.turned = self.heading, 0.
        elif isinstance(self.action, (actions.MoveForward, actions.MoveRelative, actions.ReturnHome,
                                      actions.MoveTo, actions.ChangeAltitude)):
            if isinstance(self.action, actions.ReturnHome):
                self.destination = self.origin
            elif isinstance(self.action, actions.MoveTo):
                self.destination = (self.home[0] + self.action.north, self.home[1] + self.action.east, self.goal[2])
            elif isinstance(self.action, actions.ChangeAltitude):
                self.altitude_changed = True
                self.destination = (*self.goal[:2], self.home[2] - self.action.height)
            else:
                self.destination = self.action.target(self.goal, self.heading)
            self.move = MoveTo(self.action.speed)
        elif isinstance(self.action, MoveTo):
            self.move = self.action

    def change(self, phase, now):
        """Explicit jump for the mapped target fallback, never for regular sequencing."""
        self._enter(next(i for i, (name, _) in enumerate(self.route) if name == phase), now)

    def next_step(self, now):
        self._enter(self.index + 1, now)

    def finish(self, reason, success=False):
        self.terminal = Decision(self.phase, self.goal, reason, True, success)
        return self.terminal

    def within_hold(self, pos, target=None):
        target = self.goal if target is None else target
        return (abs(pos[2] - target[2]) <= .15
                and (self.recipe == "hover" or math.dist(pos[:2], target[:2]) <= .15))

    def decide(self, sample: RecipeInput):
        """Single decision and recording path for position recipes, including loss of ownership."""
        if self.terminal is None and (sample.mode != "OFFBOARD" or not sample.armed):
            self.terminal = Decision("TAKEOVER", None, "control authority ended")
        decision = self.terminal or self.step(
            sample.t, sample.pos_ned, valid=sample.position_valid, visual=sample.visual,
            reset_counter=sample.reset_counter, advance=sample.advance, source_ms=sample.position_source_ms,
            measured_yaw=sample.measured_yaw)
        inputs = dict(asdict(sample), home_ned=self.home, yaw=self.yaw, home_reset_counter=self.reset_counter)
        self.recorded_steps += 1
        record = dict(step=self.recorded_steps, t=sample.t, input=inputs, **asdict(decision))
        if self.turns:
            record["target_yaw"] = self.heading
        else:
            inputs.pop("measured_yaw")
        return decision, record

    def step(self, now, pos, *, valid=True, visual=None, reset_counter=0, advance=True, source_ms=None,
             measured_yaw=None):
        if self.terminal is not None:
            return self.terminal
        if not math.isfinite(now) or now < self.last_time:
            raise ValueError("nonmonotonic time")
        if source_ms is not None and now - self.last_time > MAX_STEP_S + 1e-9:
            self.hold.reset()
        dt = min(MAX_STEP_S, now - self.last_time)
        self.last_time = now
        if not valid or reset_counter != self.reset_counter:
            return self.finish("position unavailable or frame reset")
        if pos is None or len(pos) != 3 or not all(map(_number, pos)):
            return self.finish("invalid position")
        if now - self.started >= self.cfg["mission_timeout_s"]:
            return self.finish("mission timeout")
        if isinstance(self.action, actions.WaitUntil) and now - self.entered >= self.action.timeout_s:
            return self.finish("observation timeout")
        if not advance:
            self.hold.reset()
            return Decision(self.phase, self.goal, "waiting for flight state")
        recipe = self.recipe
        seen = False
        if recipe == "green_standoff" and visual is not None:
            target = self.cfg["target"]
            expected = math.atan2(target["position_ned_m"][1] - pos[1],
                                  target["position_ned_m"][0] - pos[0])
            error = _angle(visual.bearing_rad - expected)
            seen = visual.matches(target["id"], now) and abs(error) <= math.radians(10)
        if self.phase in ("ACQUIRE", "MOVE_OUT", "HOLD_REMOTE") and recipe == "green_standoff":
            if not seen:
                self.hold.reset()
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
        if self.move is not None:
            self.goal = self.move.advance(self.goal, self.destination, dt)
            done = math.dist(self.goal, self.destination) < 1e-6 and self.within_hold(pos, self.destination)
        elif isinstance(self.action, actions.Hold):
            done = self.hold.update(now, self.within_hold(pos), source_ms)
        elif isinstance(self.action, actions.RotateYaw):
            if not _number(measured_yaw):
                return self.finish("heading unavailable")
            arc = self.action.degrees
            # Integrate only admitted ticks, including across the +/-pi boundary.
            amount = min(abs(arc), self.turned + self.action.rate_deg_s * dt)
            self.turned = amount
            self.heading = _angle(self.turn_start + math.radians(math.copysign(amount, arc)))
            done = (amount == abs(arc) and abs(_angle(measured_yaw - self.heading)) <= math.radians(5)
                    and self.within_hold(pos))
        elif isinstance(self.action, actions.WaitUntil):
            # A frame that completed the previous step predates this wait.
            done = (visual is not None and visual.matches(self.action.target_id, now)
                    and visual.captured_s > self.entered and self.within_hold(pos))
        else:
            done = isinstance(self.action, actions.Takeoff) and self.within_hold(pos)
        if done:
            self.next_step(now)
            if isinstance(self.action, actions.Hold):
                self.hold.update(now, True, source_ms)
        if isinstance(self.action, actions.Land):
            return self.finish(self.failure or "step complete", success=self.failure is None)
        return Decision(self.phase, self.goal, "tracking")
