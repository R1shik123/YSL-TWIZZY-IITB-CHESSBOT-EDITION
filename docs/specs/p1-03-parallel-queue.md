# p1-03 Keep coding while the machine runs SPRTs: one branch, all of Phase 2 behind flags

Owner: B1      Branch: p1/phase2 (from the NMP branch; rebase onto main if NMP is rejected)
Why: timed SPRTs need the CPU to themselves (3 performance cores here), so B1 should never wait
for one. Writing code costs no CPU; tests queue up and run back to back. Every UPPERCASE flag is a
UCI option, so each bundle is tested as an A/B of flags on the SAME file (no branch juggling).

## While an SPRT is running (no CPU-heavy commands: no bench/check_bot/epd_test/depth_screen)
Implement, in this order, each behind its existing flag with default False, exactly as BUILD_SPEC
Appendix B/C describe (static eval at every non-check node is shared by RFP, NMP and futility):
1. Row 2: RFP + futility + LMP (USE_RFP, USE_FUT, USE_LMP) with STATIC[ply] and `improving`.
2. Row 3: PVS (USE_PVS): null-window for moves after the first, re-search on fail-high.
3. Row 4: LMR + IIR (USE_LMR, USE_IIR): LMR table from on_options_changed(); quiets only.
4. Row 7: SEE (USE_SEE): Appendix C `see()`, only when attacker worth > victim; qsearch skip
   and "losing captures last" ordering. Add the 8 Appendix C cases to `bench.py --selftest`.
5. Row 6: aspiration windows (USE_ASP): ASP_WINDOW, widen x4 per fail, full window after 3.
6. BUILD_SPEC 4b generic rules mode: in negamax AND qsearch, `if not STANDARD and
   board.is_variant_end(): return terminal_score(board, ply)`; NMP/RFP/FUT/LMP/SEE only when
   STANDARD; drops (`m.drop`) ordered as quiets with attacker type = m.drop. (Known gap from
   A1's review: qsearch currently stands pat after an atomic king explosion or a king reaching
   the hill.)
7. BUILD_SPEC 4a root draw guard (keep root scores of the last finished iteration).
8. docs/ENGINE.md, search chapter (viva): one paragraph per technique, why, measured gain.
Light checks only while an SPRT runs: `python -m py_compile my_bot/bot.py` and
`python tools/bench.py --selftest` (a few seconds).

## Between SPRTs (machine free)
Flags-off check: with every new flag False, `bench.py` must give exactly the node count of the
last accepted version (NMP accepted: 502242 at depth 5). Then run check_bot, epd_test, depth_screen.

## The SPRT queue (each one starts the moment the previous decides)
Flags already accepted = ACC (e.g. USE_NMP=1). The file under test is the same for A and B.
| test | A | B | mode |
|---|---|---|---|
| row 2 | ACC + USE_RFP=1 USE_FUT=1 USE_LMP=1 | ACC | time, screen (see below) |
| row 3 | ACC + USE_PVS=1 | ACC | `--nodes 10000 --concurrency 8` |
| row 4 | ACC + USE_LMR=1 USE_IIR=1 | ACC | `--nodes 10000 --concurrency 8` |
| row 5 | ACC (all accepted) | versions/v2.py | `--st 0.25 --elo1 20`, nothing else running |
| row 6 | ACC + USE_ASP=1 | ACC | time, screen |
| row 7 | ACC + USE_SEE=1 | ACC | time, screen |
| row 9 | ACC | versions/v2.py | `--st 0.25 --elo1 20` -> v3 |
Command shape: `python tools/sprt.py --a my_bot --b my_bot --a-opt USE_NMP=1 --a-opt USE_RFP=1 ...
--b-opt USE_NMP=1 ...`. After a bundle is accepted, set its flag's default to True in bot.py
(commit), so `my_bot` defaults always equal ACC.

Time screens, faster: `--st 0.1 --elo1 20` plus `--a-opt HARD_MARGIN=0.03 --b-opt HARD_MARGIN=0.03`
on BOTH engines (the 0.095 s margin would leave only 5 ms at 0.1 s; fastchess still allows
st + 50 ms). That is 2.5x more games per hour than 0.25 s; rows 5 and 9 confirm at the real 0.25 s
with the real margin. Let the current NMP run at 0.25 s finish as it is.

## Acceptance and report
Each SPRT line + flags-off bench check + epd_test compare. Report after rows 2, 4, 5 (max 15 lines).
