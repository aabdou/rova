"""The safety filter node: passes speeds to the wheels only when it is safe.

Flow: the keyboard or the agent publishes the speed it wants on /cmd_vel_raw. 20 times
a second, this node checks it against the LiDAR and publishes a safe one on /cmd_vel.

The rules are in safety_logic.py. This file only connects them to ROS.
"""

import math
import time

import rclpy
from geometry_msgs.msg import Twist
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan

from rover_safety.safety_logic import SafetyConfig, check_speed, nearest_distance

# The stopping distance depends on this, see docs/adr/0001-speed-limit.md
DECISIONS_PER_SECOND = 20

# Seconds without a message before we stop. Must be longer than the time between two
# LiDAR messages: the simulated one sends 5 a second, so this allows two to go missing.
DEFAULT_TIMEOUT = 0.5


class SafetyFilter(Node):
    def __init__(self):
        super().__init__("safety_filter")
        self.read_settings()
        self.command_time = self.scan_time = -math.inf  # nothing received yet
        self.active = False  # is someone driving right now?
        self.status = "idle"  # the last thing we printed

        self.wheels = self.create_publisher(Twist, "/cmd_vel", 10)
        self.create_subscription(Twist, "/cmd_vel_raw", self.on_command, 10)
        self.create_subscription(LaserScan, "/scan", self.on_scan, qos_profile_sensor_data)
        self.create_timer(1 / DECISIONS_PER_SECOND, self.decide)

    def read_settings(self) -> None:
        """Read the settings ROS was given. Any that are missing keep their default."""
        default = SafetyConfig()
        degrees = math.degrees(default.sector_half_angle)
        self.config = SafetyConfig(
            stop_distance=self.setting("stop_distance", default.stop_distance),
            sector_half_angle=math.radians(self.setting("sector_half_angle_degrees", degrees)),
            max_linear=self.setting("max_linear", default.max_linear),
            max_angular=self.setting("max_angular", default.max_angular),
        )
        self.timeout = self.setting("timeout", DEFAULT_TIMEOUT)

    def setting(self, name: str, default: float) -> float:
        return self.declare_parameter(name, default).value

    def describe_settings(self) -> str:
        """The settings in use, so a misspelled name in the settings file shows up."""
        return (
            f"max_linear {self.config.max_linear:g} m/s, "
            f"max_angular {self.config.max_angular:g} rad/s, "
            f"stop_distance {self.config.stop_distance:g} m, "
            f"sector_half_angle_degrees {math.degrees(self.config.sector_half_angle):g}, "
            f"timeout {self.timeout:g} s"
        )

    # --- Remember the latest messages ---

    def on_command(self, msg: Twist) -> None:
        self.forward, self.turn = msg.linear.x, msg.angular.z
        self.command_time = time.monotonic()

    def on_scan(self, msg: LaserScan) -> None:
        self.ahead = self.look(msg, 0.0)
        self.behind = self.look(msg, math.pi)
        self.scan_time = time.monotonic()

    def look(self, msg: LaserScan, center: float) -> float:
        return nearest_distance(
            msg.ranges,
            msg.angle_min,
            msg.angle_increment,
            msg.range_min,
            msg.range_max,
            center,
            self.config.sector_half_angle,
        )

    # --- Decide what to send to the wheels ---

    def decide(self) -> None:
        now = time.monotonic()

        # Step 1: nobody is asking to move. Stop once, then stay quiet, because Nav2
        # also publishes to /cmd_vel and we would fight it.
        if now - self.command_time > self.timeout:
            if self.active:
                self.send(0.0, 0.0)
                self.active = False
                self.report("idle", "idle" + self.nearest_thing(now))
            return

        self.active = True

        # Step 2: no LiDAR, so we can't see
        if now - self.scan_time > self.timeout:
            self.send(0.0, 0.0)
            self.report("no lidar", "stopped: no LiDAR", warn=True)
            return

        # Step 3: check the speed and send what is safe
        result = check_speed(self.forward, self.turn, self.ahead, self.behind, self.config)
        self.send(result.forward, result.turn)
        if result.ok:
            self.report("driving", "driving")
        else:
            self.report("refused", result.reason, warn=True)

    def send(self, forward: float, turn: float) -> None:
        msg = Twist()
        msg.linear.x = float(forward)
        msg.angular.z = float(turn)
        self.wheels.publish(msg)

    # --- Tell people what is going on ---

    def report(self, status: str, text: str, warn: bool = False) -> None:
        """Print text, but only when the status changes. We decide 20 times a second."""
        if status == self.status:
            return
        self.status = status
        if warn:
            self.get_logger().warning(text)
        else:
            self.get_logger().info(text)

    def nearest_thing(self, now: float) -> str:
        """For example ", nearest thing 0.24 m ahead". Empty if we don't know."""
        if now - self.scan_time > self.timeout:
            return ""
        distance, side = min((self.ahead, "ahead"), (self.behind, "behind"))
        return "" if math.isinf(distance) else f", nearest thing {distance:.2f} m {side}"


def main() -> None:
    rclpy.init()
    node = SafetyFilter()
    node.get_logger().info(f"Safety filter is running: {node.describe_settings()}")
    try:
        rclpy.spin(node)  # runs until Ctrl+C
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
