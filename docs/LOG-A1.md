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

### 4 Dec, A1 deep review of v2 (sandbox: Python 3.12, 1 core)
- Reproduced bench exactly (609904 nodes, deterministic); 69.7k nodes/s here vs 57.9k on B1's Mac.
- Profile, 3 middlegames depth 5: python-chess move generation 31% (generate_legal_moves cumulative),
  evaluate 18% (4.7 us/call), push 15%, is_check/checkers 6%, order_moves 6%, insufficient-material 3%.
- D1-006 BUG (fixed by p1-02): mates delivered by the move reaching halfmove 100 or ply 200 were scored
  as draws (referee scores the mate first). Prototype fix verified on both FENs, bench nodes unchanged.
- D1-007 Insufficient-material guard (pawns|rooks|queens present -> skip the call), standard boards:
  +3-4% nodes/s, identical nodes.
- D1-008 Staged move generation (S5) prototyped: TT move, captures+queen promotions, killers, quiets.
  Only ~1% faster at v2 (double generation at all-nodes eats the savings at cut-nodes). Deprioritized;
  re-measure after PVS/LMR, when null-window cut nodes dominate.
- D1-009 Capping check extensions at ply < 2*root_depth changed nothing at depth 5 (identical nodes):
  not needed now.
- D1-010 Referee overhead: Linux sandbox 4 ms (slowest 0.179 s vs internal 0.175 s); B1's Mac 34 ms.
  Platform-dependent, so HARD_MARGIN = 0.095 stays (covers ~145 ms of overhead incl. tolerance).
- D1-011 NMP default R: Heinz (1999, CPW "Depth Reduction R"): R=2 below depth 7, R=3 above; fixed R=3
  is aggressive at our depths. NMP lands with NMP_BASE = 2, then A/B NMP_BASE=3 vs 2 by option.
- Known gap for Phase 4b: qsearch stands pat on a position whose game already ended by variant rules
  (atomic king explosion, king of the hill), so 4b must add the is_variant_end() check to qsearch too.
