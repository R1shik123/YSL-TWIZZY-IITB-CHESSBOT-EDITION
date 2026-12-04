# LOG-A1: architect, lane P1 (search and runtime)

Newest entry first. Decisions are numbered D1-nnn and stay valid until a later entry replaces them.

## 4 Dec 2026 (Fri)

v2 landed on main (58d03af, "v2 P1: core engine", SPRT st=0.25 vs v1: H1, +990 Elo, 150 games).
check_bot 0 FAIL / 0 WARN, validate PASSED, peak 25 MB, bench 609,904 nodes at 57.9k nodes/s (depth 5,
8 positions, deterministic), eval 4.65 us/call, level2 40-0-0. EVALUATION and CONSTANTS: EVAL are B2's
from now on (PLAN.md). Spec for B1: docs/specs/p1-01-phase2.md.

Decisions
- D1-001 Phase 1 depth gate (middlegames >= 4 at 0.25 s) waived for v2: measured middlegames reach
  depth 2-3 because an open middlegame needs ~28k nodes for depth 4 without pruning (0.5 s at 58k n/s).
  Pruning (Phase 2) is the fix; targets moved to Phase 2 (>= 4 after LMR, >= 5 at v3).
- D1-002 Position keys: B1's _key_std (same fields as _transposition_key, en passant "none" = 64) is
  accepted: Python 3.11's hash(None) is address-based, which made bench non-deterministic. Variants
  keep hash(_transposition_key()), whose None is consistent within one process.
- D1-003 Time safety: deadline = min(HARD_STOP * T, T - HARD_MARGIN), HARD_MARGIN = 0.095 s. Unloaded
  the referee measured 0.209 s with the search stopping at 0.175 s (about 34 ms of overhead); under
  overload it reached 0.302 s (would be a loss: kill at 0.30 s). Costs about 11% of Round 1 search time.
  Open question for the organisers (user asked): how many games run at once on the arena laptop?
- D1-004 Phase 2 order changed to front-load the biggest depth gains: NMP, RFP/futility/LMP, PVS,
  LMR+IIR, then aspiration (Vrzina: neutral, may stay off), SEE, speed.
- D1-005 Test modes: node-limited screening only for changes that keep the cost per node (pruning,
  reductions, PVS); anything adding work per node (SEE, ETC, eval terms) is screened by time.
  Apple Silicon: time-based concurrency <= performance cores - 1 (efficiency cores skew time tests).
