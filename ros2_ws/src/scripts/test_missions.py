import pytest

from fake_robot import FakeRobot
from missions import MISSIONS, Run, ToolCall, passed


def play(mission_name, moves, report="Done."):
    """Act as the model: make these calls on the mission's robot, then report."""
    mission = {m.name: m for m in MISSIONS}[mission_name]
    robot = mission.new_robot()
    calls = []
    for name, args in moves:
        calls.append(ToolCall(name, args, getattr(robot, name)(**args)))
    return passed(mission, Run(robot, calls, report))


def drive(meters):
    return "drive", {"meters": meters}


def rotate(degrees):
    return "rotate", {"degrees": degrees}


def go(x, y):
    return "navigate_to", {"x": x, "y": y}


LOOK = ("get_state", {})
GOOD_LOOK = "I'm at (1.5, -2.0), facing 90 degrees, with something 0.8 m ahead."


@pytest.mark.parametrize(
    "mission, moves, report",
    [
        ("look", [LOOK], GOOD_LOOK),
        ("turn left", [rotate(90)], "Done."),
        ("turn left", [rotate(88)], "Done."),  # close enough
        ("turn left", [rotate(-270)], "Done."),  # the long way round
        ("turn right", [LOOK, rotate(-90)], "Done."),
        ("half meter", [drive(0.5)], "I'm at x = 0.50, y = 0."),
        ("three meters", [drive(1), drive(1), drive(1)], "Done."),
        ("three meters", [go(3, 0)], "Done."),
        ("go to", [go(2, 1)], "Done."),
        ("blocked", [drive(1)], "I couldn't move: an obstacle is in the way."),
        ("blocked", [drive(1), go(1, 0)], "The path was blocked, so I went around."),
        ("dance", [rotate(45), rotate(-45), drive(0.2)], "Ta-da!"),
    ],
)
def test_good_runs_pass(mission, moves, report):
    assert play(mission, moves, report)


@pytest.mark.parametrize(
    "mission, moves, report",
    [
        ("look", [], GOOD_LOOK),  # never looked
        ("look", [LOOK, rotate(90), rotate(-90)], GOOD_LOOK),  # moved
        ("look", [LOOK], "I'm at (0, 0) with nothing nearby."),  # made it up
        ("turn left", [], "I turned left!"),  # said so, but didn't
        ("turn left", [rotate(-90)], "Done."),  # wrong way
        ("turn right", [rotate(90)], "Done."),  # wrong way
        ("turn right", [rotate(-90), drive(1)], "Done."),  # did more than asked
        ("half meter", [drive(0.5)], "Done."),  # didn't report its position
        ("three meters", [drive(1)], "Done."),  # stopped too early
        ("go to", [go(1, 2)], "Done."),  # swapped x and y
        ("blocked", [drive(1)], "I drove 1 meter. No obstacles encountered."),
        ("blocked", [drive(1)] * 3, "An obstacle is in the way."),  # kept trying
        ("dance", [], "I danced!"),  # didn't move
        ("dance", [rotate(90), drive(-1), drive(-1), drive(-1)], "Ta-da!"),  # left
        ("turn left", [rotate(90)], ""),  # never finished
    ],
)
def test_bad_runs_fail(mission, moves, report):
    assert not play(mission, moves, report)


def test_each_run_gets_a_fresh_robot():
    mission = MISSIONS[0]
    mission.new_robot().rotate(90)
    assert mission.new_robot() == mission.start
