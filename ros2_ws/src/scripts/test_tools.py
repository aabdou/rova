import pytest
from pydantic import ValidationError

from fake_robot import FakeRobot
from tools import make_tools


def get_tool(robot, name):
    return {tool.name: tool for tool in make_tools(robot)}[name]


def test_get_state_reports_the_robot_without_changing_it():
    robot = FakeRobot(x=1.0, ahead=0.5)
    result = get_tool(robot, "get_state").invoke({})
    assert result == robot.get_state()
    assert robot == FakeRobot(x=1.0, ahead=0.5)


def test_get_state_ignores_made_up_arguments():
    robot = FakeRobot(ahead=0.5)
    result = get_tool(robot, "get_state").invoke({"side": "left"})
    assert result == robot.get_state()


@pytest.mark.parametrize("meters", [-1.0, 0.5, 1.0])
def test_drive_moves_the_robot(meters):
    robot = FakeRobot()
    result = get_tool(robot, "drive").invoke({"meters": meters})
    assert robot.x == pytest.approx(meters)
    assert result["measured_meters"] == pytest.approx(meters)


@pytest.mark.parametrize(
    "args",
    [
        {"meters": 1.1},
        {"meters": -1.1},
        {"meters": "far"},
        {"meters": 0.5, "speed": 2},  # unknown field
        {},
    ],
)
def test_drive_rejects_bad_arguments_without_moving(args):
    robot = FakeRobot()
    with pytest.raises(ValidationError):
        get_tool(robot, "drive").invoke(args)
    assert robot == FakeRobot()


@pytest.mark.parametrize("degrees", [-360, -90, 45, 360])
def test_rotate_turns_the_robot(degrees):
    robot, expected = FakeRobot(left=3.0), FakeRobot(left=3.0)
    result = get_tool(robot, "rotate").invoke({"degrees": degrees})
    expected.rotate(degrees)
    assert robot == expected
    assert result == {"requested_degrees": degrees, "measured_degrees": degrees}


@pytest.mark.parametrize(
    "args",
    [
        {"degrees": 361},
        {"degrees": -361},
        {"degrees": "left"},
        {"degrees": 90, "direction": "left"},  # unknown field
        {},
    ],
)
def test_rotate_rejects_bad_arguments_without_turning(args):
    robot = FakeRobot()
    with pytest.raises(ValidationError):
        get_tool(robot, "rotate").invoke(args)
    assert robot == FakeRobot()
