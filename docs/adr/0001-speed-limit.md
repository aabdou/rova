# ADR 0001: Limit the robot to 0.2 m/s

- **Status:** Accepted. Checked once in the simulator, see "Measured" below.
- **Date:** 2026-12-27

## Context

The safety filter stops the robot when something is closer than 0.30 m
(`stop_distance`). The robot doesn't stop on the spot. It keeps moving until the
next LiDAR reading arrives, the filter reacts and the wheels slow down. The faster
it goes, the further it travels in that time, so the stop distance only works up to
a certain speed.

These numbers are for the simulated TurtleBot3 Waffle. Unless noted, they come from
`gz_waffle.sdf.xacro` in the `nav2_minimal_tb3_sim` package.

| | Value |
|---|---|
| LiDAR to the robot's front or back edge | 0.13 m |
| LiDAR readings | 5 per second, so up to 0.2 s old |
| Filter decisions (our choice) | 20 per second, so up to 0.05 s later |
| Slowing down | 1 m/s every second |
| Top speed of the wheels | 0.46 m/s |

## Decision

Limit forward and backward speed to **0.2 m/s**.

We first picked 0.2 as a slow, cautious speed, then checked it against the numbers
above. It leaves about 10 cm between the robot and the wall:

    reaction = speed * (0.2 + 0.05)          = 0.05 m
    braking  = speed * speed / (2 * 1)       = 0.02 m
    gap      = 0.30 - 0.13 - 0.05 - 0.02     = 0.10 m

**Measured** on 2026-12-28, by driving at a wall in the simulator: the robot stopped
with the wall 0.23 m from the LiDAR. That leaves a gap of 0.23 - 0.13 = 0.10 m, the
same as calculated. This is one run, and the LiDAR's distances vary by about 1 cm.

## Consequences

- The robot is slow: 1 m takes about 5 seconds.
- The limit covers everything that goes through the safety filter: the keyboard and
  our own `drive`. It does **not** cover Nav2, which publishes straight to `/cmd_vel`
  and has its own limit, 0.5 m/s in its default settings.

## Changing the speed

The limit is `max_linear` in `SafetyConfig`
(`ros2_ws/src/rover_safety/rover_safety/safety_logic.py`).

| Speed | Gap if `stop_distance` stays 0.30 m | `stop_distance` for a 10 cm gap |
|---|---|---|
| 0.1 m/s | 14 cm | 0.27 m |
| **0.2 m/s** | **10 cm** | **0.30 m** |
| 0.3 m/s | 5 cm | 0.36 m |
| 0.4 m/s | hits the wall | 0.42 m |
| 0.46 m/s | hits the wall | 0.46 m |

**To go faster**, raise `max_linear` and `stop_distance` together, using the table.
A larger `stop_distance` also means the robot can't get as close to things or fit
through spaces as tight. A LiDAR with more readings per second shortens the reaction
distance, so `stop_distance` can grow less.

**To go slower**, lower `max_linear`. Nothing else has to change: the gap only gets
bigger. Leave `stop_distance` at 0.30 m, because "ahead" is a slice 30° to each side,
and closer to the robot that slice is narrower than the robot itself.

**In both cases**, update the numbers in the `SafetyConfig` comment, then drive at a
wall and measure the gap that is left.

## When to revisit

Work the numbers out again if any of these change:

- the robot: its size, brakes or top speed
- the LiDAR, or where it is mounted
- the simulator
- how often the filter decides
