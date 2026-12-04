# CHANGELOG (one line per bundle: kept or rejected, with the test that decided it)

v2 P1: core engine (ID alpha-beta, qsearch, TT, ordering, draws, tapered PST eval, forced move, NODE_LIMIT + tunables, bench.py) (SPRT st=0.25 vs v1: H1, Elo +990, 150 games; level2 40-0)
p1-01 B: HARD_MARGIN = 0.095 s (deadline min(70%, limit - 0.095)); safety fix, no SPRT. Referee slowest at 0.25 s: 0.172 s alone, 0.250 s under 8-way load
