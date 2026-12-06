# P2 Texel loop

## Round 0
- `bf100c6`: warm-start tuning, partial steps and per-weight change caps. Self-test correlation 0.979.
- Current main 2000/2000 parity. Driver smoke test relabelled 120 D2 rows and rejected both small-sample fits at the results gate.
## Finals tools (p2-04)
- D1-A fit used 4,881 games and 95,456 positions. Pawn=100 gives N=300, B=322, R=450, Q=984.
- At K=0.00510563, P/N/B/R/Q were 107/321/345/482/1053 cp. 95% game bootstrap intervals were [98,115], [301,342], [328,364], [458,506], [1003,1112]. Tempo was 18 [15,20].
- Atomic 200-game smoke and standard 2-game smoke had zero forfeits. Atomic full check at 1.0 s had 0 FAIL and one Windows memory-measurement warning.
- All six variants passed 500/500 mirrored evaluations. Standard parity 2000/2000. Paired eval benchmark cold/warm changed from 21.625/15.619 to 21.432/15.817 µs/call.
