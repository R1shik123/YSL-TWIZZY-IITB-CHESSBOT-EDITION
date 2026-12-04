# p<lane>-<nn> <feature name>

Owner: B1 | B2      Flag / constants: `USE_X = True`, `X_MARGIN = 90`      Depends on: <ids>
Evidence: <source and what it measured; FEATURES.md id>

## Exact behaviour
<where (function, section), conditions, pseudo-code; every number named>

## Must not
<what this change may not touch or break>

## Acceptance
- `python tools/check_bot.py`: 0 FAIL
- `python tools/bench.py`: node count <changes | identical (speed-only)>, nodes/s reported
- Screen: `python tools/sprt.py --b runs/base.py --nodes 3000 --adjudicate --elo1 10` -> H1
- Confirm (if it touches time, endgames or is a bundle end): `--st 0.25` -> H1

## Report (max 6 lines)
branch, commit, bench before/after, SPRT lines, anything surprising
