"""Terminal interface: `python -m minesweeper`.

One class holds the screen, the turns and the score, and the screen is
updated in place every turn:

    ┌────────────── title (mode) / level ──────────────┐
    ├── board ──────────────┐ ┌── move/reasoning log ──┤
    │                       │ │                        │
    ├───────────────────── legend + score ─────────────┤
    message

Modes:

* human: the player types the cell name (C4 opens, !C4 flags);
* agent: an agent from the registry plays and each move is drawn.
* versus: the player and agent replay the same board;
* hunt: the player and agent find mines on one shared board.

Settings not given on the command line are asked interactively. The other
files of the package: render.py draws the board, commands.py and coords.py
read what the player types, registry.py finds the agents.
"""

from __future__ import annotations

import argparse
import random
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass

from rich.align import Align
from rich.console import Console, Group, RenderableType
from rich.control import Control
from rich.live import Live
from rich.panel import Panel
from rich.prompt import Confirm as RichConfirm
from rich.prompt import InvalidResponse, Prompt
from rich.table import Table
from rich.text import Text

from minesweeper.agents import (
    Action,
    ActionType,
    Agent,
    AgentStuckError,
    GameResult,
    play_game,
)
from minesweeper.environment import (
    DIFFICULTIES,
    Cell,
    Game,
    GameStatus,
    InvalidMoveError,
    MoveResult,
    Observation,
    get_config,
)

from minesweeper.inference.probability import compute_probabilities

from .commands import HELP_TEXT, Command, CommandError, CommandKind, parse_command
from .coords import cell_label, col_label
from .registry import discover_agents
from .render import CELL_WIDTH, LABEL_WIDTH, render_board, status_line

try:
    # Gives input() line editing and history (arrow keys). Not on Windows.
    import readline
except ImportError:
    readline = None
else:
    # Only moves go to the history (see read_move), not the s/n answers.
    readline.set_auto_history(False)

TITLE_STYLE = "bold cyan"
LOG_MIN_LINES = 5  # the log is never shorter than this, even in a small terminal
DEFAULT_DELAY = 0.4
ERASE_BELOW_CURSOR = "\x1b[0J"  # ANSI: erase from the cursor to the end of the screen

MOVE_PROMPT = (
    f"[{TITLE_STYLE}]Sua jogada[/{TITLE_STYLE}] — célula para abrir (ex.: C4), !C4 bandeira, "
    "p dica, < > rolar log, l log inteiro, ? ajuda, q sair: "
)
HUNT_MOVE_PROMPT = (
    f"[{TITLE_STYLE}]Sua jogada[/{TITLE_STYLE}] — célula para abrir (ex.: C4), "
    "p dica, < > rolar log, l log inteiro, ? ajuda, q sair: "
)
HUNT_HELP_TEXT = """\
Digite a célula pelo nome para abri-la: C4
  p      mostrar ou esconder as probabilidades (dica)
  < >    rolar o log para cima ou para baixo
  l      abrir o log inteiro para ler e copiar (setas rolam, q volta)
  ?      mostrar esta ajuda
  q      sair da partida
Uma mina encontrada vale 1 ponto e dá outra jogada; uma célula segura passa a vez."""
STEP_PROMPT = "[dim]Enter: próxima jogada  ·  < >: rolar log  ·  l: log inteiro  ·  q: sair[/dim] "
PLAY_AGAIN_PROMPT = (
    "Jogar novamente? [prompt.choices][s/n][/prompt.choices] "
    "[prompt.default](s)[/prompt.default] [dim]· < >: rolar log · l: log inteiro[/dim]: "
)
_ANSI_CODE = re.compile(r"(\x1b\[[0-9;]*m)")

LEGEND = (
    "[dim]#[/dim]:fechada  [dim].[/dim]:vazia  [bold bright_blue]1[/bold bright_blue]-8:minas vizinhas  "
    "[bold magenta]F[/bold magenta]:bandeira  [red]*[/red]:mina  "
    "[bold yellow]x[/bold yellow]:bandeira errada  [reverse][ ][/reverse]:última jogada"
)
PROBABILITY_LEGEND = (
    "Probabilidades: [bold green]0[/bold green]:segura  "
    "[green]1[/green]-[red]99[/red]:P(mina) em %  [bold red]M[/bold red]:mina certa"
)

# Below this width the board and the log side by side do not fit, so the log
# goes under the board.
LOG_MIN_WIDTH = 40
BOARD_MIN_WIDTH = 50  # room for the board panel title and subtitle

DIFFICULTY_LABELS = {
    name: f"{config.rows}x{config.cols}, {config.mines} minas" for name, config in DIFFICULTIES.items()
}


def discard_pending_input() -> None:
    """Throw away keys typed while nobody was reading (e.g. Enter pressed while
    the agent played), so they do not answer the next question by themselves.
    """
    if not sys.stdin.isatty():
        return
    try:
        import termios
    except ImportError:  # Windows
        return
    termios.tcflush(sys.stdin, termios.TCIFLUSH)


def read_move(console: Console, prompt_text: str = MOVE_PROMPT) -> str:
    """Ask for a move with history: the up and down arrows bring back earlier moves.

    The prompt goes to input() itself (not printed before it, as rich does),
    so readline knows its length and does not erase it when going through
    the history. Color codes are wrapped in \\x01 and \\x02 so readline does
    not count them as visible characters.
    """
    with console.capture() as capture:
        console.print(prompt_text, end="")
    prompt = capture.get()
    if readline is not None and sys.stdin.isatty():
        prompt = _ANSI_CODE.sub("\x01\\1\x02", prompt)
    line = input(prompt)
    if readline is not None and line.strip():
        readline.add_history(line.strip())
    return line


class Confirm(RichConfirm):
    """rich's Confirm in Portuguese (s/n)."""

    choices = ["s", "n"]
    validate_error_message = "[prompt.invalid]Digite s ou n"

    def process_response(self, value: str) -> bool:
        value = value.strip().lower()
        if value not in self.choices:
            raise InvalidResponse(self.validate_error_message)
        return value == "s"


class ChoicePrompt(Prompt):
    """rich's Prompt with the invalid-choice message in Portuguese."""

    illegal_choice_message = "[prompt.invalid.choice]Opção inválida: digite o número ou o nome"


# --- Configuration ---


@dataclass
class Settings:
    """CLI settings; agent_name is set for modes that use an agent."""

    mode: str
    difficulty: str
    agent_name: str | None = None
    show_probabilities: bool = False
    step_by_step: bool = False  # agent mode: wait for Enter between moves

    @property
    def level_label(self) -> str:
        return f"Nível {self.difficulty}: {DIFFICULTY_LABELS[self.difficulty]}"


def ask_choice(console: Console, question: str, options: dict[str, str]) -> str:
    """Show the options numbered from 1 and return the chosen key.

    options maps each value to its description (may be empty). The player
    can type the number or the value itself; Enter picks the first option.
    """
    values = list(options)
    console.print(f"[{TITLE_STYLE}]{question}[/{TITLE_STYLE}]")
    for number, value in enumerate(values, start=1):
        description = f" [dim]— {options[value]}[/dim]" if options[value] else ""
        console.print(f"  [bold]{number}[/bold]) {value}{description}")
    numbers = [str(number) for number in range(1, len(values) + 1)]
    answer = ChoicePrompt.ask(
        "Escolha",
        choices=numbers + values,
        show_choices=False,
        default="1",
        console=console,
    )
    return values[int(answer) - 1] if answer in numbers else answer


def ask_settings(
    console: Console,
    agents: dict[str, type[Agent]],
    mode: str | None = None,
    difficulty: str | None = None,
    agent_name: str | None = None,
    show_probabilities: bool | None = None,
    step_by_step: bool | None = None,
    delay: float = 0.0,
) -> Settings:
    """Ask only the settings that were not given."""
    if mode is None:
        if agents:
            mode = ask_choice(
                console,
                "Modo",
                {
                    "human": "você joga",
                    "agent": "um agente joga",
                    "versus": "você contra um agente (mesmo tabuleiro)",
                    "hunt": "você e um agente caçam minas no mesmo tabuleiro",
                },
            )
        else:
            console.print("[dim]Nenhum agente implementado ainda: modo human.[/dim]")
            mode = "human"

    if mode in ("agent", "versus", "hunt") and agent_name is None:
        agent_name = ask_choice(console, "Agente", {name: "" for name in agents})

    if difficulty is None:
        difficulty = ask_choice(console, "Dificuldade", DIFFICULTY_LABELS)

    if show_probabilities is None:
        description = "P(mina) de cada célula fechada sobre o tabuleiro"
        if mode in ("human", "versus", "hunt"):
            description += " (dá para ligar e desligar no jogo com p)"
        answer = ask_choice(console, "Probabilidades", {"não": "tabuleiro normal", "sim": description})
        show_probabilities = answer == "sim"

    if mode == "agent" and step_by_step is None:
        answer = ask_choice(
            console,
            "Ritmo do agente",
            {"automático": f"uma jogada a cada {delay:g} s", "passo a passo": "avança com Enter"},
        )
        step_by_step = answer == "passo a passo"

    return Settings(
        mode,
        difficulty,
        agent_name if mode in ("agent", "versus", "hunt") else None,
        show_probabilities,
        bool(step_by_step) and mode == "agent",
    )


# --- Interface ---


class MinesweeperCLI:
    """Full-screen terminal interface, updated in place every turn."""

    def __init__(
        self,
        settings: Settings,
        agents: dict[str, type[Agent]],
        seed: int | None = None,
        delay: float = DEFAULT_DELAY,
        console: Console | None = None,
    ) -> None:
        self.console = console or Console()
        self.agents = agents
        self.delay = delay
        self.next_seed = seed
        self.wins = 0
        self.losses = 0
        self.versus_human_wins = 0
        self.versus_agent_wins = 0
        self.versus_draws = 0
        self.live: Live | None = None  # set while an agent game is on screen
        self.shown_message = ""  # message of the screen on display, to draw it again
        self.configure(settings)

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        self.show_probabilities = settings.show_probabilities
        self.config = get_config(settings.difficulty)
        self.agent: Agent | None = None
        if settings.mode in ("agent", "versus", "hunt"):
            assert settings.agent_name is not None
            self.agent = self.agents[settings.agent_name]()

    def reset(self) -> None:
        seed = self.next_seed if self.next_seed is not None else random.randrange(2**31)
        self.next_seed = None  # only the first game uses the --seed given
        self.game = Game(
            self.config, seed=seed, hunt_mode=self.settings.mode == "hunt"
        )
        self._probabilities: tuple[int, dict[Cell, float]] | None = None
        self.log: list[str] = []
        # How many screen lines the log panel is scrolled up from the end.
        # 0 follows the end, so every new move shows up.
        self.log_offset = 0
        self.log_page = LOG_MIN_LINES  # height of the log panel last drawn
        self.highlight: Cell | None = None
        self.message = ""
        self.human_guesses = 0
        self.first_reveal: Cell | None = None

    @property
    def player_label(self) -> str:
        if self.settings.mode == "hunt":
            assert self.agent is not None
            player = (
                "sua vez"
                if self.game.current_player == "human"
                else f"vez de {self.agent.name}"
            )
            return f"Caça às minas: {player}"
        if self.settings.mode == "versus":
            return f"Versus: sua vez contra {self.agent.name}"
        return "Humano" if self.agent is None else f"Agente {self.agent.name}"

    # --- Rendering ---

    def render_board_panel(self) -> Panel:
        """The board, with the mines shown once the game is over."""
        game = self.game
        observation = game.observe()
        mines = game.mine_positions() if game.is_over else frozenset()
        board = render_board(
            observation,
            mines=mines,
            exploded=game.exploded_cell,
            highlight=self.highlight,
            probabilities=self.current_probabilities(),
        )
        return Panel(
            Align.center(board),
            title=f"Tabuleiro (seed {game.seed})",
            subtitle=status_line(observation).plain,
        )

    def current_probabilities(self) -> dict[Cell, float] | None:
        """P(mine) of the closed cells of the board on screen, if they are shown.

        Computed at most once per board state (the move counter changes with
        every move that changes the board).
        """
        if not self.show_probabilities or self.game.is_over:
            return None
        moves = self.game.moves
        if self._probabilities is None or self._probabilities[0] != moves:
            self._probabilities = (moves, compute_probabilities(self.game.observe()).probabilities)
        return self._probabilities[1]

    def render_log(self, width: int, visible_lines: int) -> Panel:
        """Part of the log, `visible_lines` tall, with a scroll bar when it does not fit.

        width is the width of the whole panel. Long entries wrap, so the log
        is first split into screen lines. Without scrolling the last lines
        are shown; log_offset moves the window up (commands < and >). The
        thumb (┃) of the bar on the right shows which part of the whole log
        is on screen.
        """
        title = (
            "Log de Jogadas"
            if self.agent is None or self.settings.mode in ("versus", "hunt")
            else "Log de Raciocínio do Agente"
        )
        text_width = max(width - 4 - 2, 10)  # borders and padding, then the bar and a gap
        entries = self.log or ["[dim]Aguardando a primeira jogada...[/dim]"]
        lines: list[Text] = []
        for entry in entries:
            lines.extend(Text.from_markup(entry).wrap(self.console, text_width))

        total = len(lines)
        self.log_page = visible_lines
        # The offset can not go past the first line of the log.
        self.log_offset = min(self.log_offset, max(total - visible_lines, 0))
        start = max(total - visible_lines - self.log_offset, 0)
        shown = lines[start : start + visible_lines]
        shown += [Text("")] * (visible_lines - len(shown))  # keep the panel height fixed

        subtitle = None
        bar = Text("\n".join(" " for _ in shown))
        if total > visible_lines:
            thumb_size = max(1, round(visible_lines * visible_lines / total))
            thumb_start = min(round(start * visible_lines / total), visible_lines - thumb_size)
            bar = Text(
                "\n".join(
                    "┃" if thumb_start <= row < thumb_start + thumb_size else "│"
                    for row in range(visible_lines)
                ),
                style="dim",
            )
            subtitle = f"linhas {start + 1}–{start + len(shown)} de {total}"
            if self.log_offset:
                subtitle += " · > desce"

        body = Table.grid(expand=True, padding=(0, 1, 0, 0))
        body.add_column(ratio=1, no_wrap=True, overflow="crop")
        body.add_column(width=1)
        body.add_row(Text("\n").join(shown), bar)
        return Panel(body, title=title, subtitle=subtitle)

    def render_legend(self) -> Panel:
        if self.settings.mode == "hunt":
            assert self.agent is not None
            scores = self.game.scores
            lines = [
                LEGEND,
                f"Placar: você {scores['human']} × {self.agent.name} {scores['agent']}",
                f"Minas encontradas: {self.game.found_mines}/{self.config.mines}",
                "Mina: +1 ponto e continua; célula segura: passa a vez.",
            ]
            if self.show_probabilities:
                lines.insert(1, PROBABILITY_LEGEND)
            return Panel(
                Text.from_markup("\n".join(lines), justify="center"), title="Placar"
            )
        if self.settings.mode == "versus":
            score = (
                f"Placar da sessão: você {self.versus_human_wins} × "
                f"{self.agent.name} {self.versus_agent_wins} (empates: {self.versus_draws})"
            )
            lines = [LEGEND, PROBABILITY_LEGEND, score] if self.show_probabilities else [LEGEND, score]
            return Panel(
                Text.from_markup("\n".join(lines), justify="center"), title="Legenda"
            )
        who = "Suas partidas" if self.agent is None else f"Partidas do agente {self.agent.name}"
        wins = f"{self.wins} {'vitória' if self.wins == 1 else 'vitórias'}"
        losses = f"{self.losses} {'derrota' if self.losses == 1 else 'derrotas'}"
        score = f"{who} nesta sessão: {wins}, {losses}"
        lines = [LEGEND, PROBABILITY_LEGEND, score] if self.show_probabilities else [LEGEND, score]
        return Panel(Text.from_markup("\n".join(lines), justify="center"), title="Legenda")

    def _height(self, renderable: RenderableType) -> int:
        """Number of terminal lines a renderable takes at the full width."""
        return len(self.console.render_lines(renderable, self.console.options, pad=False))

    def render_main(self, free_lines: int) -> RenderableType:
        """Board on the left and log on the right, or stacked if the terminal is narrow.

        free_lines is how many terminal lines are left for this part. The log
        uses all of them (at least as tall as the board), so a taller terminal
        shows more of the log.
        """
        board_panel = self.render_board_panel()
        board_height = self._height(board_panel)
        board_width = max(LABEL_WIDTH + CELL_WIDTH * self.config.cols + 4, BOARD_MIN_WIDTH)

        if self.console.width < board_width + LOG_MIN_WIDTH:
            log_lines = max(free_lines - board_height - 2, LOG_MIN_LINES)
            return Group(board_panel, self.render_log(self.console.width, log_lines))

        log_lines = max(free_lines - 2, board_height - 2, LOG_MIN_LINES)
        log_width = self.console.width - board_width - 1  # minus the gap between the columns
        grid = Table.grid(expand=True, padding=(0, 1))
        grid.add_column(min_width=board_width)
        grid.add_column(ratio=1)
        grid.add_row(board_panel, self.render_log(log_width, log_lines))
        return grid

    def screen(self) -> RenderableType:
        """Everything shown on the screen: header, board and log, legend and message."""
        header = header_panel(self.player_label, self.settings.level_label)
        legend = self.render_legend()
        # One line for the message, one for the prompt and one spare, so the
        # screen never touches the last terminal line (that would scroll it).
        free_lines = self.console.height - self._height(header) - self._height(legend) - 3
        parts: list[RenderableType] = [header, self.render_main(free_lines), legend]
        if self.message:
            parts.append(Align.center(Text.from_markup(self.message)))
        return Group(*parts)

    def render(self) -> None:
        """Update the screen in place, without clearing it first (no flicker).

        In agent mode a rich Live owns the screen and only gets the new
        content. In human mode the screen has to stay still while input()
        waits, so the same idea is done by hand: move the cursor to the top,
        draw over the previous screen and erase what is left below it (the
        old prompt, errors or help).
        """
        if self.live is not None:
            self.live.update(self.screen(), refresh=True)
        elif self.console.is_terminal:
            self.console.control(Control.home())
            self.console.print(self.screen())
            self.console.file.write(ERASE_BELOW_CURSOR)
            self.console.file.flush()
        else:
            self.console.print(self.screen())
        self.shown_message = self.message
        self.message = ""

    def redraw(self) -> None:
        """Draw the same screen again (after scrolling the log, for example),
        keeping the message that was on it.
        """
        self.message = self.shown_message
        self.render()

    # --- Log scrolling ---

    def handle_log_command(self, kind: CommandKind) -> bool:
        """Scroll the log or open it whole. False if kind is not a log command."""
        step = max(self.log_page // 2, 1)  # half a panel, so some lines stay as context
        if kind is CommandKind.LOG_UP:
            self.log_offset += step  # render_log stops it at the first line
        elif kind is CommandKind.LOG_DOWN:
            self.log_offset = max(self.log_offset - step, 0)
        elif kind is CommandKind.LOG_VIEW:
            self.show_full_log()
        else:
            return False
        self.redraw()
        return True

    def show_full_log(self) -> None:
        """Open the whole log in a pager (less), which scrolls with the arrows
        and Page Up/Down; q goes back to the game. The mouse stays with the
        terminal, so the text can be selected and copied.
        """
        with self.console.capture() as capture:
            for entry in self.log or ["[dim]O log está vazio.[/dim]"]:
                self.console.print(entry)
        text = capture.get()
        if shutil.which("less") and sys.stdout.isatty():
            # -R keeps the colors and +G starts at the end. No --mouse: it would
            # take the mouse from the terminal and block selecting text.
            subprocess.run(["less", "-R", "+G"], input=text, text=True)
        else:
            with self.console.pager(styles=True):
                self.console.print(text)

    # --- Human turns ---

    def ask_command(self) -> Command:
        """Read lines until a reveal or flag command arrives.

        Typing errors and the help are shown right below the prompt, without
        redrawing the screen. 'q' raises KeyboardInterrupt to end the session.
        """
        while True:
            prompt = HUNT_MOVE_PROMPT if self.settings.mode == "hunt" else MOVE_PROMPT
            line = read_move(self.console, prompt)
            try:
                command = parse_command(line)
            except CommandError as error:
                self.console.print(f"[red]{error}[/red]")
                continue
            if command.kind is CommandKind.QUIT:
                raise KeyboardInterrupt
            if command.kind is CommandKind.HELP:
                help_text = HUNT_HELP_TEXT if self.settings.mode == "hunt" else HELP_TEXT
                self.console.print(Panel(help_text, title="Ajuda", expand=False))
                continue
            if command.kind is CommandKind.PROBABILITIES:
                self.show_probabilities = not self.show_probabilities
                self.redraw()
                continue
            if self.handle_log_command(command.kind):
                continue
            return command

    def human_turn(self) -> None:
        while True:
            command = self.ask_command()
            result = apply_command(self.game, command)
            if isinstance(result, MoveResult):
                break
            self.console.print(f"[red]{result}[/red]")

        self.log_offset = 0  # back to the end, where the new move goes
        self.highlight = result.cell
        if command.kind is CommandKind.REVEAL and result.changed:
            if self.first_reveal is None:
                self.first_reveal = result.cell
            if self.settings.mode == "versus" and Confirm.ask(
                "Essa abertura foi um chute?", default=False, console=self.console
            ):
                self.human_guesses += 1
        self.log.append(move_header(self.game.moves, command_to_action(command), result))
        if len(result.revealed) > 1:
            self.log.append(f"  abriu {len(result.revealed)} células")
        if self.settings.mode == "hunt":
            if result.hit_mine:
                self.log.append(
                    "[bold green]Você encontra uma mina: +1 ponto e joga de novo.[/bold green]"
                )
            else:
                self.log.append(f"[dim]Célula segura: agora joga {self.agent.name}.[/dim]")

    # --- Agent turns ---

    def on_agent_step(self, _observation: Observation, action: Action, result: MoveResult) -> None:
        assert self.agent is not None
        self.log_offset = 0
        self.log.append(move_header(self.game.moves, action, result, by_agent=True))
        self.log.extend(self.agent.explain())
        self.highlight = action.cell
        if not self.game.is_over:
            self.render()
            self.wait_next_move()

    def hunt_agent_turn(self) -> None:
        assert self.agent is not None
        observation = self.game.observe()
        action = self.agent.choose_hunt_action(observation)
        if action.type is not ActionType.REVEAL:
            raise RuntimeError(
                f"agent '{self.agent.name}' returned a non-reveal hunt action"
            )
        result = self.game.reveal(action.row, action.col)
        self.log_offset = 0
        self.log.append(move_header(self.game.moves, action, result, by_agent=True))
        self.log.extend(self.agent.explain())
        self.highlight = action.cell
        if result.hit_mine:
            self.log.append(
                f"[bold green]{self.agent.name} encontra uma mina: "
                "+1 ponto e joga de novo.[/bold green]"
            )
        else:
            self.log.append("[dim]Célula segura: agora é sua vez.[/dim]")
        self.render()
        if not self.game.is_over:
            self.wait_next_move()

    def wait_next_move(self) -> None:
        """Pause between agent moves: Enter in step-by-step mode, else the delay."""
        if not self.settings.step_by_step:
            time.sleep(self.delay)
            return
        while True:
            answer = self.console.input(STEP_PROMPT).strip().lower()
            if answer in ("q", "sair"):
                raise KeyboardInterrupt
            if not answer:
                return
            try:
                kind = parse_command(answer).kind
            except CommandError:
                kind = None
            if kind is None or not self.handle_log_command(kind):
                self.console.print("[red]Use Enter, <, >, l ou q.[/red]")

    def ask_play_again(self) -> bool:
        """Ask for a new game; meanwhile the log of the last one can still be read."""
        while True:
            answer = self.console.input(PLAY_AGAIN_PROMPT).strip().lower()
            if answer in ("", "s"):
                return True
            if answer == "n":
                return False
            try:
                kind = parse_command(answer).kind
            except CommandError:
                kind = None
            if kind is None or not self.handle_log_command(kind):
                self.console.print("[prompt.invalid]Digite s ou n (ou <, >, l para o log)")

    def agent_game(self) -> GameResult | None:
        assert self.agent is not None
        try:
            return play_game(self.agent, self.game, on_step=self.on_agent_step)
        except AgentStuckError as error:
            self.log.append(f"[bold red]{error}[/bold red]")
            return None

    # --- Game loop ---

    def play_game(self) -> None:
        self.reset()
        # Cleared once per game, so the screen starts at the top of the terminal.
        self.console.clear()

        if self.settings.mode == "hunt":
            assert self.agent is not None
            self.agent.reset(self.game.seed)
            while not self.game.is_over:
                if self.game.current_player == "human":
                    self.render()
                    self.human_turn()
                else:
                    self.hunt_agent_turn()
            self.finish_hunt()
            self.render()
            return

        if self.agent is None or self.settings.mode == "versus":
            while not self.game.is_over:
                self.render()
                self.human_turn()
            if self.settings.mode == "versus":
                self.play_versus_agent()
            else:
                self.finish(None)
                self.render()
            return

        if self.settings.step_by_step:
            # The screen must stay still while waiting for Enter, so no Live here.
            self.render()
            self.wait_next_move()
            self.finish(self.agent_game())
            self.render()
            return

        with Live(self.screen(), console=self.console, auto_refresh=False) as live:
            self.live = live
            try:
                time.sleep(self.delay)
                outcome = self.agent_game()
                self.finish(outcome)
                self.render()
            finally:
                self.live = None

    def finish_hunt(self) -> None:
        assert self.agent is not None
        scores = self.game.scores
        final_score = f"Você {scores['human']} × {self.agent.name} {scores['agent']}"
        if self.game.winner == "human":
            self.message = f"[bold green]FIM DE JOGO: você venceu! {final_score}[/bold green]"
        elif self.game.winner == "agent":
            self.message = (
                f"[bold red]FIM DE JOGO: {self.agent.name} venceu! "
                f"{final_score}[/bold red]"
            )
        else:
            self.message = f"[bold yellow]FIM DE JOGO: empate. {final_score}[/bold yellow]"
        self.log.append(self.message)

    def play_versus_agent(self) -> None:
        """Replay the same seeded board for the selected agent."""
        assert self.agent is not None and self.first_reveal is not None
        human_status = self.game.status
        human_moves = self.game.moves
        human_revealed = self.game.revealed_count
        human_guesses = self.human_guesses
        opening = self.first_reveal
        self.game = Game(self.config, seed=self.game.seed)
        self.game.reveal(*opening)
        self._probabilities = None
        self.highlight = opening
        self.log.append(f"[bold cyan]Agora joga {self.agent.name} no mesmo tabuleiro.[/bold cyan]")
        self.render()
        self.wait_next_move()
        try:
            outcome = play_game(self.agent, self.game, on_step=self.on_agent_step)
        except AgentStuckError as error:
            self.log.append(f"[bold red]{error}[/bold red]")
            outcome = None

        if outcome is not None:
            agent_moves = outcome.moves  # GameResult already includes the mirrored opening.
            agent_rank = (outcome.won, -outcome.guesses, -agent_moves)
            human_rank = (human_status is GameStatus.WON, -human_guesses, -human_moves)
            self.log.extend([
                "[bold]Comparação da rodada[/bold]",
                f"Você: {'vitória' if human_status is GameStatus.WON else 'derrota'} | chutes={human_guesses} | jogadas={human_moves} | células abertas={human_revealed}",
                f"{self.agent.name}: {'vitória' if outcome.won else 'derrota'} | chutes={outcome.guesses} | jogadas={agent_moves} | células abertas={outcome.revealed_cells}",
            ])
            if human_rank > agent_rank:
                self.versus_human_wins += 1
                self.message = "[bold green]Você venceu o versus![/bold green]"
            elif agent_rank > human_rank:
                self.versus_agent_wins += 1
                self.message = f"[bold red]{self.agent.name} venceu o versus.[/bold red]"
            else:
                self.versus_draws += 1
                self.message = "[bold yellow]Empate![/bold yellow]"
        else:
            self.message = "[bold yellow]Partida do agente não terminou.[/bold yellow]"
        self.log.append(self.message)
        self.render()

    def finish(self, outcome: GameResult | None) -> None:
        """Update the score and write the end-of-game message."""
        status = self.game.status
        if status is GameStatus.WON:
            self.wins += 1
            who = "Você venceu" if self.agent is None else "O agente venceu"
            self.message = f"[bold green]FIM DE JOGO: {who}![/bold green]"
        elif status is GameStatus.LOST:
            self.losses += 1
            who = "Você abriu" if self.agent is None else "O agente abriu"
            self.message = f"[bold red]FIM DE JOGO: {who} uma mina![/bold red]"
        else:
            self.message = "[bold yellow]FIM DE JOGO: o agente não terminou a partida.[/bold yellow]"
        self.log.append(self.message)
        if outcome is not None:
            self.log.extend(summary_lines(outcome))

    def run(self) -> None:
        try:
            while True:
                self.play_game()
                discard_pending_input()
                if not self.ask_play_again():
                    break
                if Confirm.ask("Alterar configurações?", default=False, console=self.console):
                    self.configure(ask_settings(self.console, self.agents, delay=self.delay))
        except (KeyboardInterrupt, EOFError):
            pass
        self.console.print(f"\n[{TITLE_STYLE}]Sessão encerrada.[/{TITLE_STYLE}]")


def header_panel(player_label: str, subtitle: str) -> Panel:
    title = f"[{TITLE_STYLE}]Campo Minado Probabilístico — {player_label}[/{TITLE_STYLE}]"
    return Panel(Align.center(title), subtitle=subtitle)


# --- Moves and log lines ---


def command_to_action(command: Command) -> Action:
    if command.kind is CommandKind.REVEAL:
        return Action.reveal(command.row, command.col)
    return Action.flag(command.row, command.col)


def apply_command(game: Game, command: Command) -> MoveResult | str:
    """Apply a reveal or flag command. Return its result, or an error message."""
    row, col = command.row, command.col
    name = cell_label((row, col))
    if game.hunt_mode and command.kind is CommandKind.FLAG:
        return "Neste modo, apenas abrir células é permitido."
    if not game.in_bounds(row, col):
        return (
            f"A célula {name} está fora do tabuleiro "
            f"(colunas A a {col_label(game.cols - 1)}, linhas 1 a {game.rows})."
        )
    try:
        if command.kind is CommandKind.REVEAL:
            result = game.reveal(row, col)
            if not result.changed:
                if game.observe().is_flagged(row, col):
                    if game.hunt_mode:
                        return f"A mina {name} já foi encontrada."
                    return f"A célula {name} tem bandeira. Tire com !{name} antes de abrir."
                return f"A célula {name} já está aberta."
        else:
            result = game.toggle_flag(row, col)
            if not result.changed:
                return f"A célula {name} já está aberta: só dá para marcar célula fechada."
    except InvalidMoveError as error:
        return f"Jogada inválida: {error}"
    return result


def describe_move(action: Action, result: MoveResult, by_agent: bool = False) -> str:
    """'abrir C4', 'bandeira em C4'... with markers for guesses and mines.

    For agent moves it also says whether the move was certain or a guess
    (a human move has no such information).
    """
    cell = cell_label(action.cell)
    if action.is_guess:
        marker = " [yellow]\\[chute][/yellow]"
    elif by_agent:
        marker = " [green]\\[certeza][/green]"
    else:
        marker = ""
    if result.action == "reveal":
        text = f"abrir {cell}{marker}"
    elif result.action == "flag":
        text = f"bandeira em {cell}{marker}"
    else:
        text = f"tirar bandeira de {cell}"
    if result.hit_mine:
        text += " [bold red]MINA![/bold red]"
    if not result.changed:
        text += " [dim]- sem efeito[/dim]"
    return text


def move_header(number: int, action: Action, result: MoveResult, by_agent: bool = False) -> str:
    return f"[bold white]─── Jogada {number}: {describe_move(action, result, by_agent)} ───[/bold white]"


def summary_lines(outcome: GameResult) -> list[str]:
    """Metrics of an agent's game, shown in the log when it ends."""
    return [
        f"[bold]Jogadas: {outcome.moves}[/bold] [dim](abrir={outcome.reveals} bandeiras={outcome.flags})[/dim]",
        f"Chutes: {outcome.guesses} | jogadas sem efeito: {outcome.wasted_moves}",
        f"Células abertas: {outcome.revealed_cells}/{outcome.config.safe_cells} ({outcome.revealed_ratio:.0%})",
        f"Tempo por jogada: {outcome.seconds_per_move * 1000:.2f} ms",
    ]


# --- Entry point ---


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m minesweeper",
        description=(
            "Campo Minado Probabilístico: jogue ou assista um agente jogar. "
            "O que não for passado por argumento é perguntado ao iniciar."
        ),
    )
    parser.add_argument(
        "--mode",
        choices=("human", "agent", "versus", "hunt"),
        help=(
            "human: você joga; agent: um agente joga; versus: partidas espelhadas; "
            "hunt: você e o agente caçam minas no mesmo tabuleiro"
        ),
    )
    parser.add_argument(
        "--difficulty",
        choices=tuple(DIFFICULTIES),
        help="easy 9x9/10 minas, medium 16x16/40, hard 16x30/99",
    )
    parser.add_argument(
        "--agent",
        metavar="NOME",
        help="nome do agente (modos agent, versus e hunt)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        help="seed do primeiro tabuleiro; a mesma seed repete a mesma partida",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help=f"segundos entre as jogadas do agente (padrão: {DEFAULT_DELAY})",
    )
    parser.add_argument(
        "--show-prob",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="mostra o P(mina) de cada célula fechada sobre o tabuleiro",
    )
    parser.add_argument(
        "--step",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="modo agente: avança uma jogada por vez com Enter",
    )
    return parser


def main(argv: Sequence[str] | None = None, console: Console | None = None) -> int:
    """Run the CLI and return the exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    console = console or Console()

    agents = discover_agents()
    if args.agent is not None:
        if not agents:
            parser.error("nenhum agente foi implementado ainda em minesweeper.agents")
        if args.agent not in agents:
            parser.error(f"agente '{args.agent}' não existe (disponíveis: {', '.join(agents)})")
        if args.mode is None:
            args.mode = "agent"
    if args.mode in ("agent", "versus", "hunt") and not agents:
        parser.error("nenhum agente foi implementado ainda em minesweeper.agents")

    needs_questions = (
        args.mode is None
        or args.difficulty is None
        or args.show_prob is None
        or (args.mode == "agent" and (args.agent is None or args.step is None))
        or (args.mode in ("versus", "hunt") and args.agent is None)
    )
    if needs_questions:
        console.clear()
        console.print(header_panel("configuração", "[dim]Ctrl+C para sair[/dim]"))
    try:
        settings = ask_settings(
            console,
            agents,
            args.mode,
            args.difficulty,
            args.agent,
            args.show_prob,
            args.step,
            delay=args.delay,
        )
    except (KeyboardInterrupt, EOFError):
        return 0

    MinesweeperCLI(settings, agents, seed=args.seed, delay=args.delay, console=console).run()
    return 0
