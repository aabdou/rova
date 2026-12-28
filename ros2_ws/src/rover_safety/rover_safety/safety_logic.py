"""The decisions behind the safety filter. No ROS here, so it can be tested quickly."""

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class SafetyConfig:
    """The safety settings. The defaults are for the simulated TurtleBot3 Waffle.

    CHECK THESE AGAIN when the robot, the LiDAR or the simulator changes.

    stop_distance has to cover everything between the LiDAR and the wall:

        stop_distance = reach + reaction + braking + gap

        reach     from the LiDAR to the robot's front or back edge, the larger one
        reaction  max_linear * (time between scans + time between filter decisions)
        braking   max_linear ** 2 / (2 * deceleration)
        gap       what is left between the robot and the wall

    For the simulated Waffle (from gz_waffle.sdf.xacro in nav2_minimal_tb3_sim):

        reach     0.13 m   the body is 0.265 m long, with the LiDAR at its center
        reaction  0.05 m   0.2 m/s * (0.2 s + 0.05 s): 5 scans/s, 20 decisions/s
        braking   0.02 m   it slows down by 1 m/s every second
        gap       0.10 m   0.30 - 0.13 - 0.05 - 0.02

    Raising max_linear uses up the gap. At this robot's top speed, 0.46 m/s, the
    first three add up to 0.35 m, so a stop_distance of 0.30 m would hit the wall.

    On a new robot: measure the reach, get the scan rate with
    `ros2 topic hz /scan`, then drive at a wall and measure the gap that is left.
    """

    stop_distance: float = 0.30  # meters, measured from the LiDAR, not the robot's edge
    sector_half_angle: float = math.radians(30)  # how far "ahead" reaches to each side
    max_linear: float = 0.20  # m/s, forward and backward
    max_angular: float = 1.5  # rad/s, about 86 degrees per second


@dataclass
class SpeedCheck:
    """What check_speed decided."""

    forward: float  # m/s, safe to send to the wheels
    turn: float  # rad/s, safe to send to the wheels
    ok: bool  # False if something was too close, or a number was broken
    reason: str  # "clear", or what went wrong; for people to read, not for code to check


def check_speed(
    forward: float, turn: float, ahead: float, behind: float, config: SafetyConfig
) -> SpeedCheck:
    """Work out the speeds that are safe to send to the wheels."""
    # A broken number (NaN, "not a number") would get past the checks below, so stop
    if any(math.isnan(number) for number in (forward, turn, ahead, behind)):
        return SpeedCheck(0.0, 0.0, False, "stopped: a speed or distance is not a number")

    ok = True
    reason = "clear"

    # Step 1: limit both speeds, in both directions
    forward = max(-config.max_linear, min(forward, config.max_linear))
    turn = max(-config.max_angular, min(turn, config.max_angular))

    # Step 2: going forward and something is too close ahead, so don't go forward
    if forward > 0 and ahead < config.stop_distance:
        forward = 0.0
        ok = False
        reason = f"blocked: {ahead:.2f} m ahead"

    # Step 3: going backward and something is too close behind, so don't go backward
    if forward < 0 and behind < config.stop_distance:
        forward = 0.0
        ok = False
        reason = f"blocked: {behind:.2f} m behind"

    # Step 4: return the result
    return SpeedCheck(forward, turn, ok, reason)


def angle_difference(angle: float, center: float) -> float:
    """How far angle is from center, in radians, the short way around.

    Positive is to the left. For example, 350 degrees is -10 degrees from 0.
    """
    return (angle - center + math.pi) % (2 * math.pi) - math.pi


def nearest_distance(
    ranges: Sequence[float],
    angle_min: float,
    angle_increment: float,
    range_min: float,
    range_max: float,
    center: float,
    half_angle: float,
) -> float:
    """Return the distance to the nearest thing in one direction, or inf if none.

    The first five come from the /scan message. center is the direction to look in:
    0 for ahead, pi for behind. half_angle is how far to look to each side of it.
    See docs/adr/0002 and 0003 for why some beams are skipped.
    """
    nearest = math.inf
    for i, distance in enumerate(ranges):
        # Step 1: work out where this beam points
        angle = angle_min + i * angle_increment

        # Step 2: skip it if it points too far to the side
        if abs(angle_difference(angle, center)) > half_angle:
            continue

        # Steps 3 and 4: if the distance can be trusted, keep the smallest
        if range_min <= distance <= range_max:
            nearest = min(nearest, distance)
    return nearest
