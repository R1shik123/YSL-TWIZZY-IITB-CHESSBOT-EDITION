# RC1 checklist: Wed 9 Dec 12:00 IST (DRAFT, A3; A1 confirms the numbers)

RC1 is one commit on main. Every step runs on exactly that commit. Record the SHA and the result of
each step in LOG-A3. A step that FAILs stops the release: fix on main, then restart from step 1.
The submission itself is Thu 11 Dec (target 12:00 IST, hard deadline 23:59 IST, one upload).

## 0. Pin
- `git tag rc1 <sha>`; `git show rc1:my_bot/bot.py > runs/rc1.py`; `sha256sum runs/rc1.py` (logged).

## 1. Size and line endings (FAIL = over the limit in any form)
- `python3 -c "d=open('my_bot/bot.py','rb').read(); print(len(d), len(d)+d.count(b'\n'))"`:
  both numbers <= 102,400 (the second is the size after a Windows CRLF checkout), and the first
  <= 100,000 to leave room for release fixes.
- If FastBoard merges: main + FastBoard <= 97,000 bytes (LF) after trimming rejected code.
- `.gitattributes` keeps `*.py text eol=lf` (fa42b47; Git for Windows converts to CRLF by default and
  core/checks.py counts raw bytes).
- After step 3: `unzip -l submission.zip` shows bot.py at the size above.

## 2. Contract checks at every round limit (FAIL = any FAIL line)
- `python tools/check_bot.py` (0.25 s), `--time 0.5`, `--time 1.0`: 0 FAIL.
- `python tools/check_bot.py --long --time 1.0`: 0 FAIL, peak memory < 150 MB (BUILD_SPEC 4c).

## 3. Arena versions: Python 3.11 + requirements.txt (chess 1.11.2, numpy 2.4.4)
- In a 3.11 venv: `python --version` is 3.11.x; `pip install -r requirements.txt`.
- `python validate.py my_bot`, `python validate.py --round 2 my_bot`, `python validate.py --round 3 my_bot`:
  PASSED (full runs, never `--quick`).
- `python make_submission.py`: PASSED.

## 4. Switch audit (FAIL = any mismatch)
- Every `USE_*` equals its last CHANGELOG decision. `NODE_LIMIT is None`, `DEBUG_TT_EVAL is False`.
- `USE_FASTBOARD` matches the Track R go/no-go (same deadline). If on: all TRACK_R gates are logged.
- No `print(` outside comments; bot.py's STATUS docstring matches the switches (it is stale today).

## 5. Determinism and tactics
- `python tools/bench.py`: node count equals the one in RC1's CHANGELOG line.
- `python tools/epd_test.py --nodes 10000`: at least the last accepted main's count (208 on e449d1d).

## 6. Rule changes (finals readiness)
- `python tools/rule_lab.py kit`, then `selftest` and `probes`: PASS.
- `python tools/check_bot.py --long --variant atomic --time 1.0`, same for crazyhouse and antichess:
  0 FAIL (BUILD_SPEC 4b gate).
- `python tools/rule_lab.py run --variants all`: every variant PASS.

## 7. Timing on the referee's clock (FAIL = any time loss, or any move > T + 25 ms)
- Docker (B1's harness): 0.25 / 0.5 / 1.0 s, games to 200 plies. Report max referee time per ply bucket
  (0-60, 60-120, 120-200).
- Cross-OS (A3, Actions windows-latest + macos-latest, max 4 runners, never during A1 confirmation
  runs): check_bot --long + 20 timed games at 0.25 s per OS. Report overhead and max referee time.
- On a FAIL: HARD_MARGIN = worst measured outside-search overhead + 25 ms, then repeat step 7.

## 8. Final A/B (FAIL = not clearly better)
- RC1 vs night-1 base f6f5a05, timed ts2, st 0.25, holdout starts, SPRT [0, 10] (or a game count fixed
  in advance): H1, 0 time losses, 0 crashes or illegal moves.
- For the record: the absolute ladder at 0.25 s (stockfish1500, house level 3 equivalent).

## 9. Docs (viva)
- docs/ENGINE.md and my_bot/README.md complete: team, both members, approach in 5-10 lines, AI tools
  disclosed (Claude chat, Claude Code, Codex), honest numbers from the CHANGELOG.

## 10. Sign-off
- A1 (search and evaluation) and A3 (release QA) each write GO or NO-GO in their LOG.
- NO-GO: RC1 = the last fully passing milestone plus safe fixes only; repeat steps 1-8 on it.
