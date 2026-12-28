import math

import pytest

from rover_safety.safety_logic import (
    SafetyConfig,
    angle_difference,
    check_speed,
    nearest_distance,
)

CONFIG = SafetyConfig(stop_distance=0.30, max_linear=0.20, max_angular=1.5)
FAR = 2.0
CLOSE = 0.25


def check(forward=0.0, turn=0.0, ahead=FAR, behind=FAR):
    return check_speed(forward, turn, ahead, behind, CONFIG)


@pytest.mark.parametrize("forward, turn", [(0.1, 0.5), (-0.1, -0.5), (0.0, 0.0)])
def test_safe_speeds_are_unchanged(forward, turn):
    result = check(forward, turn)
    assert (result.forward, result.turn) == (forward, turn)
    assert result.ok
    assert result.reason == "clear"


@pytest.mark.parametrize("wanted, allowed", [(5.0, 0.20), (-5.0, -0.20)])
def test_forward_speed_is_limited(wanted, allowed):
    result = check(forward=wanted)
    assert result.forward == allowed
    assert result.ok


@pytest.mark.parametrize("wanted, allowed", [(9.0, 1.5), (-9.0, -1.5)])
def test_turning_speed_is_limited(wanted, allowed):
    result = check(turn=wanted)
    assert result.turn == allowed
    assert result.ok


def test_wall_ahead_stops_forward_but_not_turning():
    result = check(forward=0.2, turn=0.5, ahead=CLOSE)
    assert (result.forward, result.turn) == (0.0, 0.5)
    assert not result.ok
    assert result.reason == "blocked: 0.25 m ahead"


def test_wall_behind_stops_backward_but_not_turning():
    result = check(forward=-0.2, turn=0.5, behind=CLOSE)
    assert (result.forward, result.turn) == (0.0, 0.5)
    assert not result.ok
    assert result.reason == "blocked: 0.25 m behind"


def test_can_back_away_from_a_wall_ahead():
    result = check(forward=-0.2, ahead=CLOSE)
    assert result.forward == -0.2
    assert result.ok


def test_can_drive_away_from_a_wall_behind():
    result = check(forward=0.2, behind=CLOSE)
    assert result.forward == 0.2
    assert result.ok


def test_can_turn_when_boxed_in():
    result = check(turn=0.5, ahead=CLOSE, behind=CLOSE)
    assert result.turn == 0.5
    assert result.ok


def test_exactly_at_the_stop_distance_is_allowed():
    assert check(forward=0.2, ahead=0.30).forward == 0.2


def test_nothing_in_range_is_clear():
    result = check(forward=0.2, ahead=math.inf, behind=math.inf)
    assert result.forward == 0.2
    assert result.ok


@pytest.mark.parametrize("broken", ["forward", "turn", "ahead", "behind"])
def test_a_broken_number_stops_everything(broken):
    numbers = {"forward": 0.2, "turn": 0.5, broken: math.nan}
    result = check(**numbers)
    assert (result.forward, result.turn) == (0.0, 0.0)
    assert not result.ok
    assert result.reason.startswith("stopped")


# --- nearest_distance ---

AHEAD = 0
BEHIND = 180


def look(center, beams, first_beam=0):
    """Look at a scan with one beam per degree. beams maps degrees to distances."""
    ranges = [math.inf] * 360
    for degrees, distance in beams.items():
        ranges[(degrees - first_beam) % 360] = distance
    return nearest_distance(
        ranges,
        angle_min=math.radians(first_beam),
        angle_increment=math.radians(1),
        range_min=0.12,
        range_max=20.0,
        center=math.radians(center),
        half_angle=math.radians(30),
    )


@pytest.mark.parametrize(
    "angle, center, expected",
    [(10, 0, 10), (350, 0, -10), (280, 0, -80), (170, 180, -10), (-170, 180, 10)],
)
def test_angle_difference_goes_the_short_way(angle, center, expected):
    difference = angle_difference(math.radians(angle), math.radians(center))
    assert math.degrees(difference) == pytest.approx(expected)


def test_returns_the_nearest_of_several():
    assert look(AHEAD, {0: 1.2, 10: 0.9, 20: 1.5}) == 0.9


def test_ahead_and_behind_are_separate():
    beams = {0: 1.0, 180: 2.0}
    assert look(AHEAD, beams) == 1.0
    assert look(BEHIND, beams) == 2.0


@pytest.mark.parametrize("degrees", [29, 331])
def test_beams_inside_the_v_count(degrees):
    assert look(AHEAD, {degrees: 0.7}) == 0.7


@pytest.mark.parametrize("degrees", [31, 90, 270, 329])
def test_beams_outside_the_v_are_skipped(degrees):
    assert look(AHEAD, {degrees: 0.7}) == math.inf


@pytest.mark.parametrize("bad", [0.0, 0.05, 25.0, math.inf, -math.inf, math.nan])
def test_distances_we_cannot_trust_are_skipped(bad):
    assert look(AHEAD, {0: bad, 10: 0.9}) == 0.9


@pytest.mark.parametrize("limit", [0.12, 20.0])
def test_distances_at_the_limits_count(limit):
    assert look(AHEAD, {0: limit}) == limit


def test_nothing_seen_is_inf():
    assert look(AHEAD, {}) == math.inf


def test_lidar_that_starts_at_the_back():
    beams = {0: 1.0, 180: 2.0}
    assert look(AHEAD, beams, first_beam=-180) == 1.0
    assert look(BEHIND, beams, first_beam=-180) == 2.0
