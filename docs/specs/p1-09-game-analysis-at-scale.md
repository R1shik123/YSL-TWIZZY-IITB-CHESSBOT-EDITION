# p1-09 Stockfish analysis of our games at scale

Owner: B1 (farm), consumers: A1 (search patterns), A2/B2 (evaluation patterns).
Tool: tools/analyze_games.py (A1, tested on 6 games of v3 vs stockfish1500 at 0.25 s).

## First look (6 games, small sample: indicative only)
v3 scored 1/6 against stockfish1500 (the kit says house level 3 plays about even with it).
281 of our moves: average 3.0 win% lost per move; per 100 moves 6.0 inaccuracies, 1.4 mistakes,
0.4 blunders. 77% of the lost win chance is in the middlegame, 20% in the opening, 4% in endgames;
72% comes from quiet moves. So far it looks like slow positional bleeding, not tactical collapse:
the evaluation (A2's lane) is the main suspect. Needs hundreds of games to be sure.

## Task
1. Farm option `--save-pgn`: timed runs keep their PGNs (as a 3-day artifact on Actions; the repo
   is public anyway, games reveal nothing the code doesn't).
2. Collect ~300 timed games at st 0.25, plain Chess960 starts: 150 v3 vs stockfish1500,
   150 v3 vs stockfish1320 (the level-2/3 range we must beat in Round 1).
3. Run `tools/analyze_games.py --depth 12` on them (on Actions shards if slow: one job per PGN
   chunk; the tool is parallel per game). Commit report.md and mistakes.epd under
   docs/analysis/<date>/ (not moves.csv if > 1 MB).
4. Then every candidate search change also reports `epd_test.py --epd docs/analysis/<date>/mistakes.epd
   --nodes 10000 --compare runs/base.py` next to its SPRT line.
Report (max 8 lines): score vs each opponent, the top 5 categories by win% lost, suite size.
