import unittest
from unittest.mock import patch

from minesweeper.agents.probabilistic_agent import ProbabilisticAgent
from minesweeper.environment import FLAGGED, HIDDEN, GameStatus, Observation
from minesweeper.inference.probability import compute_probabilities


def make_observation(
    grid: tuple[tuple[int, ...], ...], total_mines: int
) -> Observation:
    return Observation(
        rows=len(grid),
        cols=len(grid[0]),
        total_mines=total_mines,
        grid=grid,
        status=GameStatus.IN_PROGRESS,
        moves=1,
    )


class ProbabilityTests(unittest.TestCase):
    def test_symmetric_frontier_cells_have_equal_probabilities(self) -> None:
        observation = make_observation(((HIDDEN, 1, HIDDEN),), total_mines=1)

        result = compute_probabilities(observation)

        self.assertTrue(result.exact)
        self.assertEqual(result.consistent_worlds, 2)
        self.assertAlmostEqual(result.probabilities[(0, 0)], 0.5)
        self.assertAlmostEqual(result.probabilities[(0, 2)], 0.5)
        self.assertAlmostEqual(result.expected_mines, 1.0)

    def test_total_mines_combine_frontier_and_interior_probabilities(self) -> None:
        observation = make_observation(
            (
                (1, HIDDEN, HIDDEN),
                (HIDDEN, HIDDEN, HIDDEN),
                (HIDDEN, HIDDEN, HIDDEN),
            ),
            total_mines=2,
        )

        result = compute_probabilities(observation)

        self.assertTrue(result.exact)
        self.assertEqual(result.consistent_worlds, 15)
        self.assertEqual(len(result.frontier_cells), 3)
        self.assertEqual(len(result.interior_cells), 5)
        for cell in result.frontier_cells:
            self.assertAlmostEqual(result.probabilities[cell], 1 / 3)
        for cell in result.interior_cells:
            self.assertAlmostEqual(result.probabilities[cell], 1 / 5)
        self.assertAlmostEqual(result.expected_mines, 2.0)

    def test_number_and_flag_can_prove_cells_safe_or_mines(self) -> None:
        mine_observation = make_observation(((1, HIDDEN),), total_mines=1)
        safe_observation = make_observation(
            ((HIDDEN, 1, FLAGGED),), total_mines=1
        )

        mine_result = compute_probabilities(mine_observation)
        safe_result = compute_probabilities(safe_observation)

        self.assertEqual(mine_result.mine_cells, [(0, 1)])
        self.assertEqual(safe_result.safe_cells, [(0, 0)])

    def test_node_limit_marks_partial_probabilities_as_inexact_for_agent(self) -> None:
        observation = make_observation(((HIDDEN, 1, HIDDEN),), total_mines=1)
        partial_result = compute_probabilities(observation, node_limit=3)

        self.assertFalse(partial_result.exact)
        self.assertEqual(partial_result.nodes_explored, 3)

        with patch(
            "minesweeper.agents.probabilistic_agent.compute_probabilities",
            return_value=partial_result,
        ):
            action = ProbabilisticAgent().choose_hunt_action(observation)

        self.assertTrue(action.is_guess)


if __name__ == "__main__":
    unittest.main()
