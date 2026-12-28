# ADR 0002: "Ahead" means within 30° of the robot's front

- **Status:** Accepted
- **Date:** 2026-12-27

## Context

The LiDAR measures distances all the way around the robot. The safety filter only
cares about what the robot could drive into. In a hallway, the walls beside the robot
are close, but they are not in its way:

| Direction | Hits | Distance | In the way? |
|---|---|---|---|
| 0° | end of the hallway | 5 m | yes |
| 90° | left wall | 0.25 m | no |

If every direction counted, the nearest distance would be 0.25 m and the robot would
refuse to move. So we need a cutoff for what counts as "ahead".

## Decision

Only look at beams inside a V, and ignore the rest:

    skip  \    keep    /  skip
           \          /
            \        /
              robot

- **The center of the V** is the direction we ask about: 0° for ahead, 180° for behind.
  0° is the robot's front, not a direction in the room, so the V turns with the robot.
- **The V reaches 30° to each side** of its center.

Why 30°: at the stop distance, 0.30 m, the V reaches 15 cm to each side
(`0.30 * sin(30°)`). The robot, with its wheels, also reaches about 15 cm to each side,
so the V is about as wide as the robot.

| Angle to each side | Reaches to each side at 0.30 m | Result |
|---|---|---|
| 15° | 8 cm | misses things that would hit the robot's corners |
| **30°** | **15 cm** | **about the robot's width** |
| 45° | 21 cm | stops for walls the robot would drive past |

## Consequences

- Things beside the robot are not checked. On a curve, its side can still hit something.
- The V only just covers the wheels, so something thin at the very edge could be missed.

## Changing it

The setting is `sector_half_angle` in `SafetyConfig`
(`ros2_ws/src/rover_safety/rover_safety/safety_logic.py`).

Check it again if the robot's width or `stop_distance` changes
(see [ADR 0001](0001-speed-limit.md)):

    stop_distance * sin(sector_half_angle) = half the robot's width, or slightly more
