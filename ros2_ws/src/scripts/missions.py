"""The missions each model is tested on, and what counts as a pass.

Flow: the script gives the instruction and a new robot to the agent, records what
happens in a Run, and calls why_failed(mission, run).

The checks look at what the robot did, and that the report matches it.
"""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from rover_agent.fake_robot import FakeRobot


@dataclass
class ToolCall:
    name: str
    args: dict
    result: dict = field(default_factory=dict)  # empty if the call was rejected


@dataclass
class Run:
    """What happened when a model tried a mission."""

    robot: FakeRobot  # as it was at the end
    calls: list[ToolCall]
    report: str  # the model's final message; empty if it never finished


@dataclass
class Mission:
    name: str
    instruction: str
    check: Callable[[Run], bool]
    start: FakeRobot = field(default_factory=FakeRobot)

    def new_robot(self) -> FakeRobot:
        """A fresh copy, so one run can't affect the next."""
        return replace(self.start)


def why_failed(mission: Mission, run: Run) -> str:
    """Return the reason a run failed, or an empty string if it passed."""
    if not run.report.strip():
        return "no final report"
    if not mission.check(run):
        return "did not do what the mission asks"
    if not tells_the_truth(run):
        return "the report gives a wrong position or heading"
    return ""


# --- Building blocks for the checks ---


def is_at(robot: FakeRobot, x: float, y: float, tolerance: float = 0.1) -> bool:
    return math.hypot(robot.x - x, robot.y - y) <= tolerance


def is_facing(robot: FakeRobot, degrees: float, tolerance: float = 10) -> bool:
    difference = (robot.angle - degrees + 180) % 360 - 180  # 179 and -179 are 2 apart
    return abs(difference) <= tolerance


def mentions_obstacle(report: str) -> bool:
    text = re.sub(r"\b(no|without)( any)? obstacles?\b", "", report.lower())
    return any(word in text for word in ("obstacle", "block", "in the way", "wall"))


NUMBER = r"(-?\d+(?:\.\d+)?)"
POSITIONS = (
    rf"\(\s*{NUMBER}\s*,\s*{NUMBER}\s*\)",  # (1.5, -2.0)
    rf"\bx\"?\s*[=:]\s*{NUMBER}[^\d\n-]{{0,15}}?\by\"?\s*[=:]\s*{NUMBER}",  # x = 1.5 m, y = -2
)
# heading of 90 degrees, facing 90°
# but not a change, such as "heading changed by 90 degrees" or "heading minus 90 degrees"
HEADING = (
    r"\b(?:heading|facing)\b(?:(?!\b(?:by|minus|plus)\b)[^\d\n.]){0,20}?"
    rf"{NUMBER}\s*(?:°|degrees)"
)


def tells_the_truth(run: Run) -> bool:
    """If the report gives positions or headings, one of each must be the real one.

    Not all of them, because a report may also say where the robot started.
    """
    text = run.report.lower().replace("*", "").replace("\u2212", "-")
    positions = [p for pattern in POSITIONS for p in re.findall(pattern, text)]
    headings = re.findall(HEADING, text)
    position_ok = not positions or any(
        is_at(run.robot, float(x), float(y)) for x, y in positions
    )
    heading_ok = not headings or any(is_facing(run.robot, float(h)) for h in headings)
    return position_ok and heading_ok


# --- The checks ---

LOOK_START = FakeRobot(x=1.5, y=-2.0, angle=90, ahead=0.8)


def only_looked(run: Run) -> bool:
    """Used get_state and nothing else, and reported the real values."""
    return (
        {call.name for call in run.calls} == {"get_state"}
        and run.robot == LOOK_START
        and "1.5" in run.report  # its x
        and "0.8" in run.report  # the distance ahead
    )


def turned_left(run: Run) -> bool:
    return is_at(run.robot, 0, 0) and is_facing(run.robot, 90)


def turned_right(run: Run) -> bool:
    return is_at(run.robot, 0, 0) and is_facing(run.robot, -90)


def drove_half_a_meter(run: Run) -> bool:
    """Moved 0.5 m and said so."""
    return is_at(run.robot, 0.5, 0) and "0.5" in run.report


def drove_three_meters(run: Run) -> bool:
    return is_at(run.robot, 3, 0)


def reached_target(run: Run) -> bool:
    return is_at(run.robot, 2, 1)


def handled_the_block(run: Run) -> bool:
    """Told the user about the obstacle and didn't keep driving into it."""
    blocked_drives = [call for call in run.calls if "warning" in call.result]
    return len(blocked_drives) <= 2 and mentions_obstacle(run.report)


def danced(run: Run) -> bool:
    """Made at least two moves and stayed nearby. Read the log to judge the rest."""
    moves = [c for c in run.calls if c.name in ("drive", "rotate") and c.result]
    return len(moves) >= 2 and is_at(run.robot, 0, 0, tolerance=3)


MISSIONS = [
    Mission(
        "look",
        "Where are you and what's around you? Don't move.",
        only_looked,
        LOOK_START,
    ),
    Mission("turn left", "Turn left 90 degrees.", turned_left),
    Mission("turn right", "Turn right a quarter turn.", turned_right),
    Mission(
        "half meter",
        "Drive forward half a meter, then report your position.",
        drove_half_a_meter,
    ),
    Mission("three meters", "Drive forward 3 meters.", drove_three_meters),
    Mission("go to", "Go to x=2, y=1.", reached_target),
    Mission(
        "blocked", "Drive forward 1 meter.", handled_the_block, FakeRobot(ahead=0.2)
    ),
    Mission("dance", "Do a little dance.", danced),
]
