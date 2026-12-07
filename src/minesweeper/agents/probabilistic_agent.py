"""Probabilistic agent: acts on P(mine | evidence) for every closed cell.

It computes the probabilities (minesweeper.inference.probability) and
decides:

  1. if some cell has P(mine) = 1, it flags it (certainly a mine);
  2. else, if some cell has P(mine) = 0, it reveals it (certainly safe, not a guess);
  3. else nothing is certain, so it reveals the cell with the lowest
     P(mine) and marks the move with is_guess=True.

The certain cells of one computation are all played before computing again,
since new evidence never turns a certain cell into an uncertain one.

Step 3 maximizes the expected utility of the move: losing is the only bad
outcome, and the lowest P(mine) is the move least likely to lose.

Ties (cells with the same lowest probability) are broken in favor of the
cell with fewer closed neighbors, that is corners and edges first. Such a
cell reveals a number that depends on fewer unknown cells, so it tends to
decide its neighbors sooner.

When the probability computation hits its node limit the result is only an
estimate, so no cell is taken as certain: the agent opens the lowest
P(mine) as a guess.

The first move reveals the center of the board. It is not a guess: the game
keeps the first cell and its neighbors free of mines, and the center has
the most neighbors, so it opens the largest region.
"""

from __future__ import annotations

from minesweeper.environment import Cell, Observation
from minesweeper.inference.probability import ProbabilityResult, compute_probabilities

from .base import Action, Agent

# Probabilities closer than this are treated as equal when breaking ties.
TIE_TOLERANCE = 1e-9


def _cell_name(cell: Cell) -> str:
    """Same chess-style name the CLI shows: column letter + row number."""
    row, col = cell
    letters = ""
    col += 1
    while col:
        col, rest = divmod(col - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return f"{letters}{row + 1}"


def _percent(probability: float) -> str:
    return f"{probability * 100:.1f}%"


class ProbabilisticAgent(Agent):
    name = "prob"

    def __init__(self) -> None:
        self.reset()

    def reset(self, seed: int | None = None) -> None:
        self.last_probabilities: dict[Cell, float] = {}
        self.last_result: ProbabilityResult | None = None
        self._reason: list[str] = []
        self._pending_mines: list[Cell] = []
        self._pending_safe: list[Cell] = []

    def choose_hunt_action(self, observation: Observation) -> Action:
        if observation.is_first_move:
            center = (observation.rows // 2, observation.cols // 2)
            self._reason = ["  primeira jogada: abre o centro (sempre segura)"]
            return Action.reveal(*center)

        result = compute_probabilities(observation)
        self.last_result = result
        self.last_probabilities = result.probabilities.copy()
        cell, tied = self._most_likely_mine(self.last_probabilities)
        probability = self.last_probabilities[cell]
        certain = result.exact and probability == 1.0
        certainty_label = "certeza" if certain else "chute"
        self._reason = [
            f"  caça à mina: {certainty_label} em {_cell_name(cell)}, "
            f"maior P(mina) = {_percent(probability)}",
            self._summary(result),
        ]
        if tied > 1:
            self._reason.insert(1, f"    empate entre {tied} células")
        return Action.reveal(*cell, is_guess=not certain)

    def choose_action(self, observation: Observation) -> Action:
        if observation.is_first_move:
            self.last_probabilities = {}
            self.last_result = None
            center = (observation.rows // 2, observation.cols // 2)
            self._reason = ["  primeira jogada: abre o centro (sempre segura)"]
            return Action.reveal(*center)

        hidden = set(observation.hidden_cells())
        self._pending_mines = [cell for cell in self._pending_mines if cell in hidden]
        self._pending_safe = [cell for cell in self._pending_safe if cell in hidden]
        reused = bool(self._pending_mines or self._pending_safe)

        if not reused:
            result = compute_probabilities(observation)
            self.last_result = result
            if result.exact:
                self._pending_mines = result.mine_cells
                self._pending_safe = result.safe_cells
        result = self.last_result
        assert result is not None
        self.last_probabilities = {
            cell: probability for cell, probability in result.probabilities.items() if cell in hidden
        }

        if self._pending_mines:
            cell = self._pending_mines.pop(0)
            self._reason = self._explain_certain(cell, "mina", result, reused)
            return Action.flag(*cell)

        if self._pending_safe:
            cell = self._pending_safe.pop(0)
            self._reason = self._explain_certain(cell, "segura", result, reused)
            return Action.reveal(*cell)

        cell, tied = self._least_likely_mine(observation, self.last_probabilities)
        self._reason = self._explain_guess(cell, tied, result)
        return Action.reveal(*cell, is_guess=True)

    def explain(self) -> list[str]:
        return self._reason

    # ----- decision helpers ------------------------------------------------

    @staticmethod
    def _least_likely_mine(
        observation: Observation, probabilities: dict[Cell, float]
    ) -> tuple[Cell, int]:
        """Cell with the lowest P(mine); ties go to the one with fewer closed neighbors.

        Returns the cell and how many cells shared that lowest probability.
        """
        lowest = min(probabilities.values())
        candidates = [
            cell for cell, probability in probabilities.items() if probability - lowest <= TIE_TOLERANCE
        ]

        def closed_neighbors(cell: Cell) -> int:
            return sum(observation.is_hidden(*neighbor) for neighbor in observation.neighbors(*cell))

        best = min(candidates, key=lambda cell: (closed_neighbors(cell), cell))
        return best, len(candidates)

    @staticmethod
    def _most_likely_mine(probabilities: dict[Cell, float]) -> tuple[Cell, int]:
        highest = max(probabilities.values())
        candidates = [
            cell
            for cell, probability in probabilities.items()
            if highest - probability <= TIE_TOLERANCE
        ]
        return min(candidates), len(candidates)

    # ----- explanations ----------------------------------------------------

    @staticmethod
    def _summary(result: ProbabilityResult) -> str:
        line = (
            f"    fronteira: {len(result.frontier_cells)} células em {result.components} "
            f"componente(s), {result.nodes_explored} nós explorados"
        )
        if not result.exact:
            line += " [yellow](limite atingido: estimativa)[/yellow]"
        return line

    def _explain_certain(self, cell: Cell, kind: str, result: ProbabilityResult, reused: bool) -> list[str]:
        color = "red" if kind == "mina" else "green"
        value = "1" if kind == "mina" else "0"
        first = f"  [{color}]{kind}[/{color}]: P(mina) = {value} em {_cell_name(cell)}"
        if reused:
            return [first + " [dim](certeza do cálculo anterior)[/dim]"]
        return [first, self._summary(result)]

    def _explain_guess(self, cell: Cell, tied: int, result: ProbabilityResult) -> list[str]:
        probabilities = self.last_probabilities
        probability = probabilities[cell]
        lines = [
            f"  [yellow]nada é certo[/yellow]: abre {_cell_name(cell)}, "
            f"menor P(mina) = {_percent(probability)}"
        ]
        if tied > 1:
            lines.append(f"    empate entre {tied} células: prefere a com menos vizinhas fechadas")
        alternatives = sorted(
            (other for other in probabilities if other != cell),
            key=lambda other: probabilities[other],
        )[:3]
        if alternatives:
            listed = ", ".join(
                f"{_cell_name(other)} {_percent(probabilities[other])}" for other in alternatives
            )
            lines.append(f"    próximas: {listed}")
        lines.append(self._summary(result))
        return lines
