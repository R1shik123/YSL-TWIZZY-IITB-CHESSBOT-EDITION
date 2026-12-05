# Roadmap: beat Stockfish UCI_Elo 2000 consistently (A1, 6 Dec)

Target, measurable: >= 65% over 400 timed games vs Stockfish UCI_Elo 2000 (Threads 1, half our time),
our bot at st 0.25 with the ts2 margin, plain Chess960 starts. 65% = about +110 Elo over that level.
Baseline: the p1-14 Elo ladder (B1, running). Every milestone re-runs the ladder.

## Why we lose today (data, not guesses)
- Depth: 1-4 plies (median 3) in openings at 0.155 s; ~5k nodes per move. Opening accuracy 46% vs
  97-100% later in the lichess review of the 35-move win. Misses 3-ply tactics (the Qf5+ example).
- Evaluation is good enough that search speed is now the bottleneck (Sunfish's lesson).

## Levers, expected gain (rough, not additive), owner
| lever | expected | owner |
|---|---|---|
| speed: lazy eval, one-pass mobility, incremental PST (eval ~2x) | +40-80 | B2 |
| speed: qsearch legality, staged gen, gives_check before push, TT eval (search ~1.5x) | +30-60 | B1 (3 landed, verify) |
| quiet checks in the first qsearch ply (opening tactics) | +10-40 | B1 |
| time budget 0.155 -> 0.200 s if the Docker time loss has a fixable cause | +20-30 | B1 |
| Texel round 2 with Stockfish labels + more data | +30-80 | A2/B2 |
| eval knowledge: threats/hanging pieces, cornered bishop, passed-pawn extras | +20-50 | A2/B2 |
| fitted search features: margin tables, razoring, continuation history, aspiration | +20-50 | B1 |
| joint SPSA of search parameters + eval scalars (overnight) | +20-40 | B1 + B2 |
| learning loop cycles 2-3 (new games -> retrain -> retune) | +20-50 | all |

## Schedule (deadline 11 Dec 23:59 IST; submit by 11 Dec 18:00 IST)
- 6 Dec: ladder baseline; speed 1/3/4 verified (bench identical, contract assert) and merged; lazy eval;
  Texel round 2 data + labels; overnight SPSA #1.
- 7 Dec: qsearch checks, margin tables, razoring, continuation history (fit -> SPRT); threats + cornered
  bishop; time-loss root cause -> budget decision; ladder v5.
- 8 Dec: learning loop cycle 2 (v5 games -> Texel round 3 -> SPSA #2); Docker arena confirmation; ladder v6.
- 9 Dec: remaining fitted features; release candidate RC1; full validation (check_bot --long, Docker,
  Windows/macOS timing, memory); ladder.
- 10 Dec: freeze. Only bug fixes. RC1 vs v4 confirmation; final ladder; README/ENGINE.md for the viva.
- 11 Dec: submit RC (make_submission.py, validate.py) by 18:00 IST. Finals kit ready (A3).
