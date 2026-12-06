# Using our games + choosing tuners (A1, 6 Dec) - sources read in full
Data: CPW Texel's Tuning Method (Osterlund); Zurichess "Choosing positions for TTM"; Grant 2020 "Evaluation
& Tuning in Chess Engines" (Ethereal); nnue-pytorch wiki "Training datasets"; Gomboc, Buro, Marsland 2005
"Tuning evaluation functions by maximizing concordance". Tuners: Coulom 2011 CLOP; Hansen & Ostermeier
2001 CMA-ES; Chen et al. 2018 BO in AlphaGo (+ earlier: Spall, RSPSA, TreeStrap, KnightCap, NeuroChess).

## Data recipe (Texel rounds, A2)
1. Many games, few positions per game (Grant: many positions from one game lowered dataset quality).
   Hyper-bullet self-play with aggressive adjudication; our archive (data branch) + datagen + lichess.
2. Mix sources: own games, positions from random walks inside our search trees (Grant used Laser's;
   TreeStrap), Stockfish games. Chess960 data is MORE diverse: Ethereal's FRC set gave gains even for
   standard chess.
3. Resolve each sampled position: deeper search, apply its whole PV, train on the quiet end position
   (Grant), or depth-1 + qsearch PV leaf (Zurichess). Never filter out noisy/tactical positions
   (Texel +39.4 when that filter was removed; Zurichess -23..-49 when captures were dropped).
   Dedupe; keep draws; drop mate scores.
4. Stratify: Gomboc's unbalanced categories distorted king-safety weights until a stratified sample was
   used. Stratify by phase and OVERSAMPLE moves 1-15 (our worst phase per move).
5. Fit K once; L2 loss (Ethereal: L1 failed); AdaGrad with exact gradients from traced coefficients.
6. Control set + game confirmation: maximum agreement is not maximum strength (Deep Thought, Gomboc:
   best weights came before the agreement peak).
7. Study the largest residuals / disagreements for missing eval terms (Osterlund, Gomboc).
8. nnue-pytorch: "better evaluations don't always give better results" (quality vs learnability); label
   depth is chosen empirically (depth 9 was their sweet spot) -> try Stockfish depth 9 vs 12 labels.

## Tuner choice
- 10+ parameters jointly (search margins, eval scales): SPSA as specified (p1-13 + Kocsis changes).
- 1-5 parameters of a NEW feature: CLOP (weighted quadratic logistic regression on win/loss, discard
  samples confidently worse than the mean, H = 3; beat SPSA*, RSPSA, CEM, UCT on smooth problems; one
  game pair per sample; overhead negligible) - or GP Bayesian optimisation as in AlphaGo (50 games per
  point, Bernoulli noise passed to the GP).
- CMA-ES: not for game results. Rank-based selection needs reliable rankings; full adaptation needs
  10n-100n^2 evaluations, each a noisy match here; CLOP's author found UH-CMA-ES ill-suited to win-rate
  tuning. Only sensible for smooth deterministic objectives, where Texel's gradients already exist.

## Further sources read in full (6 Dec)
- Buro 1995 (JAIR, Logistello): logistic regression on W/D/L beat discriminant methods. Games with
  MISTAKES are needed: strong players keep key features constant, so their weights come out too small.
  Labels from results are least reliable in the opening -> use engine-score labels there. Simpler, faster
  eval beat a more expressive, slower one.
- Kaufman 1999 (material imbalances, 300k games >= 2300): count an imbalance only if it persists 6 ply,
  >= 200 games per cell. Candidate terms: bishop pair ~0.5 P (less with many pawns, more with few);
  knight +1/16 P and rook -1/8 P per own pawn above five; RR and QR redundancy (later Rybka/Komodo tests).
- Regan & Haworth 2011 (intrinsic ratings): move-quality vs a strong engine tracks Elo smoothly; compress
  score differences as the advantage grows (our win% scale does). Use for coarse tracking per version and
  phase only; our oracle showed it can't separate close versions.
- Tesauro 1995 (TD-Gammon): self-play in a deterministic game needs injected variety (random start
  positions, or move choice from a distribution); without it self-play explores a narrow slice and can
  settle on a self-consistent bad strategy. Relative accuracy (ranking sibling moves) matters more than
  absolute accuracy. "Lesson and practice": short sessions vs stronger opponents between self-play.
- David, Netanyahu, Wolf 2016 (DeepChess): pairwise training (a position from a won game vs one from a
  lost game) turns 3.9M positions into ~10^12 pairs; 10 random positions per game, none from the first
  5 moves, none where the move played was a capture. Their net was 4x slower than Falcon's eval and only
  equal at equal time; with 4x time it was +96 Elo -> eval speed is the bottleneck. (Networks are banned
  for us; the ranking objective and sampling rules transfer.)

## Data-usage reading COMPLETE (10/10): Texel CPW, Zurichess, Grant, nnue-pytorch datasets, Gomboc et al.,
## Buro, Kaufman, Regan & Haworth, Tesauro, David et al. Method papers still owed: BO 4, CMA-ES 4, other 4.

Tuner reading continued in docs/research/TUNER_METHODS.md (12-paper batch, 6 Dec): decision unchanged;
if BO is ever used, KG/KGCP acquisition rather than EI (noise).
