import math

import pytest

from rover_safety.safety_logic import SafetyConfig, check_speed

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
