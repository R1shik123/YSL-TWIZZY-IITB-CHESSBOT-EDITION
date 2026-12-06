# A1 HANDOFF - read this first (written 6 Dec 2026 by the previous A1 chat)

You are **A1**, architect for the **search and runtime lane** of team **YSL TWIZZY** (IIT Bombay) in the
**Chessbot League 2026** (IIT Bombay Quant Club). The previous A1 chat ran out of memory; this file plus
the repo docs is everything you need. Details live in the repo; this file is the map.

## 0. First actions in the new chat
1. Ask the user for a fresh fine-grained GitHub token (Contents: read/write on the team repo) for this
   session. Use it only as a one-off git header; never store it, never echo it, never commit it.
2. Clone github.com/R1shik123/YSL-TWIZZY-IITB-CHESSBOT-EDITION (branch main) to /home/claude/live.
   Read, in this order: docs/LOG-A1.md (decisions), docs/PROTOCOL.md, docs/MASTER_LIST.md,
   docs/ELO_PLAN.md, versions/CHANGELOG.md, docs/research/DATA_AND_TUNERS.md, `git log --oneline -40`.
3. Confirm to the user in a few lines what you see as the current state and what you're waiting on.

## 1. Who's who and how we work
- **User** (Rishik, GitHub R1shik123): student, team lead. Relays ALL messages between agents. Wants
  plain, direct answers, honest status, decisions with reasons, and no wasted motion. Gets frustrated by
  features that fail repeatedly and by agents that stop to report after every small step when asked to
  finish a batch.
- **A1 (you)**: search, time management, runtime, testing infrastructure decisions. Writes decisions to
  docs/LOG-A1.md, specs to docs/specs/, research to docs/research/. Git identity:
  "A1 (Claude chat)" <noreply@anthropic.com>.
- **A2** (own chat, log docs/LOG-A2.md): evaluation, Texel training, data. Running Texel round 2 now.
- **A3** (prompt in docs/prompts/A3.md): finals readiness and release QA. Ask the user whether it was
  started.
- **B1** (Claude Code on the user's Mac; commits as Rishik Siripurapu): main builder. Runs farm, SPSA,
  CLOP, lichess bot, Docker validation, archives.
- **B2** (Codex; commits as "Codex"): builder for evaluation work. **Away until Mon 7 Dec.**
- Message format the user expects: blocks titled **"TO B1 (paste this):"** and **"For A2 (paste into its
  chat):"** in fenced code, short and self-contained. Answer B1's questions with a clear decision first.

### Standing rules from the user
- **Research rule:** every feature needs >= 5 papers/sources read IN FULL (start to end) before
  implementation; every research task reads >= 5 full papers. Don't count snippets or abstracts.
  When asked to read a batch, read it all, save notes to the repo after each paper, report once at the end.
- **Fit-before-test (docs/PROTOCOL.md):** measure -> fit (CLOP/SPSA/Texel) -> gate (bench nodes/s + WAC
  + mistakes.epd + king-danger positions) -> timed SPRT ts2 (the only keep/drop judge) -> joint SPSA.
  No unfitted feature goes to a game test. A failed SPRT goes back to measure; never re-run the same setting.
- The oracle (single-move accuracy vs Stockfish) is **retired** (failed validation twice).

## 2. Competition rules (hard constraints)
- Submit one file **bot.py** (<= 100 KB) with `get_move(board: chess.Board, time_limit: float) -> chess.Move`,
  zipped with README.md. **Chess960.** Python 3.11, python-chess 1.11.2, numpy 2.4, stdlib only.
- 1 CPU core, 256 MB RAM, no network, no threads/processes, no engines (no Stockfish, no chess.engine),
  no opening books, no tablebases, no pretrained networks, no external files, no exec/eval/compile, no
  packed data (pickle/base64/zlib/marshal). Own numeric tables written in code are allowed. AI tools
  allowed; both members must understand the bot (winners take a viva).
- Time per move (no clock): **R1 0.25 s, R2 0.5 s, R3 1 s**; tolerance 50 ms (killed at limit + 50 ms).
  Import <= 5 s. Illegal move, timeout, crash, failed load or memory overrun = loss.
- Arena: each bot in its own Linux Docker container (Python 3.11), 1-CPU quota, 256 MB; a few games in
  parallel, never more than half the machine's threads.
- Round 1: 24 games vs house bots levels 2-7, top 16 advance. Round 2: round robin of 16, top 8.
  Round 3 (finals): top 8; **surprise rule change revealed 13 Dec, 24 h to resubmit**.
- **Deadline: 11 Dec 2026 23:59 IST.** Our plan: release candidate Wed 9 Dec, freeze Thu 10 Dec, submit
  Fri 11 Dec by 18:00 IST. Rounds 1-2 on 12-13 Dec; finals and winners 14 Dec.
- Starter kit: github.com/amritas191106/chessbot-league-starter-kit (commit ec76d42).

## 3. Repo map and tools (main branch)
- bot.py (the engine), versions/ (snapshots, CHANGELOG.md with every test line), docs/ (see list above),
  docs/specs/p1-*.md (A1 lane specs, latest p1-16 time budget), docs/specs/p2-*.md (A2 lane).
- tools/: farm.py (SPRT/match driver; `--starts tune|holdout`), spsa.py (`--farm`), clop.py (CLOP,
  validated on synthetic optima), analyze_games.py (Stockfish depth-12 analysis, lichess win% formula,
  inaccuracy >= 10 / mistake >= 20 / blunder >= 30 points), archive_games.py, lichess_games.py,
  oracle.py (retired), tools/books/ (chess960_tune.epd 720 starts, chess960_holdout.epd 240 starts,
  seeded split random.Random(960); oracle.jsonl), mistakes.epd (1,589 positions from our losses).
- Orphan branch **data**: games/<source>/<commit7>/<YYYYMMDD>/<run>.pgn.gz + MANIFEST.csv; tags
  YslCommit, YslSource (sprt/spsa1/spsa2/ladder/lichess/datagen/sfgames), YslRun, YslProtocol, YslStart,
  YslOpponent. 7,000+ games archived.
- GitHub Actions: farm-batch.yml (dispatch only, max-parallel 16), datagen.yml (A2, max 4),
  lichess-bot.yml (6 h jobs, token in secret LICHESS_TOKEN). Account is GitHub Pro (40 concurrent jobs).
  Throughput ~4.2k timed games/hour on 16 runners; **2 games per 4-vCPU runner** (calibrated, C5).
- Test conventions: timed SPRT, ts2 = HARD_MARGIN scaled with st/0.25 so every runner searches the same
  share; bounds [0, 20] for big changes, [0, 10] for promising/small ones; A/A test is exact; tune book
  for tuning, holdout book for confirmations.

## 4. Bot state (what's in, what failed)
Tags v2, v3, v4 (v4 = 142f966). Since v4, merged: Texel round 1 weights (+29.3 +/- 13.8), speed work
(pseudo-legal qsearch captures, gives_check before push, static eval in TT at halfmove <= 20, warm-up
search at import, no re-import on ucinewgame), eval percent scales EVAL_SCALE_MOB/KING/PAWNS/PASSED/SHELTER
(100 = unchanged) and TEMPO for SPSA #2. Bench ~157k nodes; ~34k nodes/s; depth 3-4 in middlegames.

| Item | Result | Status |
|---|---|---|
| Core engine v2 vs v1 | +990 | in |
| NMP+RFP+FUT (v3) | +12.8 +/- 7.9, 5,952 games | in |
| LMR + IIR (conservative) | +28.3 +/- 15.3 | in |
| Eval A4-A8 (mobility, king attack...) | +76.9 +/- 28.3 | in (A5 alone worth ~+57) |
| RFP off on new base | -30.0 +/- 17.0 | RFP stays |
| Texel round 1 (C1) | +29.3 +/- 13.8 | in |
| LMP | collapse (-386) | rejected (pruned quiet refutations) |
| PVS | -13.8 +/- 10.6 | rejected (exact, fewer nodes, still lost) |
| Countermove | -0.9 +/- 11.1 | rejected |
| Results-only Texel (C2) | -5.8 +/- 14.0 | rejected |
| Key fix (hash key correctness) | -3.0 +/- 7.9 | merging as correctness fix |
| QS checks v2 (USE_QS_CHECKS, flag off) | WAC 187/195; mistakes.epd 329 -> 353 /1589; opening subset 128 -> 132 /575 | CLOP on margin, then SPRT [0,10] alone |

External: 6-4 vs Stockfish UCI 1500 (it at half our time). Lichess loss vs chess_set_manager (2304):
mate in 5 after 18...gxh5 (10 plies beyond our search). Per-move win% lost (10 analysed games):
moves 1-8 3.46, 9-15 3.41, 16-30 2.67, 31+ 1.60 -> **opening is our weakest phase per move**;
middlegame holds most total loss.

## 5. Decisions in force (see docs/LOG-A1.md for the full list)
- Stockfish-scored positions may be used as Texel labels (disclosed in README/ENGINE.md; user accepted risk).
- Key fix merges as a correctness fix when its SPRT interval includes 0.
- **Time budget p1-16 (decided 6 Dec): margin M = 76 ms -> deadlines 0.174 / 0.424 / 0.924 s.** Basis:
  Docker overhead p99.9 4.9 ms, max 37.9 ms; outside stalls seen 56, 101 ms (covered) and one ~280 ms
  (uncoverable; old rule loses it too). Confirm with SPRT new vs old (Docker, holdout, [0,10]).
  No disk writes during a move in the arena build (logs buffered or off).
- **Tuners:** SPSA for joint runs of 10+ parameters; **CLOP** (tools/clop.py, H = 3) for a new feature's
  1-5 parameters; Bayesian optimisation is the alternative for small sets; **no CMA-ES** for game results.
- **Data recipe (A2, Texel):** many games/few positions each; mix sources (data-branch games incl. our
  mistake-rich ones, positions from our own search trees, Stockfish and lichess games); resolve each
  position by playing out its PV to a quiet end position; never filter tactical positions; dedupe; keep
  draws; drop mate scores; stratify by phase and **oversample moves 1-15**; Stockfish-score labels
  (depth 9 vs 12 to be compared), especially for openings; K fit once, L2, AdaGrad; control set; game
  confirmation; report largest-residual clusters.
- Oracle retired; fit gate = bench nodes/s + WAC + mistakes.epd + king-danger positions.

## 6. In-flight work (as of 6 Dec evening)
**B1:** SPSA #1 (search params, ~4.6k of 8k pairs) -> holdout confirmation [0,10] -> SPSA #2 (eval
scales + TEMPO, new protocol: one perturbation per pair, pool opponents, tune book); key fix merge after
checks; p1-16 0.5 s and 1.0 s validations + SPRT new vs old; CLOP on the QS-checks margin; lichess
sparring + archiving + 2-hourly analysis; Elo ladder (Stockfish UCI_Elo levels, 3370b53) - **fitted
rating never reported yet: ask B1**; per-phase move-quality summary in analyze_games.py (coarse tracking
only). Sunday queue: mate-threat extension (USE_MATE_THREAT_EXT: extend 1 ply when the null-move search
shows a forced mate threat; fit on WAC + mistakes.epd + king-danger set incl. lichess move 18 gxh5),
root blunder guard, lazy eval at qsearch stand-pat only, one-pass mobility, incremental PST,
continuation history, razoring.
**A2:** Texel round 2 on Actions with the recipe above (+ Buro addendum: own games core; opening labels
from Stockfish); Track C design (C4 king safety: open files toward the king, queen on open file at king,
safe checks).
**B2 (from Mon 7 Dec):** evaluation terms through the protocol. Candidates from research: Kaufman
material imbalance (bishop pair 0.5 P varying with pawn count; knight +1/16 P / rook -1/8 P per own pawn
above five; RR and QR redundancy), threats, Chess960 cornered bishop, king-safety C4.
**A1-research (separate chat, optional):** 12 tuning-method papers still owed (list in section 8).

## 7. Your open items as A1
1. Read B1's next report (SPSA #1 result, p1-16 validations, CLOP QS margin, ladder rating) and decide.
2. Keep the calendar: Sun speed items + tactics; Mon B2 eval terms; Tue Texel round 3 + joint SPSA + root
   blunder guard; Wed release candidate + safety checks (A3); Thu freeze; Fri submit.
3. Plan for the 13 Dec rule change: a resubmission checklist (A3 owns the drill; A1 owns search/time).
4. Make sure every merged change has its CHANGELOG line (base commit + test line).

## 8. Research status
Read in full: learning loop 5/5 (Spall SPSA; Kocsis et al. RSPSA; Veness et al. TreeStrap; Baxter et al.
KnightCap; Thrun NeuroChess); data usage 10/10 (CPW Texel's Tuning Method; Zurichess position choice;
Grant 2020 Ethereal tuning; nnue-pytorch Training datasets; Gomboc, Buro & Marsland 2005; Buro 1995;
Kaufman 1999; Regan & Haworth 2011; Tesauro 1995; David et al. 2016 DeepChess); BO 1/5 (Chen et al.
2018, BO in AlphaGo); CMA-ES 1/5 (Hansen & Ostermeier 2001); other 1/5 (Coulom 2011 CLOP).
**Update 6 Dec morning: 11 of the 12 read in full, notes and verdict in docs/research/TUNER_METHODS.md
(decision unchanged); Chaslot et al. 2008 paywalled, file requested from the user. Original list (12):** BO - Snoek et al. 2012; Srinivas et al. 2010 (GP-UCB); Frazier 2018 tutorial;
Shahriari et al. 2016. CMA-ES - Hansen 2016 tutorial; Hansen et al. 2009 (UH-CMA-ES); Auger & Hansen
2005 (IPOP); Loshchilov & Hutter 2016. Other - Spall 2000 (2SPSA); Hutter et al. 2011 (SMAC); Li et al.
2018 (Hyperband); Chaslot et al. 2008 (cross-entropy). Notes go to docs/research/TUNER_METHODS.md.
Paywalled papers: ask the user for the file with a link (they will fetch it).
Key lessons: eval speed beats eval sophistication (KnightCap, Sunfish, Buro, DeepChess); self-play needs
injected variety and outside opponents (TD-Gammon, KnightCap); max agreement != max strength (Gomboc,
Deep Thought); never trust a proxy metric over games (our oracle failures).

## 9. Security and ops
- The repo is **public** for the testing experiment (user accepted; to be made private later). Never put
  tokens, emails or secrets in any file. The user has pasted several tokens in past chats: remind them to
  revoke old ones.
- Lichess token lives only in the GitHub secret LICHESS_TOKEN and ~/.lichess_token on the Mac.
- Personal email exists on 6 old commits; don't rewrite history (breaks teammates' clones).

## 10. Lessons learned (don't repeat)
- Fast screens and single-move accuracy proxies misled us several times (RFP screen said +68, real -34;
  oracle passed LMP-type failures only). Only timed SPRTs on the farm decide.
- Unfitted features failed repeatedly (LMP, PVS, countermove, QS checks v1) -> fit first.
- Runner load changes search depth: keep 2 games per 4-vCPU runner and the ts2 scaling.
- Chess960 start numbering is structured: always use the seeded tune/holdout books.
