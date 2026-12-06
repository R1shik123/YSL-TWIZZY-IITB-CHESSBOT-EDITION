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

Cost: generic mode drops all pruning, so the bot is weaker under ANY new rule. To be measured in the
rehearsal: a `lab-plain` rule (a chess.Board subclass with standard rules) against standard play.
If the loss is large, A1 decides per rule which gates may be lifted (for example, SEE and RFP for a
rule that only changes how games end; never FastBoard, which hard-codes standard moves and endings).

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
fit_values.py (1c), variant runner on Actions (1d), full rehearsal with timings (1e), the `lab-plain`
cost measurement, and the presets spec for B2 (1b).
