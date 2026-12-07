"""Knowledge-based agent: only plays when it is sure, guesses otherwise.

At each turn it finds what is certain on the visible board in two layers:

  * the fast local rule (minesweeper.inference.rules), which plays the role
    of forward chaining: cheap, sound, but not complete;
  * if they find nothing, a propositional KB in CNF queried with DPLL by
    refutation (minesweeper.inference.propositional): sound and complete
    for what the frontier numbers say.

Then:

  1. if some closed cell is certainly a mine, it flags it;
  2. else, if some closed cell is certainly safe, it reveals it;
  3. else nothing is certain, so it reveals a random closed cell and marks
     the move with is_guess=True (it counts in the "guesses" metric).

The first move reveals the center of the board. It is not a guess, because
the game never puts a mine on the first revealed cell.
"""

from __future__ import annotations

import random

from minesweeper.environment import Cell, Observation
from minesweeper.inference.propositional import deduce_with_dpll
from minesweeper.inference.rules import Deduction, deduce

from .base import Action, Agent

_RULE_NAMES = {
    "local": "regra local (forward chaining)",
    "dpll": "DPLL por refutação",
}


def _cell_name(cell: Cell) -> str:
    """Same chess-style name the CLI shows: column letter + row number."""
    row, col = cell
    letters = ""
    col += 1
    while col:
        col, rest = divmod(col - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return f"{letters}{row + 1}"


def _cell_list(cells) -> str:
    return ", ".join(_cell_name(cell) for cell in sorted(cells))


class LogicAgent(Agent):
    name = "logic"

    def __init__(self, use_dpll: bool = True) -> None:
        self.use_dpll = use_dpll
        self.reset()

    def reset(self, seed: int | None = None) -> None:
        self.random_generator = random.Random(seed)
        self._reason: list[str] = []

    def choose_action(self, observation: Observation) -> Action:
        if observation.is_first_move:
            center = (observation.rows // 2, observation.cols // 2)
            self._reason = ["  primeira jogada: abre o centro (sempre segura)"]
            return Action.reveal(*center)

        result = deduce(observation)
        if not result.found_anything and self.use_dpll:
            # The local rule is stuck: ask the full KB (slower, but complete).
            result = deduce_with_dpll(observation)

        # Sorting keeps the agent deterministic for a given seed.
        if result.mines:
            cell = min(result.mines)
            self._reason = self._explain_deduction(cell, result.reason_for(cell), "mina")
            return Action.flag(*cell)

        if result.safe:
            cell = min(result.safe)
            self._reason = self._explain_deduction(cell, result.reason_for(cell), "segura")
            return Action.reveal(*cell)

        cell = self.random_generator.choice(observation.hidden_cells())
        self._reason = [
            "  [yellow]a KB não prova nada[/yellow]: chute aleatório em "
            f"{_cell_name(cell)}"
        ]
        return Action.reveal(*cell, is_guess=True)

    def choose_hunt_action(self, observation: Observation) -> Action:
        if observation.is_first_move:
            center = (observation.rows // 2, observation.cols // 2)
            self._reason = ["  primeira jogada: abre o centro (sempre segura)"]
            return Action.reveal(*center)

        result = deduce(observation)
        if not result.mines and self.use_dpll:
            result = deduce_with_dpll(observation)

        if result.mines:
            cell = min(result.mines)
            self._reason = self._explain_deduction(cell, result.reason_for(cell), "mina")
            return Action.reveal(*cell)

        candidates = set(observation.hidden_cells()) - result.safe
        if not candidates:
            candidates = set(observation.hidden_cells())
        cell = self.random_generator.choice(sorted(candidates))
        self._reason = [
            "  [yellow]nenhuma mina comprovada[/yellow]: evita abrir células "
            "comprovadamente seguras; escolhe "
            f"{_cell_name(cell)} sem certeza"
        ]
        return Action.reveal(*cell, is_guess=True)

    def explain(self) -> list[str]:
        return self._reason

    @staticmethod
    def _explain_deduction(cell: Cell, deduction: Deduction | None, kind: str) -> list[str]:
        color = "red" if kind == "mina" else "green"
        lines = [f"  [{color}]{kind}[/{color}] por dedução: {_cell_name(cell)}"]
        if deduction is not None and deduction.rule == "dpll":
            name = _cell_name(cell)
            proved, refuted = (f"M({name})", f"¬M({name})") if kind == "mina" else (
                f"¬M({name})",
                f"M({name})",
            )
            lines.append(
                f"    {_RULE_NAMES['dpll']}: KB ∧ {refuted} é insatisfatível ⇒ KB ⊨ {proved}"
            )
            lines.append(f"    KB com as restrições de {len(deduction.source)} números")
        elif deduction is not None:
            rule = _RULE_NAMES.get(deduction.rule, deduction.rule)
            if deduction.source:
                lines.append(f"    {rule} a partir de {_cell_list(deduction.source)}")
            else:
                lines.append(f"    {rule}")
            others = deduction.cells - {cell}
            if others:
                lines.append(f"    também {kind}s: {_cell_list(others)}")
        return lines
