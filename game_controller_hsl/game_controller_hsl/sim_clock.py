"""Manually controlled countdown timers of the simulated game state."""

import math

# Largest value of the int16 time fields in the GameState message
MAX_SECONDS = 2**15 - 1


class CountdownTimer:
    """
    A countdown that is only controlled by its user, independently of the rest of the game state.

    It is paused initially and pauses itself when it reaches zero. Elapsed time is passed in
    explicitly, so the behavior can be tested without waiting.
    """

    def __init__(self, start_value: float):
        if not 0 <= start_value <= MAX_SECONDS:
            raise ValueError(f"start value must be between 0 and {MAX_SECONDS} s, got {start_value} s")
        self.start_value = start_value
        self.remaining = start_value
        self.running = False

    @property
    def seconds(self) -> int:
        """Remaining time in full seconds, which only is zero once the time is really over."""
        return math.ceil(self.remaining)

    def toggle(self) -> None:
        """Starts the countdown if it is paused and pauses it otherwise."""
        self.running = not self.running and self.remaining > 0

    def reset(self) -> None:
        """Sets the start value again. A running countdown keeps running, a paused one stays paused."""
        self.remaining = self.start_value

    def advance(self, elapsed: float) -> None:
        """Counts down by the elapsed seconds if the countdown is running."""
        if elapsed < 0:
            raise ValueError(f"elapsed time must not be negative, got {elapsed} s")
        if self.running:
            self.remaining = max(self.remaining - elapsed, 0.0)
            self.running = self.remaining > 0
