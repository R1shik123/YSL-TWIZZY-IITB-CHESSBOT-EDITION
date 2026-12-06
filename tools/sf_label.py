#!/usr/bin/env python3
"""
Stockfish-labelled Texel data from OUR OWN games (A1, docs/NIGHT_PLAN_7DEC.md, lane D).

  python3 tools/sf_label.py extract --pgn 'runs/farm/**/*.pgn' --out pos.csv --seen runs/night/data/seen.txt
  python3 tools/sf_label.py label --inp pos.csv --out sf12.csv --depth 12 --workers 6 --stockfish $(which stockfish)

extract  Up to --per-game positions per game, stratified by ply: 3 from plies 4-30 (opening: our worst phase
         per move, oversampled), 3 from 31-80, 2 from 81+. Tactical positions are KEPT (label resolves them).
         Deduped across all runs with --seen (key = EPD without move counters). Games without a result skipped.
label    Stockfish searches each position to --depth (one thread, 16 MB hash, Chess960 handled by
         python-chess). Mate scores and |cp| > --max-score are dropped. The position is then RESOLVED along
         Stockfish's PV: while the side to move is in check or the PV move is a capture/promotion, play it
         (at most 8 plies); if still in check, drop. The quiet end position is written with the ROOT score
         (White's view, centipawns) and the game result (White's view).
         Output columns: fen,result,score,game,ply,src  (tools/tune.py needs fen,result,score[,game,ply];
         src = original EPD, used to resume).  Resumable: rows already in --out are skipped.
Both steps use a process pool and nice(10), so the Mac stays responsive for the farm driver.
"""

import argparse
import csv
import glob
import gzip
import hashlib
import io
import os
import random
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import chess
import chess.engine
import chess.pgn

RESULT = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}
STRATA = ((4, 30, 3), (31, 80, 3), (81, 10_000, 2))      # (first ply, last ply, how many) per game


def epd_key(board):
    return board.epd()                                   # placement, side, castling (X-FEN), en passant


def open_text(path):
    return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8", errors="replace") \
        if str(path).endswith(".gz") else open(path, encoding="utf-8", errors="replace")


def _extract_file(job):
    path, per_game, seed = job
    rng = random.Random(f"{seed}:{path}")
    tag = hashlib.sha1(str(path).encode()).hexdigest()[:10]
    out = []
    try:
        with open_text(path) as handle:
            index = 0
            while True:
                try:
                    game = chess.pgn.read_game(handle)
                except Exception:                            # a broken game: skip the rest of the file
                    break
                if game is None:
                    break
                index += 1
                result = RESULT.get(game.headers.get("Result", "*"))
                if result is None:
                    continue
                try:
                    board = game.board()
                    positions = []
                    for ply, move in enumerate(game.mainline_moves()):
                        if ply >= 4:
                            positions.append((ply, board.fen(), epd_key(board)))
                        board.push(move)
                except Exception:
                    continue
                picked = []
                for lo, hi, k in STRATA:
                    pool = [p for p in positions if lo <= p[0] <= hi]
                    picked += rng.sample(pool, min(k, len(pool)))
                out += [(fen, result, f"{tag}:{index}", ply, key) for ply, fen, key in picked[:per_game]]
    except OSError as exc:
        print(f"skip {path}: {exc}", file=sys.stderr)
    return out


def cmd_extract(args):
    os.nice(10)
    patterns = list(args.pgn or [])
    if args.pgn_list:
        patterns += [line.strip() for line in Path(args.pgn_list).read_text().splitlines() if line.strip()]
    files = sorted({f for pattern in patterns for f in glob.glob(pattern, recursive=True)})
    seen = set()
    if args.seen and Path(args.seen).exists():
        seen = set(Path(args.seen).read_text().split("\n"))
    jobs = [(f, args.per_game, args.seed) for f in files]
    rows, dup = [], 0
    with Pool(args.workers) as pool:
        for chunk in pool.imap_unordered(_extract_file, jobs, chunksize=4):
            for fen, result, game, ply, key in chunk:
                if key in seen:
                    dup += 1
                    continue
                seen.add(key)
                rows.append((fen, result, game, ply, key))
    with open(args.out, "w", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(["fen", "result", "game", "ply", "src"])
        w.writerows(rows)
    if args.seen:
        with open(args.seen, "a") as handle:
            handle.writelines(r[4] + "\n" for r in rows)
    print(f"extract: {len(files)} files -> {len(rows)} positions ({dup} duplicates skipped) -> {args.out}",
          flush=True)


_ENGINE = None
_LIMIT = None


def _init(path, depth, hash_mb):
    global _ENGINE, _LIMIT
    os.nice(10)
    _ENGINE = chess.engine.SimpleEngine.popen_uci(path)
    _ENGINE.configure({"Threads": 1, "Hash": hash_mb})
    _LIMIT = chess.engine.Limit(depth=depth)


def _label(job):
    fen, result, game, ply, src, max_score = job
    try:
        board = chess.Board(fen, chess960=True)
        if board.is_game_over():
            return None
        info = _ENGINE.analyse(board, _LIMIT)
        cp = info["score"].white().score(mate_score=None)
        if cp is None or abs(cp) > max_score:
            return None
        end = board.copy(stack=False)
        k = 0
        for move in info.get("pv", [])[:8]:
            if end.is_check() or end.is_capture(move) or move.promotion:
                end.push(move)
                k += 1
            else:
                break
        if end.is_check() or end.is_game_over():
            return None
        return end.fen(), result, cp, game, int(ply) + k, src
    except Exception as exc:                                # engine died or bad FEN: drop the row
        return ("error", str(exc))


def cmd_label(args):
    done = set()
    out = Path(args.out)
    if out.exists():
        with open(out, newline="") as handle:
            done = {row["src"] + "|" + row["game"] for row in csv.DictReader(handle)}
    with open(args.inp, newline="") as handle:
        todo = [(r["fen"], r["result"], r["game"], r["ply"], r["src"], args.max_score)
                for r in csv.DictReader(handle) if r["src"] + "|" + r["game"] not in done]
    new = not out.exists()
    kept = dropped = errors = 0
    start = time.time()
    with open(out, "a", newline="") as handle, \
            Pool(args.workers, initializer=_init, initargs=(args.stockfish, args.depth, args.hash)) as pool:
        w = csv.writer(handle)
        if new:
            w.writerow(["fen", "result", "score", "game", "ply", "src"])
        for i, row in enumerate(pool.imap_unordered(_label, todo, chunksize=16), 1):
            if row is None:
                dropped += 1
            elif row[0] == "error":
                errors += 1
            else:
                w.writerow(row)
                kept += 1
            if i % 5000 == 0:
                handle.flush()
                rate = i / max(1e-9, time.time() - start)
                print(f"label: {i}/{len(todo)} ({rate:.0f}/s) kept {kept} dropped {dropped} errors {errors}",
                      flush=True)
    print(f"label: done {len(todo)} -> kept {kept}, dropped {dropped} (mate/|cp|>{args.max_score}/unresolved), "
          f"errors {errors} -> {out}", flush=True)
    return 0 if errors <= max(10, len(todo) // 100) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--pgn", nargs="*", help="files or quoted globs (** allowed), .pgn or .pgn.gz")
    e.add_argument("--pgn-list", help="a text file with one PGN path (or glob) per line")
    e.add_argument("--out", required=True)
    e.add_argument("--seen", help="dedupe file shared by all runs (appended)")
    e.add_argument("--per-game", type=int, default=8)
    e.add_argument("--seed", type=int, default=960)
    e.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    l = sub.add_parser("label")
    l.add_argument("--inp", required=True)
    l.add_argument("--out", required=True)
    l.add_argument("--stockfish", default=os.environ.get("STOCKFISH_PATH", "stockfish"))
    l.add_argument("--depth", type=int, default=12)
    l.add_argument("--hash", type=int, default=16)
    l.add_argument("--max-score", type=int, default=2000)
    l.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()
    sys.exit(cmd_extract(args) if args.cmd == "extract" else cmd_label(args))


if __name__ == "__main__":
    main()
