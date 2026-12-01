"""P(mine | evidence) for every closed cell, by counting possible worlds.

A possible world is one complete placement of the mines left on the closed
cells without a flag. Before looking at the numbers every placement is
equally likely, so a probability is a ratio of counts. The opened numbers
are the evidence: conditioning on them means throwing away every world
that contradicts some number,

    P(mine at X | numbers) = P(mine at X ∧ numbers) / P(numbers)
                           = worlds consistent with the numbers with a mine at X
                             / worlds consistent with the numbers

Counting the worlds one by one is impossible (C(81, 10) is about 1.9e12
already on the easy board), so the count is split in two:

  1. Frontier cells (neighbors of some number): backtracking enumerates
     every mine/safe assignment that satisfies all the numbers. Each
     assignment is kept grouped by how many mines it uses.
  2. Interior cells (no number touches them): they are all alike, so an
     assignment of the frontier that uses k mines extends to
     C(interior, mines_left - k) worlds, one for each way of placing the
     remaining mines in the interior. That is the weight of the assignment.

Then:

  * P(frontier cell) = weight of the assignments where it is a mine / total weight;
  * P(interior cell) = expected number of mines in the interior / interior size.

The frontier is split into independent components (constraints.py) and
each one is enumerated alone. Components only interact through the total
number of mines, which is handled when the counts are combined, so the
search never has to try the cells of two components together.

All counts are exact Python integers; they only become floats at the end.
A node limit protects against a component too large to enumerate: past it
the counts found so far are used and the result is marked as not exact.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from math import comb

from minesweeper.environment import Cell, Observation

from .constraints import Constraint, build_constraints, component_cells, split_into_components

# Search nodes allowed per component before the enumeration stops early.
DEFAULT_NODE_LIMIT = 200_000

# Polynomial of counts: number of mines -> number of assignments (or worlds).
Counts = dict[int, int]


@dataclass
class ProbabilityResult:
    """Probabilities of the current board and metrics of how they were computed."""

    probabilities: dict[Cell, float]
    frontier_cells: list[Cell] = field(default_factory=list)
    interior_cells: list[Cell] = field(default_factory=list)
    components: int = 0
    largest_component: int = 0  # number of cells of the biggest component
    nodes_explored: int = 0  # backtracking nodes over all components
    consistent_assignments: int = 0  # frontier assignments that satisfy every number
    consistent_worlds: int = 0  # complete mine placements consistent with the numbers
    exact: bool = True  # False if some component hit the node limit

    @property
    def safe_cells(self) -> list[Cell]:
        """Cells with P(mine) = 0: certainly safe."""
        return sorted(cell for cell, probability in self.probabilities.items() if probability == 0.0)

    @property
    def mine_cells(self) -> list[Cell]:
        """Cells with P(mine) = 1: certainly mines."""
        return sorted(cell for cell, probability in self.probabilities.items() if probability == 1.0)

    @property
    def expected_mines(self) -> float:
        """Sum of all probabilities: should match the mines left."""
        return sum(self.probabilities.values())


class _NodeLimitReached(Exception):
    """Raised inside the backtracking when a component uses all its nodes."""


@dataclass
class _ComponentCounts:
    """What the backtracking found for one component.

    assignments[k]       = number of consistent assignments with k mines;
    mines_at[k][i]       = how many of those have a mine at cells[i].
    """

    cells: list[Cell]
    assignments: Counts
    mines_at: dict[int, list[int]]
    nodes: int
    exact: bool


def _search_order(component: list[Constraint], cells: list[Cell]) -> list[Cell]:
    """Order the cells so that each one shares a number with the previous ones.

    Assigning neighbors one after the other closes constraints early, so a
    contradiction is found near the top of the search tree instead of deep
    in it (much less work wasted).
    """
    neighbors: dict[Cell, set[Cell]] = defaultdict(set)
    for constraint in component:
        for cell in constraint.cells:
            neighbors[cell] |= constraint.cells - {cell}
    order: list[Cell] = []
    visited: set[Cell] = set()
    for start in cells:
        if start in visited:
            continue
        queue = [start]
        visited.add(start)
        while queue:
            cell = queue.pop(0)
            order.append(cell)
            for neighbor in sorted(neighbors[cell]):
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)
    return order


def _enumerate_component(component: list[Constraint], max_mines: int, node_limit: int) -> _ComponentCounts:
    """Backtracking over the cells of one component.

    Each cell is tried as safe and then as a mine. After each choice every
    constraint of the cell is checked:

      * too many mines:  mines already placed > mines it needs;
      * too few mines:   mines placed + cells still open < mines it needs.

    If either happens the branch is cut (no assignment below it can satisfy
    the number). A full assignment that survives is counted.
    """
    cells = _search_order(component, component_cells(component))
    index_of = {cell: index for index, cell in enumerate(cells)}
    needed = [constraint.mines for constraint in component]
    placed = [0] * len(component)  # mines placed so far in each constraint
    still_open = [len(constraint.cells) for constraint in component]  # cells not yet decided
    constraints_of_cell: list[list[int]] = [[] for _ in cells]
    for constraint_index, constraint in enumerate(component):
        for cell in constraint.cells:
            constraints_of_cell[index_of[cell]].append(constraint_index)

    is_mine = [False] * len(cells)
    assignments: Counts = defaultdict(int)
    mines_at: dict[int, list[int]] = {}
    nodes = 0

    def place(index: int, mines_used: int) -> None:
        nonlocal nodes
        nodes += 1
        if nodes > node_limit:
            raise _NodeLimitReached

        if index == len(cells):
            assignments[mines_used] += 1
            counts = mines_at.setdefault(mines_used, [0] * len(cells))
            for cell_index, mine in enumerate(is_mine):
                if mine:
                    counts[cell_index] += 1
            return

        for mine in (False, True):
            if mine and mines_used + 1 > max_mines:
                continue  # more mines than there are left on the board
            consistent = True
            for constraint_index in constraints_of_cell[index]:
                still_open[constraint_index] -= 1
                placed[constraint_index] += mine
                if (
                    placed[constraint_index] > needed[constraint_index]
                    or placed[constraint_index] + still_open[constraint_index] < needed[constraint_index]
                ):
                    consistent = False
            if consistent:
                is_mine[index] = mine
                place(index + 1, mines_used + mine)
                is_mine[index] = False
            # Undo the choice before trying the next value.
            for constraint_index in constraints_of_cell[index]:
                still_open[constraint_index] += 1
                placed[constraint_index] -= mine

    exact = True
    try:
        place(0, 0)
    except _NodeLimitReached:
        exact = False
    return _ComponentCounts(cells, dict(assignments), mines_at, min(nodes, node_limit), exact)


def _multiply(first: Counts, second: Counts) -> Counts:
    """Combine two independent groups: mines add up, counts multiply."""
    result: Counts = defaultdict(int)
    for mines_first, count_first in first.items():
        for mines_second, count_second in second.items():
            result[mines_first + mines_second] += count_first * count_second
    return dict(result)


def _interior_ways(interior_size: int, mines_in_interior: int) -> int:
    """Ways to place the remaining mines in the interior: C(interior, mines)."""
    if mines_in_interior < 0 or mines_in_interior > interior_size:
        return 0
    return comb(interior_size, mines_in_interior)


def compute_probabilities(observation: Observation, node_limit: int = DEFAULT_NODE_LIMIT) -> ProbabilityResult:
    """P(mine) for every closed cell without a flag, plus metrics."""
    hidden = observation.hidden_cells()
    if not hidden:
        return ProbabilityResult(probabilities={})
    mines_left = observation.mines_left

    components = split_into_components(build_constraints(observation))
    frontier = sorted({cell for component in components for cell in component_cells(component)})
    frontier_set = set(frontier)
    interior = [cell for cell in hidden if cell not in frontier_set]

    # 1. Enumerate each component of the frontier.
    found = [_enumerate_component(component, mines_left, node_limit) for component in components]

    # 2. Combine. For component i, "others" counts the assignments of all the
    #    other components together, by total number of mines.
    others_of: list[Counts] = []
    for index in range(len(found)):
        others: Counts = {0: 1}
        for other_index, other in enumerate(found):
            if other_index != index:
                others = _multiply(others, other.assignments)
        others_of.append(others)

    everything: Counts = {0: 1}
    for counts in found:
        everything = _multiply(everything, counts.assignments)

    # Total weight = number of worlds consistent with every number.
    total_worlds = sum(
        count * _interior_ways(len(interior), mines_left - frontier_mines)
        for frontier_mines, count in everything.items()
    )

    probabilities: dict[Cell, float] = {}
    if total_worlds == 0:
        # The numbers contradict each other (only with a wrong flag): fall
        # back to the same chance for every closed cell.
        uniform = mines_left / len(hidden) if hidden else 0.0
        probabilities = {cell: min(max(uniform, 0.0), 1.0) for cell in hidden}
    else:
        # Frontier cells.
        for counts, others in zip(found, others_of):
            mine_weight = [0] * len(counts.cells)
            for component_mines, mines_at in counts.mines_at.items():
                # Worlds in which this component uses `component_mines` mines,
                # counting the other components and the interior.
                weight = sum(
                    count * _interior_ways(len(interior), mines_left - component_mines - other_mines)
                    for other_mines, count in others.items()
                )
                for cell_index, mine_count in enumerate(mines_at):
                    mine_weight[cell_index] += mine_count * weight
            for cell, weight in zip(counts.cells, mine_weight):
                probabilities[cell] = weight / total_worlds

        # Interior cells: expected mines left for the interior, shared equally.
        if interior:
            expected_interior_mines = sum(
                count
                * _interior_ways(len(interior), mines_left - frontier_mines)
                * (mines_left - frontier_mines)
                for frontier_mines, count in everything.items()
            ) / total_worlds
            for cell in interior:
                probabilities[cell] = expected_interior_mines / len(interior)

    return ProbabilityResult(
        probabilities=probabilities,
        frontier_cells=frontier,
        interior_cells=interior,
        components=len(found),
        largest_component=max((len(counts.cells) for counts in found), default=0),
        nodes_explored=sum(counts.nodes for counts in found),
        consistent_assignments=sum(sum(counts.assignments.values()) for counts in found),
        consistent_worlds=total_worlds,
        exact=all(counts.exact for counts in found),
    )


def mine_probabilities(observation: Observation) -> dict[Cell, float]:
    """Shortcut: only the {cell: P(mine)} dictionary."""
    return compute_probabilities(observation).probabilities
