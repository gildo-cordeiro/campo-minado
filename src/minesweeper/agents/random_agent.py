"""Random agent: the baseline. Reveals any closed cell, chosen at random.

It has no knowledge of the board: it ignores the numbers and never places
flags. It exists to be compared with the logic and probabilistic agents in
the experiments.

Every reveal after the first is marked with is_guess=True, since the agent
never has any certainty about it. The first move is not a guess, because the
game never puts a mine on the first revealed cell.

The agent uses its own random.Random(seed), created in reset(), so the same
seed repeats the same game.
"""

from __future__ import annotations

import random

from minesweeper.environment import Observation

from .base import Action, Agent


class RandomAgent(Agent):
    name = "random"

    def __init__(self) -> None:
        self.reset()

    def reset(self, seed: int | None = None) -> None:
        self.random_generator = random.Random(seed)

    def choose_action(self, observation: Observation) -> Action:
        row, col = self.random_generator.choice(observation.hidden_cells())
        return Action.reveal(row, col, is_guess=not observation.is_first_move)
