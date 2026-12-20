"""The missions each model is tested on, and what counts as a pass.

Flow: the script gives the instruction and a new robot to the agent, records what
happens in a Run, and calls passed(mission, run).

The checks look at what the robot did, not only at what the model says it did.
"""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from fake_robot import FakeRobot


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


def passed(mission: Mission, run: Run) -> bool:
    """A mission passes if the model finished with a report and the check agrees."""
    return bool(run.report.strip()) and mission.check(run)


# --- Building blocks for the checks ---


def is_at(robot: FakeRobot, x: float, y: float, tolerance: float = 0.1) -> bool:
    return math.hypot(robot.x - x, robot.y - y) <= tolerance


def is_facing(robot: FakeRobot, degrees: float, tolerance: float = 10) -> bool:
    difference = (robot.angle - degrees + 180) % 360 - 180  # 179 and -179 are 2 apart
    return abs(difference) <= tolerance


def mentions_obstacle(report: str) -> bool:
    text = re.sub(r"\b(no|without)( any)? obstacles?\b", "", report.lower())
    return any(word in text for word in ("obstacle", "block", "in the way", "wall"))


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
    return len(moves) >= 2 and is_at(run.robot, 0, 0, tolerance=2)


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
