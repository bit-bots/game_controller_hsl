#!/usr/bin/env python3

# This script was based on the teleop_twist_keyboard package
# original code can be found at https://github.com/ros-teleop/teleop_twist_keyboard
# The script provides a simple mechanism to test robot behavior in different game states,
# when no game controller is running

import select
import sys
import termios
import time
import tty

import rclpy
from game_controller_hsl.sim_clock import CountdownTimer
from game_controller_hsl.utils import get_parameters_from_other_node
from game_controller_hsl_interfaces.msg import GameState
from rclpy.node import Node


class SimGameState(Node):
    DEFAULT_PLAYERS_PER_TEAM = 4
    STATE_KEYS = {
        "0": ("STATE_INITIAL", GameState.STATE_INITIAL),
        "1": ("STATE_READY", GameState.STATE_READY),
        "2": ("STATE_SET", GameState.STATE_SET),
        "3": ("STATE_PLAYING", GameState.STATE_PLAYING),
        "4": ("STATE_FINISHED", GameState.STATE_FINISHED),
    }
    COMPETITION_TYPE_KEYS = {
        "5": ("COMPETITION_TYPE_SMALL", GameState.COMPETITION_TYPE_SMALL),
        "6": ("COMPETITION_TYPE_MIDDLE", GameState.COMPETITION_TYPE_MIDDLE),
        "7": ("COMPETITION_TYPE_LARGE", GameState.COMPETITION_TYPE_LARGE),
    }
    GAME_PHASE_KEYS = {
        "a": ("GAME_PHASE_NORMAL", GameState.GAME_PHASE_NORMAL),
        "b": ("GAME_PHASE_PENALTY_SHOOT_OUT", GameState.GAME_PHASE_PENALTY_SHOOT_OUT),
        "c": ("GAME_PHASE_EXTRA_TIME", GameState.GAME_PHASE_EXTRA_TIME),
        "d": ("GAME_PHASE_TIMEOUT", GameState.GAME_PHASE_TIMEOUT),
    }
    SET_PLAY_KEYS = {
        "e": ("SET_PLAY_NONE", GameState.SET_PLAY_NONE),
        "f": ("SET_PLAY_DIRECT_FREE_KICK", GameState.SET_PLAY_DIRECT_FREE_KICK),
        "g": ("SET_PLAY_INDIRECT_FREE_KICK", GameState.SET_PLAY_INDIRECT_FREE_KICK),
        "h": ("SET_PLAY_PENALTY_KICK", GameState.SET_PLAY_PENALTY_KICK),
        "i": ("SET_PLAY_THROW_IN", GameState.SET_PLAY_THROW_IN),
        "j": ("SET_PLAY_GOAL_KICK", GameState.SET_PLAY_GOAL_KICK),
        "k": ("SET_PLAY_CORNER_KICK", GameState.SET_PLAY_CORNER_KICK),
    }

    def __init__(self):
        super().__init__("sim_gamestate")
        self.logger = self.get_logger()

        # Start values of the timers, named after the message fields they fill. The defaults are the
        # duration of a half and the time after which the ball is free during a kick-off.
        self.game_clock = CountdownTimer(self.declare_parameter("seconds_remaining", 600.0).value)
        self.secondary_clock = CountdownTimer(self.declare_parameter("secondary_time", 10.0).value)
        # The default is the rate at which the GameController sends its state
        self.publish_period = self.declare_parameter("publish_period", 0.5).value
        if self.publish_period <= 0:
            raise ValueError(f"parameter 'publish_period' must be positive, got {self.publish_period}")
        self.last_time = self.now_seconds()

        params = self.load_parameters()
        self.team_id = int(params["team_id"])
        self.player_number = int(params["bot_id"])
        self.has_kick = True

        self.settings = termios.tcgetattr(sys.stdin)

        # Same QoS as the real GameController receiver
        self.publisher = self.create_publisher(GameState, "gamestate", 1)

    def now_seconds(self) -> float:
        return self.get_clock().now().nanoseconds / 1e9

    def advance_clocks(self) -> None:
        """Accounts the time since the last call to the running timers."""
        now = self.now_seconds()
        elapsed = now - self.last_time
        self.last_time = now
        if elapsed < 0:
            # E.g. because a simulation was reset
            self.logger.warn("Clock jumped backwards, the timers did not advance for this step")
            return
        self.game_clock.advance(elapsed)
        self.secondary_clock.advance(elapsed)

    def load_parameters(self) -> dict[str, int | str]:
        """
        Tries fetching team_id and bot_id from parameter blackboard.
        If the blackboard is unavailable, fall back to manual/default values.
        """
        try:
            self.logger.info("Trying to fetch team_id and bot_id from parameter blackboard")
            params = get_parameters_from_other_node(
                self,
                "parameter_blackboard",
                ["team_id", "bot_id"],
                service_timeout_sec=5.0,
            )
        except TimeoutError:
            self.logger.warn("Parameter blackboard not available")
            params = {}

        team_id = params.get("team_id")
        bot_id = params.get("bot_id")

        if team_id is None:
            self.logger.warn("No team_id found in parameter blackboard")
            params["team_id"] = int(input("Please enter team id: "))

        if bot_id is None:
            self.logger.warn("No bot_id found in parameter blackboard, assuming player 1")
            params["bot_id"] = 1

        return params

    def create_game_state_msg(self):
        game_state_msg = GameState()
        game_state_msg.players_per_team = self.DEFAULT_PLAYERS_PER_TEAM
        game_state_msg.kicking_team = self.team_id
        game_state_msg.first_half = True

        self.sync_team_mates(game_state_msg)
        return game_state_msg

    def apply_key(self, game_state_msg, key):
        if key == "\x03":
            return False
        elif key in self.STATE_KEYS:
            game_state_msg.main_state = self.STATE_KEYS[key][1]
        elif key in self.COMPETITION_TYPE_KEYS:
            game_state_msg.competition_type = self.COMPETITION_TYPE_KEYS[key][1]
        elif key in self.GAME_PHASE_KEYS:
            game_state_msg.game_phase = self.GAME_PHASE_KEYS[key][1]
        elif key in self.SET_PLAY_KEYS:
            game_state_msg.set_play = self.SET_PLAY_KEYS[key][1]
        elif key == "p":
            game_state_msg.penalized = not game_state_msg.penalized

            if game_state_msg.penalized:
                # Use any generic penalty type, which is not in place as they
                # all lead to the same timeout penalty and are likely handled
                # the same way
                game_state_msg.penalty = GameState.PENALTY_ILLEGAL_POSITIONING
            else:
                # If penalized is toggled off, we also cannot be penalized in place anymore
                game_state_msg.penalized_in_place = False
        elif key == "l":
            game_state_msg.penalized_in_place = not game_state_msg.penalized_in_place
            game_state_msg.penalized = game_state_msg.penalized_in_place
            game_state_msg.penalty = (
                GameState.PENALTY_MOTION_IN_SET if game_state_msg.penalized_in_place else GameState.PENALTY_NONE
            )
        elif key == "y":
            game_state_msg.has_yellow_card = not game_state_msg.has_yellow_card
            if game_state_msg.has_yellow_card:
                game_state_msg.has_red_card = False
                game_state_msg.cautions = 1
            else:
                game_state_msg.cautions = 0
        elif key == "r":
            game_state_msg.has_red_card = not game_state_msg.has_red_card
            if game_state_msg.has_red_card:
                game_state_msg.has_yellow_card = False
                game_state_msg.cautions = 2
                game_state_msg.penalized = True
                game_state_msg.penalized_in_place = False
                game_state_msg.penalty = GameState.PENALTY_SENT_OFF
            else:
                game_state_msg.cautions = 0
                game_state_msg.penalized = False
                game_state_msg.penalty = GameState.PENALTY_NONE
        elif key == "t":
            if game_state_msg.kicking_team == self.team_id:
                game_state_msg.kicking_team = self.team_id + 1
            else:
                game_state_msg.kicking_team = self.team_id
        elif key == "s":
            game_state_msg.stopped = not game_state_msg.stopped
        elif key == "o":
            game_state_msg.first_half = not game_state_msg.first_half
        elif key == "m":
            self.game_clock.toggle()
        elif key == "M":
            self.game_clock.reset()
        elif key == "n":
            self.secondary_clock.toggle()
        elif key == "N":
            self.secondary_clock.reset()
        elif key == "+":
            game_state_msg.own_score += 1
            game_state_msg.main_state = GameState.STATE_READY
        elif key == "-":
            game_state_msg.rival_score += 1
            game_state_msg.main_state = GameState.STATE_READY

        self.sync_team_mates(game_state_msg)
        return True

    def sync_team_mates(self, game_state_msg):
        player_count = max(game_state_msg.players_per_team, self.player_number)
        player_index = self.player_number - 1

        game_state_msg.team_mates_with_penalty = [False] * player_count
        game_state_msg.team_mates_with_yellow_card = [False] * player_count
        game_state_msg.team_mates_with_red_card = [False] * player_count

        game_state_msg.team_mates_with_penalty[player_index] = game_state_msg.penalized
        game_state_msg.team_mates_with_yellow_card[player_index] = game_state_msg.has_yellow_card

    def key_mapping_info(self) -> str:
        def build_key_mapping_string(key_mapping: dict[str, tuple[str, int]]) -> str:
            bindings = []
            for key, mapping in key_mapping.items():
                bindings.append(f"{key}: {mapping[0]} = {mapping[1]}")

            return "\n".join(bindings)

        return f"""
{build_key_mapping_string(self.STATE_KEYS)}

{build_key_mapping_string(self.COMPETITION_TYPE_KEYS)}

Set the game phase by entering:
{build_key_mapping_string(self.GAME_PHASE_KEYS)}

Set play states by entering:
{build_key_mapping_string(self.SET_PLAY_KEYS)}

p:     toggle penalized
l:     toggle in place penalty
y:     toggle yellow card
r:     toggle red card
t:     toggle kicking team
s:     toggle stopped state
+:     increase own score by 1
-:     increase rival score by 1
o:     toggle first/second half

m:     start/stop the game time
M:     reset the game time
n:     start/stop the secondary time
N:     reset the secondary time
"""

    @staticmethod
    def timer_state(timer: CountdownTimer) -> str:
        return "running" if timer.running else "stopped"

    def game_state_info(self, game_state_msg: GameState):
        return f"""
Competition Type:   {game_state_msg.competition_type}, Game Phase: {game_state_msg.game_phase}
Main State:         {game_state_msg.main_state}, Set Play:   {game_state_msg.set_play}

Kicking Team:       {game_state_msg.kicking_team}
Penalized:          {game_state_msg.penalized}
In Place Penalized: {game_state_msg.penalized_in_place}
Yellow Card:        {game_state_msg.has_yellow_card}
Red Card:           {game_state_msg.has_red_card}
Stopped:            {game_state_msg.stopped}

Goals(Own : Rival): {game_state_msg.own_score} : {game_state_msg.rival_score}

Half:               {"first" if game_state_msg.first_half else "second"}
Game Time:          {game_state_msg.seconds_remaining // 60:02d}:{game_state_msg.seconds_remaining % 60:02d} ({self.timer_state(self.game_clock)})
Secondary Time:     {game_state_msg.secondary_time} ({self.timer_state(self.secondary_clock)})

CTRL-C to quit"""

    def loop(self):
        game_state_msg = self.create_game_state_msg()
        displayed_lines = 0
        next_publish = 0.0

        try:
            print(self.key_mapping_info())
            # Stay in cbreak mode for the whole loop. Switching modes per key would discard keys
            # pressed while the state is published or redrawn.
            tty.setcbreak(sys.stdin.fileno())

            while rclpy.ok():
                # Keep the node clock current, e.g. when running on simulation time
                rclpy.spin_once(self, timeout_sec=0)
                key = self.get_key(timeout=max(next_publish - time.monotonic(), 0.0))
                # Time passed before the key press belongs to the previous state of the timers
                self.advance_clocks()
                if key is not None and not self.apply_key(game_state_msg, key):
                    break
                game_state_msg.seconds_remaining = self.game_clock.seconds
                game_state_msg.secondary_time = self.secondary_clock.seconds

                # Publish on every change and periodically, like the real GameController. Receivers may
                # extrapolate the timers, so stopped timers have to be sent repeatedly as well.
                if key is not None or time.monotonic() >= next_publish:
                    game_state_msg.header.stamp = self.get_clock().now().to_msg()
                    self.publisher.publish(game_state_msg)
                    next_publish = time.monotonic() + self.publish_period

                    # Redraw the state below the key mapping
                    sys.stdout.write("\x1b[A\x1b[K" * displayed_lines)
                    game_state_str = self.game_state_info(game_state_msg)
                    print(game_state_str)
                    displayed_lines = game_state_str.count("\n") + 1
        except KeyboardInterrupt:
            pass
        except Exception as e:
            print(e)
        finally:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.settings)

    def get_key(self, timeout: float) -> str | None:
        """Returns the next pressed key, or None if no key was pressed within the timeout."""
        ready, _, _ = select.select([sys.stdin], [], [], timeout)
        return sys.stdin.read(1) if ready else None


if __name__ == "__main__":
    rclpy.init(args=None)
    node = SimGameState()
    node.loop()
    node.destroy_node()
    rclpy.try_shutdown()
