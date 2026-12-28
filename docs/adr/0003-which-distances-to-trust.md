# ADR 0003: Only trust distances between `range_min` and `range_max`

- **Status:** Accepted for the simulator. Must be revisited before the real rover.
- **Date:** 2026-12-27

## Context

Every `/scan` message has one distance per beam, but some of them are not real
distances. The same message says which ones to trust:

- `range_min`: the closest distance the LiDAR can measure
- `range_max`: the furthest distance it can measure

In our simulator these are almost 0 m and 20 m (`gz_waffle.sdf.xacro`).

## Decision

Use a distance only if:

    range_min <= distance <= range_max

Otherwise skip that beam and look at the others. For a LiDAR that measures from
0.12 m to 20 m:

| Distance | Used? | Why |
|---|---|---|
| 0 | no | below `range_min`; many LiDARs send 0 for "no distance" |
| 0.05 | no | too close to measure, so the number can't be trusted |
| 0.7 | **yes** | |
| 25 | no | above `range_max` |
| `inf` | no | above `range_max`; usually nothing was near enough to see |
| `NaN` | no | not a number, so every comparison with it is false |

If every beam in the V is skipped (see [ADR 0002](0002-what-counts-as-ahead.md)), the
nearest distance is `inf`, which the safety check treats as clear.

## Consequences

- One line handles every bad value, with no special cases for `inf` and `NaN`.
- We read both limits from the message, so a new LiDAR needs no code change.
- **Skipping is not always safe.** Something closer than `range_min` is really there,
  but we act as if it isn't. The same goes for a broken LiDAR that sends only bad
  values: the way looks clear.

This is fine in the simulator, where `range_min` is almost 0. It is not fine on a real
robot.

## Before using a real LiDAR

1. Check that `range_min` is well below `stop_distance` (0.30 m), so the robot stops
   before anything gets too close to measure. Many small LiDARs have about 0.10 to
   0.15 m.
2. Find out what it sends for something too close, and for nothing in range.
3. Decide what the robot should do when something is too close to measure. Stopping is
   the safe choice, if the LiDAR lets us tell it apart from "nothing there".
