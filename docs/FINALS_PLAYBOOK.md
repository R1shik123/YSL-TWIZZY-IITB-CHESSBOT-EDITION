# FINALS PLAYBOOK: 13 Dec rule change, 24 hours to resubmit (DRAFT, A3)

The rule arrives as a new core/variants.py. We get 24 hours to adapt and ONE resubmission; the finals
on 14 Dec play at 1.0 s per move. T0 = the moment the rule is revealed. Status: draft for A1's
review; the full rehearsal (A3 deliverable 1e) replaces the estimates with measured times.

## Roles
- User (Rishik + teammate): relays messages, runs commands on the laptops, uploads the zip.
- A3: drill lead. Rule check, release QA, this playbook, the go/no-go list.
- A1: decides every search change (A2's lane is covered by A1). B1 builds search, B2 builds
  evaluation presets and runs fit_values.py.

## Which switches fall back to python-chess (checked on p1/fastboard 3c9d43c)
STANDARD = `type(board) in (chess.Board, FastBoard)`, set per search from the referee's board. Any
other class, even one that only changes how a game ends, runs the generic rules mode.

| Switch | Gate | Under a new rule |
|---|---|---|
| FastBoard | get_move: `type(board) is chess.Board` | off: python-chess board |
| QS checks | `USE_QS_CHECKS and ... and STANDARD` | off |
| SEE (ordering and qsearch pruning) | `USE_SEE and STANDARD` | off |
| RFP, razoring, null move, futility, LMP | `prune_ok = ... and STANDARD` | off |
| Threat ordering | `USE_THREAT_ORDER and STANDARD` | off |
| Correction history (p3-01) | STANDARD (spec) | off |
| LMR | not gated (`board.gives_check` in variants) | on |
| TT, killers, history, capture history, TT_KEEP | rule-agnostic | on |
| Draw guard, terminal scores | `board.outcome()` | on, rule-aware |
| evaluate() | king terms guard `king() is None` | on; variant presets once p2-04 lands |

Measured cost (A3, 6 Dec, main afa8f8b): a custom rule, ANY custom rule, costs about 190 Elo today.
- Method: `lab-plain` = a chess.Board subclass with standard rules. A copy of main with
  `STANDARD = False` reproduces main on a lab-plain board exactly (same move, score and node count on
  3 positions), so it was played against main on normal rules: 0.25 s, real referee, 51 games.
- Result: +10 =6 -35, score 25.5%, Elo -186 (95%: -308 .. -96); 0 failures; slowest move 0.201 s.
- Why: the same depth-5 search costs 4.1x and 3.2x the nodes in two middlegames (41,932 vs 10,311;
  58,889 vs 18,640), 1.1x in a rook ending.

### Which gates stay sound, per kind of rule change (A1 decides per rule on 13 Dec)
Kinds: ENDINGS = how games end changes, moves and board state as in chess (stalemate wins, a target
square wins, bare king loses). MOVES = which moves exist changes (filters such as no castling or
compulsory capture; new move shapes; new capture mechanics such as atomic). STATE = the board carries
extra state (check counters, pockets and drops).

| Gate | ENDINGS | MOVES | STATE |
|---|---|---|---|
| FastBoard | off | off | off |
| SEE (ordering, QS pruning) | sound unless a capture can end the game | sound for plain filters; off for compulsory capture, new capture shapes, atomic | sound for counters; off with pockets |
| QS checks (fast gives_check) | sound | sound for plain filters; off for new move shapes | sound for counters; off with drops |
| RFP, futility, razoring, LMP | off if a quiet move can end the game; sound if new endings follow only a check or a capture | sound for filters and new shapes; off under compulsory capture | off with drops, or when one check can end the game |
| Null move | off when stalemate or zugzwang decides games | sound; off under compulsory capture | sound |
| Threat ordering (off today) | sound | off | sound for counters; off with drops |
| `_key_std` keys | sound | sound | off: `_key_any`, and the class's `_transposition_key` must include its state |
| Draws hard-coded in the search (repetition, 50-move, 200-ply) | off if the class overrides those rules | sound | sound |
| qsearch stand-pat (NOT gated today) | sound | wrong under compulsory capture | sound |
| LMR (NOT gated today) | risky if a quiet move can end the game | sound | risky with drops |
| Correction history, TT, killers, history, capture history, TT_KEEP, IIR, aspiration, mate-distance pruning | sound | sound | sound |

How to classify the organisers' class (read it in the first half hour):
- MOVES if it overrides generate_legal_moves, generate_pseudo_legal_moves, is_legal, is_pseudo_legal,
  push or generate_castling_moves.
- ENDINGS if it overrides outcome, is_variant_end / win / loss / draw, is_checkmate, is_stalemate,
  is_insufficient_material, is_repetition or is_fifty_moves.
- STATE if it adds attributes or FEN fields, or overrides _transposition_key, copy or _push.

Proposal for A1 (before the freeze, about 0.6 KB): replace the single STANDARD flag with three
capability flags (moves, endings, state), all True only for an exact chess.Board, plus a
`RULE_GATES` dict filled per rule on 13 Dec. Each gate reads the flags in the table, and qsearch
stand-pat gets the compulsory-capture gate. Then the finals adaptation is a two-line change with
a tested code path instead of new code written under time pressure.

### Setting the gates on 13 Dec (p3-03, on p1/trim)
After classifying the rule, A1 sets `RULE_GATES["NAME"] = bits` (1 moves as in chess, 2 endings as in
chess, 4 no extra state; see docs/specs/p3-03-rule-gates.md). Lab rules as examples: lab-plain 7,
lab-stalematewin 5, lab-doubleknight 6, lab-5check 3 (its new ending follows a check), lab-forcedcapture
4. A class not in RULE_GATES gets RULE_BITS (0 or 2: A1 decides after Tuesday's pricing).

### Tuesday night: pricing the gates (proposal, fixed game counts, estimates not SPRTs)
- Farm, standard chess (fastchess, st 0.25, ts2, holdout starts, 1,000 games each): copies of main
  where a chess.Board gets bits B instead of 7 (`sed 's/bits = 7 if STANDARD/bits = B if STANDARD/'`),
  vs main, for B = 0, 2, 3, 5, 6. Prices the unknown-rule default (0 vs 2) and the cost of a STATE (3),
  ENDINGS (5) and MOVES (6) rule.
- Lab rules (A3's variant runner, match.py shards on Actions, max 4 runners, 200 games each at 0.25 s,
  0 failures required): the rule's bits vs 0 for lab-stalematewin (5), lab-doubleknight (6),
  lab-5check (3) and lab-plain (7, and 2); lab-forcedcapture 4 vs 5 (stand-pat gate on vs off).
  Bot copies set the dict with `sed 's/^RULE_GATES = {}/RULE_GATES = {"NAME": BITS}/'`.

## Timeline (hours after T0)
| When | Who | What |
|---|---|---|
| 0:00-0:30 | User, A3 | Copy the organisers' variants.py into core/ on a `finals/NAME` branch. `python tools/rule_lab.py selftest --variants NAME` must PASS before any bot test (a broken rule class is not a bot failure: report it to the organisers). Read which Board methods it overrides. |
| 0:30-1:30 | A3 | Safety baseline on the submitted bot: `python tools/check_bot.py --long --variant NAME --time 1.0` and `python validate.py --round 3 --variant NAME my_bot`. Probes in the style of rule_lab for the new rule (does the bot take an immediate win under it?). |
| 1:30-6:00 | B2, A3 | `fit_values.py gen NAME` (fast self-play) then `fit`: piece values for the rule. A1 classifies the rule (moves changed / endings changed / counters) and decides which gates to lift. |
| 6:00-14:00 | B1, B2 | Build presets and search changes behind `board.uci_variant == NAME`. Variant runner on Actions (tools/match.py shards, pooled LLR): new vs submitted bot under `--variant NAME`, plus vs level1/level2. |
| 14:00-18:00 | A3 | Release QA subset: RC1 checklist steps 1, 2 (with `--variant NAME`), 3, 7 (1.0 s). |
| 18:00-20:00 | User | `python make_submission.py --round 3 --variant NAME`, rename the zip, upload. At least 4 h before the deadline. |
| 20:00-24:00 | all | Buffer. No changes after the upload. |

## Resubmission steps (exact)
1. `cp <organisers' variants.py> core/variants.py` (local testing only: the arena uses its own copy).
2. `python tools/rule_lab.py selftest --variants NAME`: PASS.
3. `python tools/check_bot.py --long --variant NAME --time 1.0`: 0 FAIL.
4. `python validate.py --round 3 --variant NAME my_bot` (Python 3.11 venv): PASSED.
5. `python make_submission.py --round 3 --variant NAME`: PASSED; bot.py bytes <= 100,000 (LF).
6. Rename the zip to the team name; one member uploads it; log the SHA in LOG-A3.
7. From a fresh clone, validate the uploaded zip once more:
   `python validate.py --round 3 --variant NAME <zip>`.

## Before 13 Dec (open items)
fit_values.py (1c), variant runner on Actions (1d), full rehearsal with timings (1e), the presets spec
for B2 (1b), and the variant runner by Tue 12:00 IST for the pricing runs.
