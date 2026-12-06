# LOG-A3: architect, lane P3 (finals readiness and release QA)

Newest entry first. Decisions are numbered D3-nnn and stay valid until a later entry replaces them.
A3 has no builder: hands-on work happens in A3's sandbox; only tested tools and docs are pushed.
A3 never edits my_bot/bot.py (search and eval changes go to A1/A2 as specs or numbers).

## 6 Dec 2026 (Sun), night: p3-03 rule gates implemented

- A1 approved the capability flags. A3 wrote them on p1/trim (b8def11), patch A3-rule-gates-on-p1-trim,
  spec docs/specs/p3-03-rule-gates.md, +813 bytes. chess.Board unchanged: bench 140811, and identical to
  the base with each of 12 switches flipped. A plain subclass with bits 7 searches node-for-node like
  chess.Board. Compulsory capture: QS -111 with the stand-pat gate, +789 without. Probes PASS,
  check_bot (lab kit) 0 FAIL.
- Open for A1: RULE_BITS 0 (LMR off too: about 11x the nodes to depth 5) or 2 (LMR on, like the old
  generic mode: about 4x). Tuesday-night pricing plan in docs/FINALS_PLAYBOOK.md.
- Codex: A1 queued the fair re-test. If positive, port with the alpha-store fix (D3-005).
- A3 owes the variant runner (1d) by Tue 12:00 IST for the lab-rule pricing runs.

## 6 Dec 2026 (Sun), evening: cost of the generic rules mode, gates per rule kind, Codex A/B

- lab-plain rehearsal on main afa8f8b: a copy with `STANDARD = False` (verified identical to main on a
  lab-plain board) vs main, 0.25 s, 51 games: +10 =6 -35, 25.5%, Elo -186 (95%: -308 .. -96),
  0 failures. Same depth-5 search: 3.2-4.1x the nodes in middlegames. Gate table per kind of rule
  (ENDINGS / MOVES / STATE), a classification checklist and the capability-flag proposal are in
  docs/FINALS_PLAYBOOK.md. lab-plain added to tools/lab_variants.py (selftest PASS).
- Codex A/B (night 2, H0 -29.2 +/- 17.1): the quiescence table key is correct (it includes
  `USE_QS_CHECKS and qply == 0`, search ply, both clocks and game ply), so A1's guess is ruled out.
  The test itself was confounded: night-2's config ran versions/codex_1206.py with its own switches
  (USE_SEE, USE_ASP, USE_QS_CHECKS all False) against main b2f08f2 with all three on (night 1: +123.3,
  +16.1, +10.2). Secondary: the table stores fail-soft UPPER bounds after window-dependent pruning
  (delta pruning, the QS-check margin), which are too tight when reused at a lower alpha.
- D3-005 An A/B against an outside bot sets every shared switch to main's values (options), or ports
  the outside ideas onto main as flags. Otherwise it measures the switches, not the ideas.
- LMP with checks exempt (A3's Bingoat-derived item 1): H0 -49.6 +/- 24.3 at 620 games, despite WAC
  227 vs 208. WAC stays a screen, never a judge (A1).
- RC1 step 1 now also requires main + FastBoard <= 97,000 bytes after trimming.

## 6 Dec 2026 (Sun), afternoon: FastBoard review, RC1 checklist, finals drill

- A1 applied A3's patch as 8520bbf. p3-01 now carries A1's Amendment 1 (PAWN_HASH key, no update on
  aborted searches or mate scores, mate bounds, 1.2 KB budget).
- Review of p1/fastboard 3c9d43c (A3 sandbox, Python 3.12, USE_FASTBOARD=1). Checked, no risk found:
  root conversion (copy + class swap; the referee board is never touched); repetition seeding
  (_key_fast caches _key_std, history popped with python-chess's own pop); variant fallback (fast
  path only when `type(board) is chess.Board`; rule_lab probes 11/11 PASS with FastBoard on); the
  returned move is checked against the referee board's legal_moves; memory +9 MB (55 -> 64 MB peak,
  0.5 s self-play; memo capped at 16,384 positions); a fault injected at 80% of the budget still
  answers on time (TT shared, same move at 0.25 s).
  Risks (sent to A1): bot.py is 99,919 bytes LF but 102,568 with CRLF (over 102,400; no
  .gitattributes); a fast answer rejected after the search makes the fallback play the first
  generated legal move (tested: Ng5 twice) and the fallback flag is wiped; Dolos not run (its native
  build needs nodejs.org, blocked in A3's sandbox); 1.09x on x86 for 18.6 KB.
- docs/RC1_CHECKLIST.md and docs/FINALS_PLAYBOOK.md drafted (A1 to confirm the numbers).
- Codex A/B (night 2, lane T) not finished yet; A3 looks at it only if it ends H0.

## 6 Dec 2026 (Sun): A1's requests (a)-(c); rule lab tested

(a) WAC screen on merged main e449d1d (SEE, QS checks, aspiration on). tools/epd_test.py, all 300
positions, 10k nodes, fresh import per position, one sandbox core. Variants were sandbox copies only.
| bot | solved | mean depth |
|---|---|---|
| main e449d1d | 208/300 | 8.4 |
| USE_LMP=1 as written | 204/300 | 9.2 |
| USE_LMP=1, checking moves never pruned (`gives_check(board, m, cinfo)` before `continue`) | 227/300 | 9.2 |
| USE_TT_KEEP (A3's version: at UPPER nodes keep `old[4]` when the key matches) | 208/300 | 8.4 |
On 5 Dec (SEE off) the same screen gave main 187, LMP 173, LMP + checks 201. The check exemption is
the whole difference for LMP. TT_KEEP is neutral on tactics. B1's implementation (b2f08f2) gives the
same numbers: B1's commit reports LMP 227 and TT_KEEP 208, and A3 re-ran B1's TT_KEEP: 208/300.
- Push from A3 failed (403: the token can read the repo but not write). This entry reached main as a
  patch applied by the user.

(b) docs/specs/p3-01-pawn-correction-history.md (USE_CORR; 5 sources; CLOP: CORR_WMAX, CORR_LIMIT,
CORR_PCT). (c) docs/specs/p3-02-capture-history.md (USE_CAPT_HIST; CH_DIV). Both for B1, A1 decides.
- D3-003 A3's specs for other lanes use the p3-* namespace and name the owning lane and builder in
  their header.

1a, rule lab (tools/lab_variants.py + tools/rule_lab.py):
- Four invented rules, TEST ONLY, each a different python-chess hook: lab-stalematewin (how a game
  ends), lab-forcedcapture (move filter), lab-5check (re-parameterised python-chess variant),
  lab-doubleknight (a new move shape: non-capturing double knight jump).
- `rule_lab.py kit` builds runs/rulelab/: a kit copy whose core/variants.py has the four rules
  appended, the way the finals rule will arrive. The repo's core/ is never edited.
- selftest PASS: legal_moves, is_legal, brute-force king safety, push/pop and copy() agree on about
  23k random positions over the four rules.
- probes PASS on e449d1d at 0.25 s: takes the stalemate win 3/3, avoids stalemate under standard
  rules 3/3, gives the winning fifth check 3/3, finds the only legal double-jump block, plays the
  forced capture.
- Bug found in my own rule, not in the bot: python-chess's generate_castling_moves() calls
  is_variant_end(), which recursed in lab-stalematewin. Fixed with a re-entrancy guard.
- D3-004 Finals playbook step: run `python tools/rule_lab.py selftest --variants NAME` on the
  organisers' class BEFORE testing the bot, so a broken rule class is never taken for a bot failure.
- Next: `rule_lab.py run --variants all` (games through the referee, about 25 min at 0.25 s on one core).

## 5 Dec 2026 (Sat): start, plan

- D3-001 Token: used only as a one-off git header when pushing, never stored. Before the A3 brief
  existed, a copy sat in a sandbox file for about an hour on 5 Dec; it was deleted and never committed.
- D3-002 A3 takes over p2-04 (fit_values.py, variant presets) from A2. A2: nothing more is needed
  from you on p2-04. A3 does not edit EVALUATION: preset changes reach B2 as a spec, with numbers
  from fit_values.py.

Plan (brief order; dates are targets):
| # | Deliverable | Status |
|---|---|---|
| 1a | generic rules mode under every shipped variant + invented rules | rule lab built; selftest and probes PASS; referee runs next |
| 1b | eval presets per variant behind board.uci_variant, generic fallback | spec for B2 after 1c (start: RESEARCH 5 values, already in p2-04) |
| 1c | tools/fit_values.py: piece values for a new rule in under 1 hour | Mon 7 |
| 1d | variant runner on Actions (match.py shards, farm.py LLR; max 4 runners) | Mon 7 |
| 1e | rehearsal of a surprise rule + docs/FINALS_PLAYBOOK.md | Tue 8 |
| 2a | cross-OS timing on windows-latest / macos-latest (check_bot --long, 0.25 s games) | Tue 8, outside A1/A2 confirmation runs |
| 2b | release checklist + make_submission.py dry runs on Linux / Windows / macOS | Wed 9 |
| 2c | docs/ENGINE.md + my_bot/README.md complete and honest for the viva | Wed 9 |
Note for 2c: bot.py's STATUS docstring is stale (it says LMR, IIR and eval A4-A8 are off; all are on).
That text is B1's; flag it before the freeze.
