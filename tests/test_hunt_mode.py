import unittest
from unittest.mock import patch

from minesweeper.agents.base import ActionType
from minesweeper.agents.logic_agent import LogicAgent
from minesweeper.agents.probabilistic_agent import ProbabilisticAgent
from minesweeper.environment import (
    HIDDEN,
    Game,
    GameConfig,
    GameStatus,
    InvalidMoveError,
    Observation,
)
from minesweeper.inference.rules import DeductionResult


class MineHuntGameTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game(GameConfig(rows=3, cols=3, mines=3), seed=7, hunt_mode=True)
        self.game.reveal(1, 1)

    def hidden_mine(self) -> tuple[int, int]:
        assert self.game._board is not None
        return next(
            cell
            for cell in self.game.observe().hidden_cells()
            if self.game._board.is_mine(*cell)
        )

    def test_safe_reveal_passes_turn_and_mine_keeps_turn(self) -> None:
        assert self.game._board is not None
        safe_cell = next(
            cell
            for cell in self.game.observe().hidden_cells()
            if not self.game._board.is_mine(*cell)
        )
        self.game.reveal(*safe_cell)
        self.assertEqual(self.game.current_player, "human")

        self.game.reveal(*self.hidden_mine())
        self.assertEqual(self.game.current_player, "human")
        self.assertEqual(self.game.scores["human"], 1)
        self.assertEqual(self.game.status, GameStatus.IN_PROGRESS)

    def test_first_player_to_majority_wins(self) -> None:
        self.game.reveal(*self.hidden_mine())
        self.assertEqual(self.game.current_player, "agent")
        self.game.reveal(*self.hidden_mine())

        self.assertEqual(self.game.status, GameStatus.WON)
        self.assertEqual(self.game.winner, "agent")
        self.assertEqual(self.game.scores["agent"], 2)

    def test_flags_are_not_allowed_in_hunt_mode(self) -> None:
        with self.assertRaises(InvalidMoveError):
            self.game.flag(0, 0)

    def test_normal_game_still_ends_when_a_mine_is_opened(self) -> None:
        game = Game(GameConfig(rows=3, cols=3, mines=3), seed=7)
        game.reveal(1, 1)
        assert game._board is not None
        mine = next(iter(game._board.mines))

        result = game.reveal(*mine)

        self.assertTrue(result.hit_mine)
        self.assertEqual(game.status, GameStatus.LOST)

    def test_all_mines_found_with_equal_scores_is_a_draw(self) -> None:
        game = Game(GameConfig(rows=3, cols=3, mines=2), seed=7, hunt_mode=True)
        game.reveal(1, 1)
        assert game._board is not None
        mines = list(game._board.mines)
        safe_cell = next(
            cell for cell in game.observe().hidden_cells() if cell not in mines
        )

        game.reveal(*mines[0])
        game.reveal(*safe_cell)
        game.reveal(*mines[1])

        self.assertEqual(game.status, GameStatus.WON)
        self.assertIsNone(game.winner)
        self.assertEqual(game.scores, {"human": 1, "agent": 1})


class MineHuntAgentTests(unittest.TestCase):
    def test_logic_agent_reveals_a_deduced_mine(self) -> None:
        observation = Observation(
            rows=1,
            cols=2,
            total_mines=1,
            grid=((1, HIDDEN),),
            status=GameStatus.IN_PROGRESS,
            moves=1,
        )

        action = LogicAgent().choose_hunt_action(observation)

        self.assertEqual(action.type, ActionType.REVEAL)
        self.assertEqual(action.cell, (0, 1))

    def test_logic_agent_does_not_choose_a_proven_safe_cell(self) -> None:
        observation = Observation(
            rows=1,
            cols=3,
            total_mines=1,
            grid=((0, HIDDEN, HIDDEN),),
            status=GameStatus.IN_PROGRESS,
            moves=1,
        )

        safe_deduction = DeductionResult(safe={(0, 1)})
        with (
            patch(
                "minesweeper.agents.logic_agent.deduce",
                return_value=DeductionResult(),
            ),
            patch(
                "minesweeper.agents.logic_agent.deduce_with_dpll",
                return_value=safe_deduction,
            ),
        ):
            action = LogicAgent().choose_hunt_action(observation)

        self.assertEqual(action.type, ActionType.REVEAL)
        self.assertEqual(action.cell, (0, 2))

    def test_probabilistic_agent_reveals_the_highest_mine_probability(self) -> None:
        observation = Observation(
            rows=1,
            cols=2,
            total_mines=1,
            grid=((1, HIDDEN),),
            status=GameStatus.IN_PROGRESS,
            moves=1,
        )

        action = ProbabilisticAgent().choose_hunt_action(observation)

        self.assertEqual(action.type, ActionType.REVEAL)
        self.assertEqual(action.cell, (0, 1))
        self.assertFalse(action.is_guess)


if __name__ == "__main__":
    unittest.main()
