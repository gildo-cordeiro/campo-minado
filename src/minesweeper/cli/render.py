"""Draws the board in the terminal with rich.

render_board only builds a rich Text from an Observation, so it can be
tested and reused by other parts of the CLI (for example, to overlay
probabilities later).

Symbols (plain ASCII, so any terminal shows them):

    #  closed cell          F  flag
    .  opened cell with 0   1..8  number of adjacent mines
    *  mine (after the game ends)
    x  wrong flag (after the game ends)

With probabilities on, each closed cell shows P(mine) instead of '#':

    0      certainly safe
    1..99  P(mine) in percent, colored from green (low) to red (high)
    M      certainly a mine
"""

from __future__ import annotations

from collections.abc import Collection

from rich.text import Text

from minesweeper.environment import FLAGGED, HIDDEN, Cell, GameStatus, Observation

from .coords import col_label, row_label

CELL_WIDTH = 3
LABEL_WIDTH = 3
LABEL_STYLE = "bold cyan"

NUMBER_STYLES = {
    1: "bold bright_blue",
    2: "bold green",
    3: "bold red",
    4: "bold blue",
    5: "bold dark_red",
    6: "bold cyan",
    7: "bold magenta",
    8: "bold white",
}


def probability_symbol(probability: float) -> tuple[str, str]:
    """Text and color of a closed cell when probabilities are shown.

    Only exact 0 and 1 are shown as certain; anything else is clamped to
    1..99 so an uncertain cell never looks safe or certain by rounding.
    """
    if probability == 0.0:
        return "0", "bold green"
    if probability == 1.0:
        return "M", "bold red"
    percent = min(max(round(probability * 100), 1), 99)
    if percent < 15:
        style = "green"
    elif percent < 35:
        style = "yellow"
    elif percent < 60:
        style = "dark_orange"
    else:
        style = "red"
    return str(percent), style


def _symbol(
    observation: Observation,
    cell: Cell,
    mines: frozenset[Cell],
    exploded: Cell | None,
    probabilities: dict[Cell, float] | None,
) -> tuple[str, str]:
    """Return (text, style) for one cell."""
    value = observation.value(*cell)
    is_mine = cell in mines

    if cell == exploded:
        return "*", "bold white on red"
    if value == FLAGGED:
        if observation.is_over and mines and not is_mine:
            return "x", "bold yellow"
        return "F", "bold magenta"
    if value == HIDDEN:
        if observation.is_over and is_mine:
            if observation.status is GameStatus.WON:
                return "F", "bold green"
            return "*", "red"
        if probabilities is not None and cell in probabilities:
            return probability_symbol(probabilities[cell])
        return "#", "dim"
    if value == 0:
        return ".", "dim"
    return str(value), NUMBER_STYLES[value]


def render_board(
    observation: Observation,
    *,
    mines: Collection[Cell] = (),
    exploded: Cell | None = None,
    highlight: Cell | None = None,
    probabilities: dict[Cell, float] | None = None,
) -> Text:
    """Build the board with column letters and row numbers (chess style: C4).

    mines and exploded are only given when the game is over, to show where
    the mines were. highlight marks a cell with brackets (the cell the last
    move acted on). probabilities, if given, replaces '#' on closed cells
    with their P(mine).
    """
    mine_set = frozenset(mines)
    text = Text()

    text.append(" " * LABEL_WIDTH)
    for col in range(observation.cols):
        text.append(f"{col_label(col):^{CELL_WIDTH}}", style=LABEL_STYLE)
    text.append("\n")

    for row in range(observation.rows):
        text.append(f"{row_label(row):>{LABEL_WIDTH - 1}} ", style=LABEL_STYLE)
        for col in range(observation.cols):
            symbol, style = _symbol(observation, (row, col), mine_set, exploded, probabilities)
            if (row, col) == highlight and len(symbol) == 1:
                text.append(f"[{symbol}]", style=f"{style} reverse")
            elif (row, col) == highlight:
                text.append(f"{symbol:^{CELL_WIDTH}}", style=f"{style} reverse")
            else:
                text.append(f"{symbol:^{CELL_WIDTH}}", style=style)
        text.append("\n")

    text.rstrip()
    return text


def status_line(observation: Observation) -> Text:
    """Remaining mines (mines minus flags) and number of moves."""
    return Text(
        f"Minas restantes: {observation.mines_left}  |  Jogadas: {observation.moves}",
        style="bold",
    )
