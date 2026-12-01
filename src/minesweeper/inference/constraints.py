"""Constraints of the visible board, shared by the logical and probabilistic inference.

Every opened number on the frontier gives one constraint:

    "among my closed neighbors without a flag there are exactly
     (number - flagged neighbors) mines"

The closed cells without a flag are split in two kinds:

  * frontier cells: neighbors of at least one opened number, so some
    constraint talks about them;
  * interior cells: the others. No number says anything about them; only
    the total number of mines left limits how many of them are mines.

Flags are assumed to be correct. This holds for agents that only flag
deduced mines; a wrong flag (placed by a human) can make the inference wrong.
"""

from __future__ import annotations

from dataclasses import dataclass

from minesweeper.environment import Cell, Observation


@dataclass(frozen=True)
class Constraint:
    """'Exactly `mines` of these `cells` are mines.'

    source is the opened number that created it. It is used only to explain
    the deduction.
    """

    cells: frozenset[Cell]
    mines: int
    source: tuple[Cell, ...]


def build_constraints(observation: Observation) -> list[Constraint]:
    """One constraint per frontier number, without already flagged cells."""
    constraints = []
    for row, col in observation.frontier():
        closed_neighbors = []
        flagged_neighbors = 0
        for neighbor in observation.neighbors(row, col):
            if observation.is_flagged(*neighbor):
                flagged_neighbors += 1
            elif observation.is_hidden(*neighbor):
                closed_neighbors.append(neighbor)
        if not closed_neighbors:
            # Every closed neighbor is flagged: nothing left to deduce here.
            continue
        constraints.append(
            Constraint(
                cells=frozenset(closed_neighbors),
                mines=observation.value(row, col) - flagged_neighbors,
                source=((row, col),),
            )
        )
    return constraints


def split_into_components(constraints: list[Constraint]) -> list[list[Constraint]]:
    """Group constraints that share closed cells (directly or through others).

    Two components have no cell in common, so what one says never changes the
    other and each can be solved on its own. This keeps the search small:
    instead of one problem with all frontier cells, several small ones.
    """
    components: list[tuple[set[Cell], list[Constraint]]] = []
    for constraint in constraints:
        merged_cells = set(constraint.cells)
        merged_constraints = [constraint]
        remaining = []
        for cells, members in components:
            if cells & merged_cells:
                merged_cells |= cells
                merged_constraints.extend(members)
            else:
                remaining.append((cells, members))
        components = remaining + [(merged_cells, merged_constraints)]
    return [members for _, members in components]


def component_cells(component: list[Constraint]) -> list[Cell]:
    """All closed cells mentioned by the constraints of a component, sorted."""
    return sorted(set().union(*(constraint.cells for constraint in component)))
