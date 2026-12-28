"""Route vocabulary in metres and seconds. Turn parameters are explicitly in degrees."""
from dataclasses import asdict, dataclass
import math


@dataclass(frozen=True)
class Takeoff:
    height: float

    def target(self, home):
        return (home[0], home[1], home[2] - self.height)

    @staticmethod
    def advance_z(z, ground_z, final_z, elapsed, dt, ground_flow):
        speed = min(.12, .08 * elapsed)
        if ground_flow:
            limit = max(.12, min(.20, .12 + .8 * (.20 - (ground_z - z))))
            speed = min(limit, .20 * elapsed)
        step = speed * dt
        return z + max(-step, min(step, final_z - z))

    @staticmethod
    def feedforward(z, final_z, elapsed):
        return min(.60, .20 + .40 * elapsed, 2.0 * max(0.0, z - final_z))

    @classmethod
    def velocity(cls, z, final_z, elapsed, dt, previous, recovering, limited, altitude_changed):
        """Return climb feedforward and whether the recovery slew is still active."""
        if altitude_changed:
            return max(0., previous - .4 * dt), False
        climb = cls.feedforward(z, final_z, elapsed)
        if limited:
            return min(climb, previous), True
        limit = previous + .4 * dt
        return (limit, True) if recovering and climb > limit else (climb, False)


@dataclass(frozen=True)
class Hold:
    seconds: float


@dataclass(frozen=True)
class MoveForward:
    distance: float
    speed: float

    def target(self, start, yaw):
        return MoveRelative(self.distance, 0, self.speed).target(start, yaw)


@dataclass(frozen=True)
class MoveRelative:
    """Body forward/right displacement at the previous commanded heading."""
    forward: float
    right: float
    speed: float

    def target(self, start, yaw):
        c, s = math.cos(yaw), math.sin(yaw)
        return (start[0] + self.forward * c - self.right * s,
                start[1] + self.forward * s + self.right * c, start[2])


@dataclass(frozen=True)
class MoveTo:
    """North and east relative to home, independent of heading."""
    north: float
    east: float
    speed: float


@dataclass(frozen=True)
class ChangeAltitude:
    height: float
    speed: float


@dataclass(frozen=True)
class RotateYaw:
    degrees: float
    rate_deg_s: float


@dataclass(frozen=True)
class WaitUntil:
    """Require a new observation of target_id after entering this step."""
    target_id: str
    timeout_s: float


@dataclass(frozen=True)
class ReturnHome:
    speed: float


@dataclass(frozen=True)
class Land:
    """Request landing. The transport must still confirm landing and disarm."""


_KINDS = {"takeoff": Takeoff, "hold": Hold, "forward": MoveForward,
          "move_relative": MoveRelative, "move_to": MoveTo, "change_altitude": ChangeAltitude,
          "rotate_yaw": RotateYaw, "wait_until": WaitUntil,
          "return_home": ReturnHome, "land": Land}


def waypoints(points, speed):
    """Expand a polyline into ordinary steps with independently logged arrivals."""
    return tuple(MoveTo(north, east, speed) for north, east in points)


def _check(key, value):
    if key == "target_id":
        return isinstance(value, str) and bool(value.strip())
    if type(value) not in (int, float) or not math.isfinite(value):
        return False
    if key == "degrees":
        return 0 < abs(value) <= 180
    return key in ("forward", "right", "north", "east") or value > 0


def parse(rows):
    """Decode a single sortie, rejecting unknown fields and ambiguous endpoints."""
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError("actions must be a list from takeoff to land")
    result = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"actions[{index}] must be an object")
        try:
            fields = row.copy()
            action = _KINDS[fields.pop("action")](**fields)
            if not all(_check(k, v) for k, v in vars(action).items()):
                raise ValueError(f"invalid actions[{index}] parameter")
            if isinstance(action, MoveRelative) and not (action.forward or action.right):
                raise ValueError(f"zero displacement in actions[{index}]")
        except (KeyError, TypeError, OverflowError) as exc:
            raise ValueError(f"invalid actions[{index}] or unexpected fields") from exc
        if (isinstance(action, Takeoff) != (index == 0)
                or isinstance(action, Land) != (index == len(rows) - 1)):
            raise ValueError("takeoff must be first and land last, exactly once")
        result.append(action)
    return tuple(result)


def sequence(*actions):
    """Convert a Python sequence into the same validated JSON list used by the CLI."""
    names = {cls: name for name, cls in _KINDS.items()}
    if any(type(a) not in names for a in actions):
        raise ValueError("unknown action")
    rows = [dict(action=names[type(a)], **asdict(a)) for a in actions]
    parse(rows)
    return rows
