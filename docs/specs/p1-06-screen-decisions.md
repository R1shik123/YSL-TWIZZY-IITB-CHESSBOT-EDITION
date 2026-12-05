# p1-06 Decision rules for the nps-scaled screens + conservative variants ready to run

Owner: B1. Applies to the screens now running (NMP, row 2, RFP, FUT, LMP, PVS at 10000 nodes,
nps-scaled, no adjudication, [0, 20]).

## Decision rule (per feature)
1. H1 -> default True on p1/phase2-v2, commit with the SPRT line.
2. H0 -> run its conservative variant below once (same screen). H1 -> keep with those values.
   H0 again -> drop it (flag stays False; one CHANGELOG line, reason "doesn't pay at our depth").
3. Undecided after 4000 games -> treat as neutral -> drop (simpler engine, faster nodes).
4. After all decisions: confirm the accepted set at st 0.25, timed, on Actions only (2 games per
   4-vCPU runner), vs versions/v2.py, [0, 20]. H1 -> merge to main as v3.

## Conservative variants (options only, no code changes; pass via --a-opt)
Why: at our depths (2-4 plies at 0.155 s) pruning decisions lean on a material+PST static eval
with no threat detection; deep engines can afford aggressive margins, we may not.
- NMP:  USE_NMP=1 NMP_MIN_DEPTH=4              (null search keeps >= 1 real ply; at depth 3 with
        R=2 it was qsearch only, blind to quiet threats)
- LMP:  USE_LMP=1 LMP_DEPTH=2 LMP_BASE=5        (prime suspect in row 2: at depth 1 and not
        improving it searched only 2 quiet moves with history-only ordering)
- RFP:  USE_RFP=1 RFP_DEPTH=3 RFP_MARGIN=150 RFP_IMPROVING=0
- FUT:  USE_FUT=1 FUT_DEPTH=2 FUT_MARGIN=200    (Heinz-style frontier/extended futility)
- PVS:  no variant (verified exact by A1; keep if neutral-or-better, it is the base for LMR)

## Eval cache: not yet
A1 measured a 25% repeat-evaluation rate (iterative deepening revisits trees) but with the current
4.6 us evaluate() a cache keyed by a recomputed key was slower (35.2k -> 33.0k nodes/s). Revisit
only once evaluate() is heavier (B2's terms), and reuse the key negamax already computes.

## Report (max 10 lines)
one line per feature: screen result, variant result if run, decision; then the timed confirmation.
