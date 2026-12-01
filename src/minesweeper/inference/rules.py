"""The fast local rule (forward chaining) over the constraints of the board.

The constraints come from constraints.py. The local rule looks at one
constraint at a time:

  * safe: the constraint needs 0 mines, so all its cells are safe;
  * mine: the constraint needs as many mines as it has cells, so all its
          cells are mines.

It works as forward chaining: each rule is applied directly to the known
facts. It is fast and sound, but not complete: deductions that need several
numbers together are left to the DPLL in propositional.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from minesweeper.environment import Cell, Observation

from .constraints import build_constraints


@dataclass(frozen=True)
class Deduction:
    """One certain conclusion: `cells` are all safe (or all mines).

    rule is a short name of the method used ("local" or "dpll"), source the
    opened numbers that justify it.
    """

    cells: frozenset[Cell]
    is_mine: bool
    rule: str
    source: tuple[Cell, ...]


@dataclass
class DeductionResult:
    """Everything that could be proved about the current board."""

    safe: set[Cell] = field(default_factory=set)
    mines: set[Cell] = field(default_factory=set)
    deductions: list[Deduction] = field(default_factory=list)

    @property
    def found_anything(self) -> bool:
        return bool(self.safe or self.mines)

    def reason_for(self, cell: Cell) -> Deduction | None:
        """First deduction that proved this cell (to explain the move)."""
        for deduction in self.deductions:
            if cell in deduction.cells:
                return deduction
        return None


def deduce(observation: Observation) -> DeductionResult:
    """Apply the local rule to every frontier number."""
    result = DeductionResult()
    for constraint in build_constraints(observation):
        if constraint.mines == 0:
            # Number already satisfied by its flags: the other neighbors are safe.
            new_cells = constraint.cells - result.safe
            if new_cells:
                result.safe |= new_cells
                result.deductions.append(
                    Deduction(frozenset(new_cells), False, "local", constraint.source)
                )
        elif constraint.mines == len(constraint.cells):
            # As many mines left as closed neighbors: all of them are mines.
            new_cells = constraint.cells - result.mines
            if new_cells:
                result.mines |= new_cells
                result.deductions.append(
                    Deduction(frozenset(new_cells), True, "local", constraint.source)
                )
    return result
