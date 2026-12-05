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
