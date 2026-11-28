"""Game clock of the simulated GameController, following the HSL rules on periods of play."""

import math

from game_controller_hsl_interfaces.msg import GameState


class SimGameClock:
    """
    Simulates the game clock (``seconds_remaining``) and the kick-off timer (``secondary_time``).

    The game clock of a half starts with its first playing state and then keeps running through
    ready, set and brief stops. It halts while the half is finished and during timeouts. A timeout
    resets it to the time at which the current stoppage of play began.

    The kick-off timer starts when playing begins after a kick-off, is paused during brief stops
    and timeouts, and ends when play leaves the playing state.

    Times are passed in explicitly, in seconds of any monotonic clock, so the behavior can be
    tested without waiting.
    """

    def __init__(self, half_duration: float, kickoff_duration: float, now: float):
        if half_duration <= 0 or kickoff_duration <= 0:
            raise ValueError(
                f"durations must be positive, got half {half_duration} s and kick-off {kickoff_duration} s"
            )
        self.half_duration = half_duration
        self.kickoff_duration = kickoff_duration
        self.first_half = True
        self.remaining = half_duration
        self.secondary = 0.0
        self.started = False
        # Game clock value when the current stoppage of play began, None while play is running
        self.stoppage_start_remaining: float | None = None
        self.last_time = now
        self.last_main_state = GameState.STATE_INITIAL
        self.last_game_phase = GameState.GAME_PHASE_NORMAL
        self.last_stopped = False

    def update(self, msg: GameState, now: float) -> bool:
        """Advances the clocks to ``now`` and writes them into ``msg``.

        Call this after every change of ``msg`` and periodically. Time since the last call is
        accounted to the state of the last call, then transitions to the state in ``msg`` apply.

        Returns False if the time jumped backwards, e.g. because a simulation was reset. No time
        is counted for such a step.
        """
        jumped_back = now < self.last_time
        elapsed = 0.0 if jumped_back else now - self.last_time
        self.last_time = now

        timeout = self.last_game_phase == GameState.GAME_PHASE_TIMEOUT
        if (
            self.started
            and not timeout
            and self.last_main_state not in (GameState.STATE_INITIAL, GameState.STATE_FINISHED)
        ):
            self.remaining = max(self.remaining - elapsed, 0.0)
        if not timeout and not self.last_stopped:
            self.secondary = max(self.secondary - elapsed, 0.0)

        self._apply_transitions(msg)

        msg.first_half = self.first_half
        msg.seconds_remaining = math.ceil(self.remaining)
        msg.secondary_time = math.ceil(self.secondary)
        return not jumped_back

    def _apply_transitions(self, msg: GameState) -> None:
        was_in_play = self.last_main_state == GameState.STATE_PLAYING and not self.last_stopped
        in_play = msg.main_state == GameState.STATE_PLAYING and not msg.stopped
        if was_in_play and not in_play:
            self.stoppage_start_remaining = self.remaining
        elif in_play:
            self.stoppage_start_remaining = None

        if msg.main_state != GameState.STATE_PLAYING and self.last_main_state == GameState.STATE_PLAYING:
            # The kick-off is over once play stops, e.g. after a goal
            self.secondary = 0.0
        if msg.main_state == GameState.STATE_PLAYING and self.last_main_state != GameState.STATE_PLAYING:
            self.started = True
            if self.last_main_state in (GameState.STATE_READY, GameState.STATE_SET) and (
                msg.set_play == GameState.SET_PLAY_NONE
            ):
                self.secondary = self.kickoff_duration

        entering_timeout = (
            msg.game_phase == GameState.GAME_PHASE_TIMEOUT and self.last_game_phase != GameState.GAME_PHASE_TIMEOUT
        )
        if entering_timeout and self.stoppage_start_remaining is not None:
            self.remaining = self.stoppage_start_remaining

        self.last_main_state = msg.main_state
        self.last_game_phase = msg.game_phase
        self.last_stopped = msg.stopped

    def start_second_half(self, msg: GameState) -> None:
        """Resets the clocks for the second half and moves the game back to the initial state."""
        self.first_half = False
        self.remaining = self.half_duration
        self.secondary = 0.0
        self.started = False
        self.stoppage_start_remaining = None
        msg.main_state = GameState.STATE_INITIAL
        msg.stopped = False
        self.last_main_state = GameState.STATE_INITIAL
        self.last_stopped = False
