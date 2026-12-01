"""Propositional logic over the visible board: KB in CNF + DPLL by refutation.

The agent keeps a Knowledge Base (KB) of sentences, adds what it perceives
with TELL and asks what follows from it with ASK. ASK uses proof by
refutation:

    KB ⊨ α   if and only if   KB ∧ ¬α is unsatisfiable

and the satisfiability test is the DPLL algorithm (depth-first search over
partial models with unit propagation).

Symbols: one per closed cell, M(cell) = "there is a mine in this cell".
A literal is the pair (cell, value): (cell, True) is M(cell) and
(cell, False) is ¬M(cell). A clause is a frozenset of literals joined by OR,
and the KB is a list of clauses joined by AND (CNF).

A number means "EXACTLY k of my closed neighbors are mines". In CNF that
becomes two groups of clauses:

  * at least k: among any (n - k + 1) neighbors, at least one is a mine
                -> M(a) ∨ M(b) ∨ ...
  * at most k:  among any (k + 1) neighbors, at least one is NOT a mine
                -> ¬M(a) ∨ ¬M(b) ∨ ...

The clauses are generated directly as sets of literals, which is the
representation DPLL works on, instead of building formulas and converting
them to CNF.

Unlike the local rule (rules.py), this is complete: if the frontier
numbers imply that a cell is safe (or a mine), ASK proves it. The cost is
exponential in the worst case, so the KB is split into independent parts
(groups of numbers that share closed cells) and each part is solved alone.

Limitation: the total number of mines is not in the KB (it would link
every closed cell into one huge sentence).
"""

from __future__ import annotations

from itertools import combinations

from minesweeper.environment import Cell, Observation

from .rules import Constraint, Deduction, DeductionResult, build_constraints

Literal = tuple[Cell, bool]
Clause = frozenset[Literal]
Model = dict[Cell, bool]


def negate(literal: Literal) -> Literal:
    cell, value = literal
    return cell, not value


def constraint_to_clauses(constraint: Constraint) -> list[Clause]:
    """CNF of "exactly `constraint.mines` of `constraint.cells` are mines"."""
    cells = sorted(constraint.cells)
    mines = constraint.mines
    clauses: list[Clause] = []
    # At least `mines`: no group of (n - mines + 1) cells can be all safe.
    for group in combinations(cells, len(cells) - mines + 1):
        clauses.append(frozenset((cell, True) for cell in group))
    # At most `mines`: no group of (mines + 1) cells can be all mines.
    for group in combinations(cells, mines + 1):
        clauses.append(frozenset((cell, False) for cell in group))
    return clauses


# ----- DPLL ----------------------------------------------------------------


def _assign(clauses: list[Clause], literal: Literal) -> list[Clause] | None:
    """Make `literal` true: drop satisfied clauses, cut its negation out of the rest.

    Returns None if some clause becomes empty (contradiction).
    """
    opposite = negate(literal)
    result = []
    for clause in clauses:
        if literal in clause:
            continue
        if opposite in clause:
            clause = clause - {opposite}
            if not clause:
                return None
        result.append(clause)
    return result


def dpll(clauses: list[Clause], model: Model | None = None) -> Model | None:
    """Return a model that satisfies every clause, or None if there is none.

    1. Unit propagation: a clause with one literal forces its value.
    2. If no clause is left, the current partial model satisfies the KB.
    3. Otherwise pick a symbol (from the shortest clause, which tends to
       cause contradictions early) and try it as True, then as False.
    """
    model = dict(model or {})

    # 1. Unit propagation.
    while True:
        unit = next((clause for clause in clauses if len(clause) == 1), None)
        if unit is None:
            break
        (literal,) = unit
        cell, value = literal
        model[cell] = value
        reduced = _assign(clauses, literal)
        if reduced is None:
            return None  # contradiction: this partial model is impossible
        clauses = reduced

    # 2. Everything satisfied.
    if not clauses:
        return model

    # 3. Branch on a symbol.
    cell, _ = next(iter(min(clauses, key=len)))
    for value in (True, False):
        reduced = _assign(clauses, (cell, value))
        if reduced is None:
            continue
        found = dpll(reduced, {**model, cell: value})
        if found is not None:
            return found
    return None


# ----- Knowledge Base ------------------------------------------------------


class KnowledgeBase:
    """KB in CNF with the TELL / ASK interface of a knowledge-based agent."""

    def __init__(self) -> None:
        self.clauses: list[Clause] = []

    def tell(self, constraint: Constraint) -> None:
        """Add the sentence of one number to the KB."""
        self.clauses.extend(constraint_to_clauses(constraint))

    def is_satisfiable_with(self, literal: Literal) -> Model | None:
        """A model of KB ∧ literal, or None if they contradict each other."""
        return dpll(self.clauses + [frozenset({literal})])

    def ask(self, literal: Literal) -> bool:
        """KB ⊨ literal?  Proved by refutation: KB ∧ ¬literal is unsatisfiable."""
        return self.is_satisfiable_with(negate(literal)) is None


# ----- deduction over the whole frontier ----------------------------------


def _split_into_groups(constraints: list[Constraint]) -> list[list[Constraint]]:
    """Group constraints that share closed cells (directly or through others).

    Two groups have no cell in common, so what one says never changes the
    other and each can be solved with a small KB of its own.
    """
    groups: list[tuple[set[Cell], list[Constraint]]] = []
    for constraint in constraints:
        merged_cells = set(constraint.cells)
        merged_constraints = [constraint]
        remaining = []
        for cells, members in groups:
            if cells & merged_cells:
                merged_cells |= cells
                merged_constraints.extend(members)
            else:
                remaining.append((cells, members))
        groups = remaining + [(merged_cells, merged_constraints)]
    return [members for _, members in groups]


def deduce_with_dpll(observation: Observation) -> DeductionResult:
    """Every frontier cell the numbers prove to be safe or a mine.

    For each cell X of a group we need to ASK twice: KB ⊨ ¬M(X)? and
    KB ⊨ M(X)?. To save DPLL calls we reuse the models we find: once one
    model has X as a mine and another has X safe, X is undetermined and
    needs no more questions.
    """
    result = DeductionResult()
    for group in _split_into_groups(build_constraints(observation)):
        knowledge_base = KnowledgeBase()
        for constraint in group:
            knowledge_base.tell(constraint)

        first_model = dpll(knowledge_base.clauses)
        if first_model is None:
            # Only happens if a flag is wrong: the numbers contradict each other.
            continue
        source = tuple(sorted(cell for constraint in group for cell in constraint.source))
        cells = sorted(set().union(*(constraint.cells for constraint in group)))
        seen_values: dict[Cell, set[bool]] = {cell: set() for cell in cells}

        def remember(model: Model) -> None:
            for cell in cells:
                if cell in model:
                    seen_values[cell].add(model[cell])
                else:
                    # DPLL stops as soon as every clause is satisfied, so a cell
                    # left out of the model can take either value.
                    seen_values[cell].update((True, False))

        remember(first_model)

        for cell in cells:
            values = seen_values[cell]
            if len(values) == 2:
                continue  # already seen both ways: undetermined
            (value,) = values
            counter_model = knowledge_base.is_satisfiable_with((cell, not value))
            if counter_model is not None:
                remember(counter_model)
                continue
            # KB ∧ (opposite value) is unsatisfiable, so KB ⊨ (cell, value).
            if value:
                result.mines.add(cell)
            else:
                result.safe.add(cell)
            result.deductions.append(Deduction(frozenset({cell}), value, "dpll", source))
    return result
