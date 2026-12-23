import pytest
from game_controller_hsl.sim_clock import MAX_SECONDS, CountdownTimer

START = 10.0


@pytest.mark.parametrize("start_value", [-1.0, MAX_SECONDS + 1, float("nan")])
def test_rejects_values_that_do_not_fit_the_message(start_value: float) -> None:
    with pytest.raises(ValueError):
        CountdownTimer(start_value)


def test_is_paused_at_start_value_initially() -> None:
    timer = CountdownTimer(START)
    timer.advance(3)
    assert not timer.running
    assert timer.seconds == START


def test_toggle_starts_and_pauses() -> None:
    timer = CountdownTimer(START)
    timer.toggle()
    timer.advance(3)
    assert timer.seconds == START - 3
    timer.toggle()
    timer.advance(3)
    assert timer.seconds == START - 3
    timer.toggle()
    timer.advance(3)
    assert timer.seconds == START - 6


@pytest.mark.parametrize("running", [True, False])
def test_reset_restores_start_value_and_keeps_running_state(running: bool) -> None:
    timer = CountdownTimer(START)
    timer.toggle()
    timer.advance(3)
    if not running:
        timer.toggle()
    timer.reset()
    assert timer.seconds == START
    assert timer.running is running


def test_pauses_at_zero_until_reset() -> None:
    timer = CountdownTimer(START)
    timer.toggle()
    timer.advance(START + 1)
    assert timer.seconds == 0
    assert not timer.running
    timer.toggle()
    assert not timer.running
    timer.reset()
    timer.toggle()
    assert timer.running
    assert timer.seconds == START


def test_seconds_are_zero_only_when_time_is_over() -> None:
    timer = CountdownTimer(START)
    timer.toggle()
    timer.advance(START - 0.1)
    assert timer.seconds == 1


def test_rejects_negative_elapsed_time() -> None:
    with pytest.raises(ValueError):
        CountdownTimer(START).advance(-1)
