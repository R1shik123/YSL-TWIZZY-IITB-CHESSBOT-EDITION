"""Relabel self-play positions with a fresh, node-limited search of our bot."""

import argparse
import csv
import multiprocessing
import os
import sys
from pathlib import Path
from time import perf_counter

import chess

from _common import load_bot, resolve_bot


REQUIRED_COLUMNS = {"fen", "result", "score", "game", "ply"}
REQUIRED_BOT = ("search", "OutOfTime", "NODE_LIMIT", "MATE_BOUND", "TT", "TT_SIZE", "GEN", "KILLERS", "HISTORY")
INF = float("inf")
ZERO_HISTORY = (0,) * 64
BOT = EMPTY_TT = EMPTY_CONT = EMPTY_CAPTURE_HISTORY = EMPTY_CORRECTION = None


class IterationResult(dict):
    """Keep the score recorded when iterative deepening publishes a finished depth."""

    completed_score = None
    completed_depth = ""

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        if key == "depth":
            self.completed_score = self.get("score")
            self.completed_depth = value


def init_worker(path, nodes):
    global BOT, EMPTY_TT, EMPTY_CONT, EMPTY_CAPTURE_HISTORY, EMPTY_CORRECTION
    BOT = load_bot(path)
    BOT.NODE_LIMIT = nodes
    EMPTY_TT = [None] * BOT.TT_SIZE
    EMPTY_CONT = [0] * len(BOT.CONT) if getattr(BOT, "USE_CONT_HIST", False) else None
    EMPTY_CAPTURE_HISTORY = [0] * len(BOT.CAPT_HIST) if getattr(BOT, "USE_CAPT_HIST", False) else None
    EMPTY_CORRECTION = [0] * len(BOT.CORR[0]) if getattr(BOT, "USE_CORR", False) else None


def label_row(row):
    board = chess.Board(row["fen"], chess960=True)
    moves = list(board.legal_moves)
    score = depth = ""
    if moves:
        BOT.TT[:] = EMPTY_TT
        BOT.GEN = 0
        for killers in BOT.KILLERS:
            killers[0] = killers[1] = 0
        for side in BOT.HISTORY:
            for history in side:
                history[:] = ZERO_HISTORY
        for counter in getattr(BOT, "COUNTER", ()):
            counter[:] = ZERO_HISTORY
        if EMPTY_CONT is not None:
            BOT.CONT[:] = EMPTY_CONT
        if EMPTY_CAPTURE_HISTORY is not None:
            BOT.CAPT_HIST[:] = EMPTY_CAPTURE_HISTORY
        if EMPTY_CORRECTION is not None:
            for side in BOT.CORR:
                side[:] = EMPTY_CORRECTION
        result = IterationResult(move=moves[0])
        try:
            BOT.search(board, moves, result, INF, INF)
        except BOT.OutOfTime:
            pass
        value = result.completed_score
        if isinstance(value, int) and abs(value) < BOT.MATE_BOUND:
            score = value if board.turn else -value
        depth = result.completed_depth
    row["score_game"], row["score"], row["depth"] = row["score"], score, depth
    return row


def lock_output(handle):
    """Prevent two coordinators from appending to the same output."""
    if os.name == "nt":
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def repair_tail(handle):
    """Discard an incomplete final record left by an interrupted append."""
    raw = handle.buffer
    raw.seek(0, os.SEEK_END)
    end = raw.tell()
    if not end:
        return
    raw.seek(end - 1)
    if raw.read(1) == b"\n":
        return
    cursor = end
    while cursor:
        start = max(0, cursor - 4096)
        raw.seek(start)
        split = raw.read(cursor - start).rfind(b"\n")
        if split >= 0:
            raw.truncate(start + split + 1)
            return
        cursor = start
    raw.truncate(0)


def resume_rows(handle, source_rows, fields):
    repair_tail(handle)
    handle.seek(0)
    existing = csv.DictReader(handle)
    if existing.fieldnames is None:
        return 0
    if existing.fieldnames != fields:
        raise ValueError("existing output header differs from the input schema")
    count = 0
    for count, written in enumerate(existing, 1):
        original = next(source_rows, None)
        if original is None or any(written.get("score_game" if key == "score" else key) != value
                                   for key, value in original.items()):
            raise ValueError(f"existing output differs from input at data row {count}")
    return count


def save_rows(handle, writer, rows, completed):
    start = perf_counter()
    count = completed
    for count, row in enumerate(rows, completed + 1):
        writer.writerow(row)
        if count % 10_000 == 0:
            handle.flush()
            print(f"{count} rows written ({(count - completed) * 3600 / (perf_counter() - start):.0f} rows/hour)",
                  flush=True)
    return count


def relabel(args):
    if args.source.resolve() == args.out.resolve():
        raise ValueError("source and output must be different files")
    path = resolve_bot(args.bot)
    bot = load_bot(path)
    missing = [name for name in REQUIRED_BOT if not hasattr(bot, name)]
    if missing:
        raise ValueError("bot does not support node-limited relabelling: " + ", ".join(missing))
    del bot
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.source.open(newline="", encoding="utf-8-sig") as source:
        rows = csv.DictReader(source)
        original = rows.fieldnames or []
        if not REQUIRED_COLUMNS <= set(original) or {"depth", "score_game"} & set(original):
            raise ValueError("expected datagen extract columns without depth or score_game")
        fields = [*original, "score_game", "depth"]
        with args.out.open("a+", newline="", encoding="utf-8") as output:
            lock_output(output)
            completed = resume_rows(output, rows, fields)
            output.seek(0, os.SEEK_END)
            writer = csv.DictWriter(output, fields)
            if not output.tell():
                writer.writeheader()
                output.flush()
            if args.workers == 1:
                init_worker(path, args.nodes)
                count = save_rows(output, writer, map(label_row, rows), completed)
            else:
                with multiprocessing.Pool(args.workers, init_worker, (path, args.nodes)) as pool:
                    count = save_rows(output, writer, pool.imap(label_row, rows, chunksize=64), completed)
    print(f"{count} rows total ({count - completed} relabelled, {completed} resumed) -> {args.out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--bot", default="my_bot")
    parser.add_argument("--nodes", type=int, default=8000)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 1) - 1))
    args = parser.parse_args()
    if args.nodes < 1 or args.workers < 1:
        parser.error("--nodes and --workers must be positive")
    try:
        relabel(args)
    except (ValueError, OSError) as error:
        parser.exit(1, f"relabel: {error}\n")


if __name__ == "__main__":
    main()
