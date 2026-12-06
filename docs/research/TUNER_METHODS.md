# Tuner methods: 12 papers read in full (A1, 6 Dec) - does any change the tuner decision?

Decision under review (D1-070): SPSA for joint runs of 10+ parameters; CLOP (tools/clop.py, H = 3) for a new
feature's 1-5 parameters; GP Bayesian optimisation the alternative for small sets; no CMA-ES on game results.
Our regime: the objective is a win/draw/loss outcome (Bernoulli-like noise, effects of 1-30 Elo = 0.1-4% score),
~4.2k timed games/hour on 16 runners (~8.4k on 32), 2 games per runner, paired starts, days not weeks.
Rule: notes in our own words; every paper read start to end.

## Background (read in full earlier, re-checked 6 Dec from the user's uploads)
- Coulom 2011, CLOP. Local quadratic logistic regression of win rate; weight w_k(x) = exp((q_k(x) - mu_k) /
  (H sigma_k)), the overall weight the minimum over all iterations (never increases), iterate until the total
  weight stops falling; mu_k = logistic mean of the outcomes, sigma_k = posterior sd of that MEAN; next sample
  drawn from w; recommendation = weighted mean of samples (robust when the Hessian isn't negative definite).
  H = 3 good everywhere; optimal asymptotic simple regret O(N^-2/3). Beat SPSA* (hand-tuned gains), RSPSA,
  two CEM variants and UCT on smooth problems; UH-CMA-ES "not designed for this", left the box. Assumes no
  local optima; handles noise, not multimodality. Weak on step functions.
  Our tools/clop.py differs in two details: sigma is the per-sample sd of q(x) (wider in sparse regions ->
  behaves like a somewhat larger H, more inward bias), and weights are recomputed each refit rather than
  kept non-increasing. Synthetic check passed (0.40/-0.60/0.00 -> 0.40/-0.53/-0.03, 640 samples); no change
  before submission, noted for after.
- Hansen & Ostermeier 2001, CMA-ES. Derandomized self-adaptation: covariance learned from selected steps
  (rank-one update via an evolution path), step size by cumulative path length; invariant to rotations and
  monotone transforms of f; needs ~10n^2 evaluations to adapt the shape (n^2/2 strategy parameters);
  selection uses only the RANKING of each population. On a noisy Bernoulli objective each "evaluation" must
  be a match long enough to rank candidates, which is where the cost explodes.

