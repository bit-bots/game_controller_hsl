import pytest
from game_controller_hsl.sim_clock import SimGameClock
from game_controller_hsl_interfaces.msg import GameState

HALF = 600.0
KICKOFF = 10.0


class Game:
    """Drives a SimGameClock like the simulator does, with a controllable time."""

    def __init__(self):
        self.now = 0.0
        self.msg = GameState()
        self.clock = SimGameClock(HALF, KICKOFF, self.now)
        self.clock.update(self.msg, self.now)

    def wait(self, seconds: float) -> None:
        self.now += seconds
        self.clock.update(self.msg, self.now)

    def set(self, **fields) -> None:
        for name, value in fields.items():
            setattr(self.msg, name, value)
        self.clock.update(self.msg, self.now)

    def kick_off(self) -> None:
        self.set(main_state=GameState.STATE_READY)
        self.set(main_state=GameState.STATE_SET)
        self.set(main_state=GameState.STATE_PLAYING)


def test_rejects_non_positive_durations() -> None:
    with pytest.raises(ValueError):
        SimGameClock(0.0, KICKOFF, 0.0)
    with pytest.raises(ValueError):
        SimGameClock(HALF, -1.0, 0.0)


def test_clock_starts_with_first_playing_state() -> None:
    game = Game()
    assert game.msg.seconds_remaining == HALF
    assert game.msg.first_half is True
    game.set(main_state=GameState.STATE_READY)
    game.wait(30)
    game.set(main_state=GameState.STATE_SET)
    game.wait(5)
    assert game.msg.seconds_remaining == HALF
    game.set(main_state=GameState.STATE_PLAYING)
    game.wait(20)
    assert game.msg.seconds_remaining == HALF - 20


def test_clock_keeps_running_in_ready_set_and_brief_stop() -> None:
    game = Game()
    game.kick_off()
    game.wait(10)
    # A goal leads to ready and set for the next kick-off, the clock keeps running
    game.set(own_score=1, main_state=GameState.STATE_READY)
    game.wait(10)
    game.set(main_state=GameState.STATE_SET)
    game.wait(10)
    game.set(main_state=GameState.STATE_PLAYING, stopped=True)
    game.wait(10)
    assert game.msg.seconds_remaining == HALF - 40


def test_clock_halts_when_finished_and_stays_at_zero() -> None:
    game = Game()
    game.kick_off()
    game.wait(100)
    game.set(main_state=GameState.STATE_FINISHED)
    game.wait(100)
    assert game.msg.seconds_remaining == HALF - 100
    game.set(main_state=GameState.STATE_PLAYING)
    game.wait(HALF * 2)
    assert game.msg.seconds_remaining == 0


def test_timeout_resets_clock_to_start_of_stoppage_and_halts_it() -> None:
    game = Game()
    game.kick_off()
    game.wait(100)
    # Play stops for a kick-off after a goal
    game.set(main_state=GameState.STATE_READY)
    game.wait(20)
    assert game.msg.seconds_remaining == HALF - 120
    game.set(game_phase=GameState.GAME_PHASE_TIMEOUT)
    assert game.msg.seconds_remaining == HALF - 100
    game.wait(120)
    assert game.msg.seconds_remaining == HALF - 100
    game.set(game_phase=GameState.GAME_PHASE_NORMAL)
    game.wait(5)
    assert game.msg.seconds_remaining == HALF - 105


def test_timeout_during_brief_stop_resets_to_start_of_stop() -> None:
    game = Game()
    game.kick_off()
    game.wait(50)
    game.set(stopped=True)
    game.wait(15)
    game.set(game_phase=GameState.GAME_PHASE_TIMEOUT)
    assert game.msg.seconds_remaining == HALF - 50


def test_kickoff_timer_counts_down_and_pauses_during_stop() -> None:
    game = Game()
    assert game.msg.secondary_time == 0
    game.kick_off()
    assert game.msg.secondary_time == KICKOFF
    game.wait(3)
    assert game.msg.secondary_time == KICKOFF - 3
    game.set(stopped=True)
    game.wait(5)
    assert game.msg.secondary_time == KICKOFF - 3
    game.set(stopped=False)
    game.wait(KICKOFF)
    assert game.msg.secondary_time == 0


def test_kickoff_timer_ends_when_play_stops() -> None:
    game = Game()
    game.kick_off()
    game.wait(3)
    game.set(own_score=1, main_state=GameState.STATE_READY)
    assert game.msg.secondary_time == 0


def test_kickoff_timer_starts_after_a_goal() -> None:
    game = Game()
    game.kick_off()
    game.wait(KICKOFF + 30)
    assert game.msg.secondary_time == 0
    game.set(rival_score=1)
    game.kick_off()
    assert game.msg.secondary_time == KICKOFF


def test_no_kickoff_timer_for_set_plays() -> None:
    game = Game()
    game.kick_off()
    game.wait(KICKOFF + 30)
    game.set(main_state=GameState.STATE_READY, set_play=GameState.SET_PLAY_DIRECT_FREE_KICK)
    game.set(main_state=GameState.STATE_PLAYING)
    assert game.msg.secondary_time == 0


def test_second_half_resets_clock() -> None:
    game = Game()
    game.kick_off()
    game.wait(HALF)
    game.set(main_state=GameState.STATE_FINISHED)
    game.clock.start_second_half(game.msg)
    game.wait(0)
    assert game.msg.first_half is False
    assert game.msg.main_state == GameState.STATE_INITIAL
    assert game.msg.seconds_remaining == HALF
    game.wait(60)
    assert game.msg.seconds_remaining == HALF
    game.kick_off()
    game.wait(60)
    assert game.msg.seconds_remaining == HALF - 60


def test_time_jumping_backwards_counts_no_time() -> None:
    game = Game()
    game.kick_off()
    game.wait(10)
    assert game.clock.update(game.msg, game.now - 5) is False
    assert game.msg.seconds_remaining == HALF - 10
    assert game.clock.update(game.msg, game.now) is True
    assert game.msg.seconds_remaining == HALF - 15
