"""Tests for the safety filter node. They need ROS, so they only run in the container.

They call the node's functions directly, with a fake clock and fake wheels, so there is
no waiting and no simulator. The rules themselves are tested in test_safety_logic.py.
"""

import math
from types import SimpleNamespace

import pytest

rclpy = pytest.importorskip("rclpy", reason="needs ROS, run it in the container")

from geometry_msgs.msg import Twist  # noqa: E402
from sensor_msgs.msg import LaserScan  # noqa: E402

from rover_safety import safety_filter  # noqa: E402
from rover_safety.safety_logic import SafetyConfig  # noqa: E402

STOP = (0.0, 0.0)


class FakeWheels:
    def __init__(self):
        self.sent = []

    def publish(self, msg):
        self.sent.append((msg.linear.x, msg.angular.z))


class FakeLogger:
    def __init__(self):
        self.lines = []

    def info(self, text):
        self.lines.append(("info", text))

    def warning(self, text):
        self.lines.append(("warning", text))


class Robot:
    """The node, plus what the tests need to drive it."""

    def __init__(self, node, clock):
        self.node = node
        self.clock = clock
        self.wheels = node.wheels = FakeWheels()
        self.log = FakeLogger()
        node.get_logger = lambda: self.log

    def want(self, forward, turn=0.0):
        msg = Twist()
        msg.linear.x, msg.angular.z = forward, turn
        self.node.on_command(msg)

    def see(self, ahead=5.0, behind=5.0):
        msg = LaserScan()
        msg.angle_increment = math.radians(1)
        msg.range_min, msg.range_max = 0.1, 20.0
        ranges = [5.0] * 360
        ranges[0], ranges[180] = ahead, behind
        msg.ranges = ranges
        self.node.on_scan(msg)

    def wait(self, seconds):
        self.clock.now += seconds

    def decide(self):
        """Run one decision and return what it sent to the wheels."""
        self.wheels.sent.clear()
        self.node.decide()
        return self.wheels.sent


@pytest.fixture
def start_node():
    """Start the node as if its settings were typed on the command line."""

    def start(**settings):
        command_line = ["--ros-args"]
        for name, value in settings.items():
            command_line += ["-p", f"{name}:={value}"]
        rclpy.init(args=command_line)
        return safety_filter.SafetyFilter()

    yield start
    rclpy.shutdown()


@pytest.fixture
def node(start_node):
    return start_node()


@pytest.fixture
def clock(monkeypatch):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(safety_filter, "time", SimpleNamespace(monotonic=lambda: clock.now))
    return clock


@pytest.fixture
def robot(node, clock):
    return Robot(node, clock)


def test_uses_the_right_topics(node):
    assert node.wheels.topic_name == "/cmd_vel"
    listens_to = {subscription.topic_name for subscription in node.subscriptions}
    assert {"/cmd_vel_raw", "/scan"} <= listens_to


def test_quiet_until_someone_wants_to_move(robot):
    robot.see()
    assert robot.decide() == []


def test_passes_on_a_safe_speed(robot):
    robot.see()
    robot.want(0.1, turn=0.5)
    assert robot.decide() == [(0.1, 0.5)]


def test_wall_ahead_stops_forward_but_not_turning(robot):
    robot.see(ahead=0.25)
    robot.want(0.1, turn=0.5)
    assert robot.decide() == [(0.0, 0.5)]


def test_wall_behind_stops_backward(robot):
    robot.see(behind=0.25)
    robot.want(-0.1)
    assert robot.decide() == [STOP]


def test_uses_the_latest_scan(robot):
    robot.want(0.1)
    robot.see(ahead=0.25)
    assert robot.decide() == [STOP]
    robot.see(ahead=2.0)
    assert robot.decide() == [(0.1, 0.0)]


def test_stops_once_then_goes_quiet_when_nobody_is_asking(robot):
    robot.see()
    robot.want(0.1)
    robot.decide()

    robot.wait(0.6)
    robot.see()
    assert robot.decide() == [STOP]
    assert robot.decide() == []


def test_drives_again_after_going_quiet(robot):
    robot.want(0.1)
    robot.decide()
    robot.wait(0.6)
    robot.decide()

    robot.see()
    robot.want(0.1)
    assert robot.decide() == [(0.1, 0.0)]


def test_does_not_move_before_the_first_scan(robot):
    robot.want(0.1, turn=0.5)
    assert robot.decide() == [STOP]


def test_stops_when_the_lidar_goes_quiet(robot):
    robot.see()
    robot.wait(0.6)
    robot.want(0.1, turn=0.5)
    assert robot.decide() == [STOP]


def test_short_gaps_between_messages_are_fine(robot):
    robot.see()
    robot.want(0.1)
    robot.wait(0.4)
    assert robot.decide() == [(0.1, 0.0)]


# --- What it prints ---


def test_prints_only_when_something_changes(robot):
    robot.see()
    robot.want(0.1)
    for _ in range(5):
        robot.decide()
    assert robot.log.lines == [("info", "driving")]


def test_prints_why_it_was_blocked_and_the_distance_when_idle(robot):
    robot.want(0.1)
    robot.see(ahead=0.29)
    robot.decide()
    robot.see(ahead=0.24)  # it rolls a bit further, which is not a new line
    robot.decide()

    robot.wait(0.6)
    robot.see(ahead=0.24)
    robot.decide()
    assert robot.log.lines == [
        ("warning", "blocked: 0.29 m ahead"),
        ("info", "idle, nearest thing 0.24 m ahead"),
    ]


def test_idle_names_the_side_that_is_nearest(robot):
    robot.see(ahead=2.0, behind=0.5)
    robot.want(0.1)
    robot.decide()
    robot.wait(0.6)
    robot.see(ahead=2.0, behind=0.5)
    robot.decide()
    assert robot.log.lines[-1] == ("info", "idle, nearest thing 0.50 m behind")


def test_prints_when_the_lidar_is_missing(robot):
    robot.want(0.1)
    robot.decide()
    robot.wait(0.6)
    robot.decide()
    assert robot.log.lines == [("warning", "stopped: no LiDAR"), ("info", "idle")]


# --- Settings ---


def test_missing_settings_keep_their_defaults(node):
    default = SafetyConfig()
    assert node.config.stop_distance == default.stop_distance
    assert node.config.sector_half_angle == pytest.approx(default.sector_half_angle)
    assert node.config.max_linear == default.max_linear
    assert node.config.max_angular == default.max_angular
    assert node.timeout == safety_filter.DEFAULT_TIMEOUT


def test_uses_the_settings_it_is_given(start_node):
    node = start_node(
        stop_distance=0.5,
        sector_half_angle_degrees=45.0,
        max_linear=0.1,
        max_angular=1.0,
        timeout=0.8,
    )
    assert node.config == SafetyConfig(
        stop_distance=0.5, sector_half_angle=math.radians(45), max_linear=0.1, max_angular=1.0
    )
    assert node.timeout == 0.8
    assert node.describe_settings() == (
        "max_linear 0.1 m/s, max_angular 1 rad/s, stop_distance 0.5 m, "
        "sector_half_angle_degrees 45, timeout 0.8 s"
    )


def test_settings_change_what_the_robot_does(start_node, clock):
    robot = Robot(start_node(stop_distance=0.5, max_linear=0.1, timeout=1.0), clock)

    robot.see(ahead=0.6)
    robot.want(0.2)
    assert robot.decide() == [(0.1, 0.0)]  # the lower speed limit

    robot.see(ahead=0.4)
    assert robot.decide() == [STOP]  # the longer stop distance

    robot.see(ahead=0.6)
    robot.wait(0.8)
    assert robot.decide() == [(0.1, 0.0)]  # the longer timeout
