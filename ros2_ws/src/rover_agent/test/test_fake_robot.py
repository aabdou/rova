import pytest

from rover_agent.fake_robot import FakeRobot


def position(robot):
    return robot.x, robot.y


def distances(robot):
    return robot.ahead, robot.left, robot.behind, robot.right


# --- get_state ---


def test_get_state_reports_position_and_surroundings():
    robot = FakeRobot(x=1.0, y=2.0, angle=90.0, ahead=0.5)
    assert robot.get_state() == {
        "x": 1.0,
        "y": 2.0,
        "heading_degrees": 90.0,
        "ahead": 0.5,
        "left": 5.0,
        "right": 5.0,
        "behind": 5.0,
    }


# --- drive ---


@pytest.mark.parametrize(
    "angle, meters, expected",
    [
        (0, 1.0, (1.0, 0.0)),
        (90, 1.0, (0.0, 1.0)),
        (180, 1.0, (-1.0, 0.0)),
        (30, 1.0, (0.866, 0.5)),
        (0, -1.0, (-1.0, 0.0)),
    ],
)
def test_drive_moves_in_the_direction_it_faces(angle, meters, expected):
    robot = FakeRobot(angle=angle)
    result = robot.drive(meters)
    assert position(robot) == pytest.approx(expected, abs=0.001)
    assert result == {"requested_meters": meters, "measured_meters": meters}


def test_drive_updates_ahead_and_behind():
    robot = FakeRobot(ahead=3.0, behind=2.0)
    robot.drive(1.0)
    assert (robot.ahead, robot.behind) == pytest.approx((2.0, 3.0))


@pytest.mark.parametrize(
    "robot, meters, moved",
    [
        (FakeRobot(ahead=0.5), 1.0, 0.2),
        (FakeRobot(behind=0.5), -1.0, -0.2),
        (FakeRobot(ahead=0.2), 1.0, 0.0),  # already too close: must not back up
    ],
)
def test_drive_stops_before_an_obstacle_and_warns(robot, meters, moved):
    result = robot.drive(meters)
    assert robot.x == pytest.approx(moved)
    assert result["measured_meters"] == pytest.approx(moved)
    assert "warning" in result


def test_drive_does_not_warn_about_a_small_shortfall():
    result = FakeRobot(ahead=1.2).drive(1.0)  # moves 0.9 of 1.0
    assert result["measured_meters"] == pytest.approx(0.9)
    assert "warning" not in result


# --- rotate ---


@pytest.mark.parametrize(
    "start, degrees, expected",
    [(0, 90, 90), (0, -90, -90), (170, 90, -100), (-170, -90, 100), (0, 360, 0)],
)
def test_rotate_keeps_the_angle_between_minus_180_and_180(start, degrees, expected):
    robot = FakeRobot(angle=start)
    result = robot.rotate(degrees)
    assert robot.angle == pytest.approx(expected)
    assert result == {"requested_degrees": degrees, "measured_degrees": degrees}


@pytest.mark.parametrize(
    "turns, expected",
    [
        # expected = (ahead, left, behind, right)
        ([90], (2, 3, 4, 1)),
        ([-90], (4, 1, 2, 3)),
        ([180], (3, 4, 1, 2)),
        ([360], (1, 2, 3, 4)),
        ([30], (1, 2, 3, 4)),  # too small to face another wall
        ([45, 45], (2, 3, 4, 1)),  # small turns add up
    ],
)
def test_rotate_shifts_the_distances(turns, expected):
    robot = FakeRobot(ahead=1, left=2, behind=3, right=4)
    for degrees in turns:
        robot.rotate(degrees)
    assert distances(robot) == expected


def test_blocked_robot_can_turn_and_drive_away():
    robot = FakeRobot(ahead=0.5)
    assert "warning" in robot.drive(1.0)
    robot.rotate(90)
    assert "warning" not in robot.drive(1.0)
    assert position(robot) == pytest.approx((0.2, 1.0))


# --- navigate_to ---


def test_navigate_to_moves_the_robot_to_open_space():
    robot = FakeRobot(ahead=0.5)
    result = robot.navigate_to(2, 1, 90)
    assert result == {"status": "SUCCEEDED", "x": 2, "y": 1}
    assert (*position(robot), robot.angle) == (2, 1, 90)
    assert distances(robot) == (5.0, 5.0, 5.0, 5.0)


@pytest.mark.parametrize("status", ["ABORTED", "TIMEOUT"])
def test_failed_navigate_to_does_not_move_the_robot(status):
    robot = FakeRobot(ahead=0.5, nav_result=status)
    result = robot.navigate_to(2, 1, 90)
    assert result == {"status": status, "x": 0.0, "y": 0.0}
    assert robot == FakeRobot(ahead=0.5, nav_result=status)
