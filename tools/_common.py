"""Shared helpers for tools/. Nothing in tools/ is ever submitted."""

import importlib.util
import math
import sys
import uuid
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
if str(KIT) not in sys.path:
    sys.path.insert(0, str(KIT))

import chess  # noqa: E402

from play_local import NAMED  # noqa: E402  (the kit's opponent names: random, greedy, level1, ...)

FAILURE_WORDS = ("timeout", "crash", "invalid", "illegal", "load")


def resolve_bot(spec):
    """'my_bot', 'level2', 'stockfish1500', a folder or a .py file -> the bot's .py file."""
    if spec in NAMED:
        return Path(NAMED[spec])
    p = Path(spec)
    if not p.is_absolute() and not p.exists() and (KIT / p).exists():
        p = KIT / p
    p = p.resolve()
    if p.is_dir():
        p = p / "bot.py"
    if not p.is_file():
        raise SystemExit(f"no bot found at {spec!r} (a name like level2, a folder with bot.py, or a .py file)")
    return p


def label_for(spec, path):
    """A short display name: the opponent's name, the folder of a bot.py, or the file's stem."""
    if spec in NAMED:
        return spec
    path = Path(path)
    return path.parent.name if path.name == "bot.py" else path.stem


def load_bot(path):
    """Import a bot file as a brand-new module: fresh globals, so an empty transposition table."""
    path = Path(path)
    name = f"_bot_under_test_{uuid.uuid4().hex[:8]}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def score_stats(wins, draws, losses):
    """Score, Elo difference with a 95% interval, and likelihood of superiority."""
    n = wins + draws + losses
    if n == 0:
        return None
    s = (wins + 0.5 * draws) / n
    var = (wins * (1 - s) ** 2 + draws * (0.5 - s) ** 2 + losses * s ** 2) / n
    se = math.sqrt(var / n)

    def elo(p):
        p = min(max(p, 1e-4), 1 - 1e-4)
        return -400 * math.log10(1 / p - 1)

    decisive = wins + losses
    los = 0.5 * (1 + math.erf((wins - losses) / math.sqrt(2 * decisive))) if decisive else 0.5
    return {"n": n, "score": s, "elo": elo(s), "elo_lo": elo(s - 1.96 * se),
            "elo_hi": elo(s + 1.96 * se), "los": los}


def chess960_board(fen):
    return chess.Board(fen, chess960=True)


# Fixed positions for depth_screen.py and check_bot.py: (name, FEN). Chess960 starts come first.
SCREEN_POSITIONS = (
    [(f"960 start #{n}", chess.Board.from_chess960_pos(n).fen()) for n in (0, 87, 431, 518, 959)]
    + [
        ("open middlegame", "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 1 5"),
        ("closed middlegame", "rnbq1rk1/ppp1bppp/4pn2/3p4/2PP4/5NP1/PP2PPBP/RNBQ1RK1 w - - 4 6"),
        ("tactical middlegame", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"),
        ("rook endgame", "8/6k1/5pp1/8/3R4/6P1/5PK1/1r6 w - - 0 1"),
        ("pawn endgame", "8/8/3k4/3p4/3P1p2/3K4/5P2/8 w - - 0 1"),
        ("rook v pawns", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"),
        ("queen v king", "8/8/8/3k4/8/8/8/3QK3 w - - 0 1"),
    ]
)
