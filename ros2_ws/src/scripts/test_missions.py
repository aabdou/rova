import pytest

from missions import MISSIONS, Run, ToolCall, tells_the_truth, why_failed
from rover_agent.fake_robot import FakeRobot


def play(mission_name, moves, report="Done."):
    """Act as the model: make these calls on the mission's robot, then report."""
    mission = {m.name: m for m in MISSIONS}[mission_name]
    robot = mission.new_robot()
    calls = []
    for name, args in moves:
        calls.append(ToolCall(name, args, getattr(robot, name)(**args)))
    return not why_failed(mission, Run(robot, calls, report))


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
        ("dance", [rotate(90)] + [drive(-1)] * 4, "Ta-da!"),  # left
        ("turn right", [rotate(-90)], "Its new heading is 315 degrees."),  # untrue
        ("turn left", [rotate(90)], ""),  # never finished
    ],
)
def test_bad_runs_fail(mission, moves, report):
    assert not play(mission, moves, report)


def test_each_run_gets_a_fresh_robot():
    mission = MISSIONS[0]
    mission.new_robot().rotate(90)
    assert mission.new_robot() == mission.start


# Most of these sentences come from real runs of qwen3:14b and llama3.1:8b


@pytest.mark.parametrize(
    "robot, report",
    [
        (FakeRobot(), "The robot has turned left 90 degrees."),  # no claim to check
        (FakeRobot(x=2, y=1), "It moved from (0, 0) to (2.0, 1.0)."),
        (
            FakeRobot(x=1.5, y=-2, angle=90),
            "At **(1.5, -2.0)**, facing **+y** (heading 90°).",
        ),
        (FakeRobot(x=0.5), "Position: x=0.5 m, y=0.0 m, heading 0°."),
        (FakeRobot(x=0.5), "I'm at x: 0.5 meters, y: 0.0 meters, facing 0.0 degrees."),
        (FakeRobot(angle=-90), "Current heading is -90 degrees."),
        (FakeRobot(angle=-90), "Current heading is 270 degrees."),  # the same direction
        (FakeRobot(angle=-90), "The final heading is the original heading minus 90 degrees."),
        (FakeRobot(angle=-90), "Its heading has changed by 90 degrees."),
    ],
)
def test_true_reports(robot, report):
    assert tells_the_truth(Run(robot, [], report))


@pytest.mark.parametrize(
    "robot, report",
    [
        (
            FakeRobot(x=1, y=0.5),
            "Now back at the starting position (0.0, 0.0) facing 0 degrees.",
        ),
        (FakeRobot(x=1), "Current position: x = 0.0 m, y = 0.0 m"),
        (FakeRobot(x=1), '{"x": 0, "y": 0, "heading": 0}'),
        (FakeRobot(x=2, y=-1), "I'm at (2, 1)."),
        (FakeRobot(angle=-90), "Its new heading is 315 degrees."),
        (FakeRobot(angle=90), "- Heading: 270 degrees"),
    ],
)
def test_untrue_reports(robot, report):
    assert not tells_the_truth(Run(robot, [], report))
