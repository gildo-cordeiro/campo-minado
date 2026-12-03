"""Benchmark: runs N games per agent and difficulty and compares the agents.

Every agent plays the same seeds (seed_start, seed_start + 1, ...) on every
difficulty, so the comparison is fair. The games are written one by one to a
CSV, and then the summary table and the charts are generated from it.

Usage (from the project root, with the package installed: pip install -e .):

    python experiments/benchmark.py                   # 500 games per agent and level
    python experiments/benchmark.py --games 50        # quick run
    python experiments/benchmark.py --levels easy --agents logic prob
    python experiments/benchmark.py --plot-only       # redo table and charts from the CSV

The charts need matplotlib:  pip install -e ".[experiments]"

Outputs:
    experiments/results/benchmark.csv    one row per game (ignored by git)
    assets/*.png                         charts
    the summary table, in Markdown, on the terminal
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from collections import defaultdict
from math import sqrt
from pathlib import Path

from minesweeper.agents import play_game
from minesweeper.cli.registry import discover_agents
from minesweeper.environment import DIFFICULTIES, Game, get_config

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = ROOT / "experiments" / "results" / "benchmark.csv"
ASSETS_DIR = ROOT / "assets"

# Order and colors used in the table and the charts (agents not listed go last).
AGENT_ORDER = ("random", "logic", "prob")
AGENT_COLORS = {"random": "#8c8c8c", "logic": "#1f77b4", "prob": "#d95f02"}
AGENT_LABELS = {"random": "aleatório", "logic": "lógico", "prob": "probabilístico"}

FIELDS = [
    "agent",
    "difficulty",
    "seed",
    "status",
    "won",
    "moves",
    "reveals",
    "flags",
    "guesses",
    "wasted_moves",
    "revealed_cells",
    "revealed_ratio",
    "thinking_seconds",
]


# ----- running the games ----------------------------------------------------


def run_benchmark(
    agent_names: list[str],
    levels: list[str],
    games: int,
    seed_start: int,
    csv_path: Path,
) -> None:
    """Play every (level, agent, seed) and write one CSV row per game."""
    agents = discover_agents()
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        for level in levels:
            config = get_config(level)
            for name in agent_names:
                started = time.perf_counter()
                wins = 0
                for number, seed in enumerate(range(seed_start, seed_start + games), start=1):
                    result = play_game(agents[name](), Game(config, seed=seed))
                    wins += result.won
                    writer.writerow(
                        {
                            "agent": result.agent_name,
                            "difficulty": level,
                            "seed": seed,
                            "status": result.status.value,
                            "won": int(result.won),
                            "moves": result.moves,
                            "reveals": result.reveals,
                            "flags": result.flags,
                            "guesses": result.guesses,
                            "wasted_moves": result.wasted_moves,
                            "revealed_cells": result.revealed_cells,
                            "revealed_ratio": f"{result.revealed_ratio:.6f}",
                            "thinking_seconds": f"{result.thinking_seconds:.6f}",
                        }
                    )
                    file.flush()  # nothing is lost if the run is interrupted
                    if number % 100 == 0 and number < games:
                        print(f"  {level:6} {name:6} {number}/{games} partidas", flush=True)
                elapsed = time.perf_counter() - started
                print(
                    f"{level:6} {name:6} {games} partidas, {wins} vitórias ({elapsed:.1f} s)",
                    flush=True,
                )


# ----- summary --------------------------------------------------------------


def wilson_interval(wins: int, games: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval of a win rate (Wilson score interval)."""
    if games == 0:
        return 0.0, 0.0
    rate = wins / games
    denominator = 1 + z * z / games
    center = (rate + z * z / (2 * games)) / denominator
    margin = z * sqrt(rate * (1 - rate) / games + z * z / (4 * games * games)) / denominator
    return max(center - margin, 0.0), min(center + margin, 1.0)


def read_rows(csv_path: Path) -> list[dict[str, str]]:
    with csv_path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def agent_sort_key(name: str) -> tuple[int, str]:
    return (AGENT_ORDER.index(name) if name in AGENT_ORDER else len(AGENT_ORDER), name)


def level_sort_key(level: str) -> int:
    levels = list(DIFFICULTIES)
    return levels.index(level) if level in levels else len(levels)


def summarize(rows: list[dict[str, str]]) -> list[dict]:
    """One entry per (difficulty, agent) with the metrics asked by the project.

    time per move = total time inside choose_action / total number of moves
    (flags and reveals), the same definition as GameResult.seconds_per_move
    but over all the games, so long games weigh more.
    """
    groups: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        groups[(row["difficulty"], row["agent"])].append(row)

    summary = []
    for (level, agent), group in groups.items():
        games = len(group)
        wins = sum(int(row["won"]) for row in group)
        low, high = wilson_interval(wins, games)
        moves = sum(int(row["moves"]) for row in group)
        thinking = sum(float(row["thinking_seconds"]) for row in group)
        summary.append(
            {
                "difficulty": level,
                "agent": agent,
                "games": games,
                "win_rate": wins / games,
                "win_low": low,
                "win_high": high,
                "revealed_ratio": sum(float(row["revealed_ratio"]) for row in group) / games,
                "guesses": sum(int(row["guesses"]) for row in group) / games,
                "ms_per_move": 1000 * thinking / moves if moves else 0.0,
            }
        )
    summary.sort(key=lambda entry: (level_sort_key(entry["difficulty"]), agent_sort_key(entry["agent"])))
    return summary


def markdown_table(summary: list[dict]) -> str:
    lines = [
        "| Nível | Agente | Partidas | Taxa de vitória (IC 95%) | Células abertas (média) | Chutes por partida | Tempo por jogada |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for entry in summary:
        lines.append(
            f"| {entry['difficulty']} | `{entry['agent']}` | {entry['games']} "
            f"| {entry['win_rate']:.1%} ({entry['win_low']:.1%}–{entry['win_high']:.1%}) "
            f"| {entry['revealed_ratio']:.1%} "
            f"| {entry['guesses']:.2f} "
            f"| {entry['ms_per_move']:.2f} ms |"
        )
    return "\n".join(lines)


# ----- charts ---------------------------------------------------------------


def make_charts(summary: list[dict], assets_dir: Path) -> list[Path]:
    """Save one grouped bar chart per metric (levels on the x axis, one bar per agent)."""
    import matplotlib

    matplotlib.use("Agg")  # no window: only files
    import matplotlib.pyplot as plt

    levels = sorted({entry["difficulty"] for entry in summary}, key=level_sort_key)
    agents = sorted({entry["agent"] for entry in summary}, key=agent_sort_key)
    by_key = {(entry["difficulty"], entry["agent"]): entry for entry in summary}
    games = sorted({entry["games"] for entry in summary})
    games_text = str(games[0]) if len(games) == 1 else f"{games[0]}–{games[-1]}"

    assets_dir.mkdir(parents=True, exist_ok=True)
    charts = [
        ("taxa_vitoria.png", "Taxa de vitória por nível", "Taxa de vitória (%)", "win_rate", 100, True, False),
        ("chutes_por_partida.png", "Chutes por partida", "Chutes por partida", "guesses", 1, False, False),
        ("celulas_abertas.png", "Células seguras abertas (média)", "Células seguras abertas (%)", "revealed_ratio", 100, False, False),
        ("tempo_por_jogada.png", "Tempo de decisão por jogada", "Milissegundos (escala log)", "ms_per_move", 1, False, True),
    ]

    saved = []
    bar_width = 0.8 / max(len(agents), 1)
    for filename, title, ylabel, metric, scale, with_interval, log_scale in charts:
        figure, axis = plt.subplots(figsize=(7, 4.2))
        for index, agent in enumerate(agents):
            positions = [
                position + (index - (len(agents) - 1) / 2) * bar_width for position in range(len(levels))
            ]
            values = [by_key[(level, agent)][metric] * scale if (level, agent) in by_key else 0 for level in levels]
            errors = None
            if with_interval:
                errors = [[0] * len(levels), [0] * len(levels)]
                for position, level in enumerate(levels):
                    entry = by_key.get((level, agent))
                    if entry:
                        errors[0][position] = (entry["win_rate"] - entry["win_low"]) * scale
                        errors[1][position] = (entry["win_high"] - entry["win_rate"]) * scale
            bars = axis.bar(
                positions,
                values,
                bar_width,
                yerr=errors,
                capsize=3,
                label=AGENT_LABELS.get(agent, agent),
                color=AGENT_COLORS.get(agent),
            )
            axis.bar_label(bars, fmt="%.1f" if metric != "ms_per_move" else "%.2f", fontsize=7, padding=2)
        axis.set_xticks(range(len(levels)))
        axis.set_xticklabels(levels)
        axis.set_xlabel("Nível")
        axis.set_ylabel(ylabel)
        axis.set_title(f"{title} ({games_text} partidas por agente e nível)", fontsize=10)
        if log_scale:
            axis.set_yscale("log")
        axis.grid(axis="y", alpha=0.3)
        axis.set_axisbelow(True)
        # Legend below the axis, so it never covers a bar.
        axis.legend(loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=len(agents), frameon=False)
        figure.tight_layout()
        path = assets_dir / filename
        figure.savefig(path, dpi=150)
        plt.close(figure)
        saved.append(path)
    return saved


# ----- command line ---------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compara os agentes: roda N partidas por agente e nível com as mesmas seeds.",
    )
    parser.add_argument("--games", type=int, default=500, help="partidas por agente e nível (padrão: 500)")
    parser.add_argument(
        "--levels",
        nargs="+",
        choices=tuple(DIFFICULTIES),
        default=list(DIFFICULTIES),
        help="níveis a rodar (padrão: todos)",
    )
    parser.add_argument("--agents", nargs="+", metavar="NOME", help="agentes a rodar (padrão: todos)")
    parser.add_argument("--seed-start", type=int, default=0, help="primeira seed; as seguintes são +1 (padrão: 0)")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="arquivo CSV de resultados")
    parser.add_argument("--no-plots", action="store_true", help="não gera os gráficos")
    parser.add_argument("--plot-only", action="store_true", help="não roda partidas: refaz tabela e gráficos do CSV")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.games < 1:
        parser.error("--games precisa ser pelo menos 1")

    if not args.plot_only:
        available = discover_agents()
        agent_names = args.agents or sorted(available, key=agent_sort_key)
        for name in agent_names:
            if name not in available:
                parser.error(f"agente '{name}' não existe (disponíveis: {', '.join(available)})")
        print(
            f"{args.games} partidas por agente e nível, seeds {args.seed_start} a "
            f"{args.seed_start + args.games - 1}; agentes: {', '.join(agent_names)}"
        )
        run_benchmark(agent_names, args.levels, args.games, args.seed_start, args.csv)
        print(f"\nResultados salvos em {args.csv}")

    if not args.csv.exists():
        parser.error(f"{args.csv} não existe: rode o benchmark sem --plot-only primeiro")
    summary = summarize(read_rows(args.csv))
    print("\n" + markdown_table(summary))

    if not args.no_plots:
        try:
            saved = make_charts(summary, ASSETS_DIR)
        except ImportError:
            print(
                "\nmatplotlib não está instalado: os gráficos não foram gerados.\n"
                'Instale com  pip install -e ".[experiments]"  e rode com --plot-only.',
                file=sys.stderr,
            )
            return 1
        print("\nGráficos salvos:")
        for path in saved:
            print(f"  {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
