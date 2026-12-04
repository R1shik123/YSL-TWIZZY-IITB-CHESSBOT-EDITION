"""Measure time per evaluate() call across 2000 reproducible Chess960 positions."""

import argparse
from statistics import median
from time import perf_counter_ns

from _common import load_bot, resolve_bot
from features import sample_positions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bot", default="my_bot", help="bot file or folder (default: my_bot)")
    parser.add_argument("--n", type=int, default=2000)
    args = parser.parse_args()
    if args.n < 1:
        parser.error("--n must be positive")
    path = resolve_bot(args.bot)
    positions = sample_positions(args.n, 1)
    evaluate = load_bot(path).evaluate
    samples = []
    # Preserve caches for the warm passes and exclude opening generation and import.
    for _ in range(5):
        start = perf_counter_ns()
        for board in positions:
            evaluate(board)
        samples.append((perf_counter_ns() - start) / (1000 * len(positions)))
    print(f"evaluate: cold {samples[0]:.2f} us/call, warm {median(samples[1:]):.2f} us/call "
          f"(median of passes 2-5), n={len(positions)}, bot={path}")


if __name__ == "__main__":
    main()
