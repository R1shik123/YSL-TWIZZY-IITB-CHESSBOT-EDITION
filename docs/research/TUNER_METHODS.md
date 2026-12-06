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

## 1. Snoek, Larochelle & Adams 2012, "Practical Bayesian Optimization of Machine Learning Algorithms" (NeurIPS)
Read in full (9 pp., cs.princeton.edu/~rpa/pubs/snoek2012practical.pdf).
- Setup: GP prior over f, observations = f(x) + Gaussian noise of variance nu (nu is a GP hyperparameter);
  next point = argmax of an acquisition function. PI, EI and GP-UCB compared; they use EI (no tuning
  constant, better behaved than PI).
- Three practical contributions: (a) ARD Matern 5/2 kernel instead of squared exponential (SE samples are
  unrealistically smooth; kernel choice and length-scale estimation changed results markedly); (b) integrate
  the D+3 GP hyperparameters out by slice sampling ("integrated EI", GP EI MCMC) instead of a point estimate -
  better in every experiment; (c) EI per second (a second GP on log duration) and parallel proposals by
  Monte Carlo over "fantasised" outcomes of pending evaluations.
- Experiments: Branin-Hoo (2-D), logistic regression (4 params), online LDA (3 params, 5-10 h per
  evaluation), structured SVM (3 params), CIFAR-10 convnet (9 params, beat the expert's 18% with 14.98%).
  Budgets are tens of evaluations, each hours long and nearly noise-free (validation error).
- For us: BO assumes Gaussian noise on each observation, so game results must be batched. One point needs
  ~400 games to get to +/-17 Elo (1 sigma) - about 10 points/hour at 4.2k games/h, i.e. a 50-point BO run
  costs ~5 h, while our effects are 1-30 Elo. CLOP fits every game outcome directly (logistic, no batching
  trade-off). Transferable: Matern 5/2 + integrated hyperparameters if we ever run BO; fantasy batching is
  how a GP-BO would use 16-32 parallel runners. Decision unchanged.

## 2. Srinivas, Krause, Kakade & Seeger 2010, "Gaussian Process Optimization in the Bandit Setting: No Regret
## and Experimental Design" (ICML)
Read in full (8 pp., icml.cc/imls/conferences/2010/papers/422.pdf; proofs are in the longer arXiv version).
- GP-UCB: next x = argmax mu(x) + sqrt(beta_t) sigma(x), beta_t growing like log t. First sublinear bounds on
  CUMULATIVE regret, O*(sqrt(T beta_T gamma_T)), where gamma_T is the maximal information gain of T samples;
  gamma_T is O(d log T) for linear kernels, O((log T)^(d+1)) for squared exponential, polynomial in T for
  Matern (nu > 1). Average regret bounds simple regret, so this is also a convergence rate.
- Theorem 3 (agnostic case): f in the kernel's RKHS, noise any zero-mean sequence bounded by sigma - which
  covers single game results (bounded, non-Gaussian) - still sublinear regret with the same algorithm.
- Experiments (synthetic SE functions, 46 temperature sensors, 357 traffic sensors, noise 5% of signal
  variance): GP-UCB on par with EI; the theoretical beta_t was too cautious, beta/5 worked better.
- For us: it optimises the wrong target (cumulative reward while tuning); losing games during tuning costs
  nothing, only the final setting matters (simple regret, Coulom's framing). Its noise model allows bounded
  game outcomes, but our signal-to-noise per game is ~0.01-0.04 score against a per-game sd of ~0.4-0.5,
  so T must be thousands of single games -> a GP over thousands of points must batch games anyway. Gives
  theory, not a better tool for 1-5 parameters near a known default. Decision unchanged.

## 3. Frazier 2018, "A Tutorial on Bayesian Optimization" (arXiv:1807.02811)
Read in full (22 pp., arxiv.org/pdf/1807.02811).
- Where BO fits: d <= 20 (best below ~20), simple box, continuous f, budget "a few hundred" evaluations
  that take minutes to hours, black box, no derivatives, global optimum wanted; noise usually assumed
  independent Gaussian with constant variance.
- GP regression (prior mean + kernel; power-exponential or Matern), hyperparameters by MLE, MAP or fully
  Bayesian sampling. Acquisitions: EI (closed form, assumes the final answer is an evaluated point),
  knowledge gradient (KG: value of one more sample = expected rise of the MAX OF THE POSTERIOR MEAN; final
  answer may be unevaluated; computed by simulation / stochastic gradients), entropy search and PES.
  One-step acquisitions are close to multi-step optimal where that can be computed (KG within 98%).
- Noise: KG, ES, PES apply unchanged and keep one-step optimality; EI is ill-defined with noise and its
  heuristic fixes lose to KG "substantially" under heavy noise. The principled noisy EI is Scott et al.'s
  KGCP (final answer restricted to evaluated points). Parallel: multipoint EI, constant liar, parallel KG
  (q up to 128). Multi-fidelity / multi-information-source and "random environmental conditions"
  (maximise the average of f(x, w) over w - our Chess960 starts are exactly such a w) are handled by
  KG/ES/PES, not by plain EI.
- For us: if BO is ever run on game results, use KG or KGCP (not EI as in the AlphaGo paper) on batched
  game scores, constant-liar / parallel KG to fill 16-32 runners, Matern kernel. Our low-fidelity proxies
  (short TC, node screens) already misled us (D1-031), so no multi-fidelity. A tutorial on noise-light,
  expensive, few-hundred-evaluation problems; ours is noise-heavy and cheap per sample, where CLOP's
  per-game logistic model is the better fit. Decision unchanged; BO note refined (KG/KGCP, not EI).

## 4. Shahriari, Swersky, Wang, Adams & de Freitas 2016, "Taking the Human Out of the Loop: A Review of
## Bayesian Optimization" (Proc. IEEE 104(1))
Read in full, sections I-IX (cs.princeton.edu/~rpa/pubs/shahriari2016loop.pdf; reference list skimmed).
- Framing: surrogate model + acquisition; the loss is simple regret (only the final recommendation counts,
  "best-arm identification / pure exploration") or cumulative regret. Model selection and tuning are
  simple-regret problems - ours too.
- Their main claim: the choice of statistical model matters far more than the acquisition heuristic.
  Models covered: beta-Bernoulli bandit with Thompson sampling (independent arms, A/B tests), Bayesian linear
  models, GLMs for BINARY outcomes (logit/probit link, Laplace or MCMC posterior), then GPs (Matern kernels,
  marginal likelihood, O(n^3)); sparse GPs give bad uncertainty; random forests (SMAC) extrapolate badly and
  are overconfident away from data.
- Acquisitions: PI (too greedy), EI (incumbent = best observation; for very noisy objectives use the best
  posterior MEAN as target), GP-UCB, Thompson sampling, entropy search / PES, portfolios (GP-Hedge, ESP).
  Practical: integrate GP hyperparameters out, optimise the acquisition with multistart L-BFGS / DIRECT /
  CMA-ES (CMA-ES appears only as the inner optimiser of a cheap function), input warping for
  nonstationarity, heteroscedastic noise, parallel proposals (constant liar, kriging believer, fantasies).
  Theory exists only for fixed hyperparameters (GP-UCB) or noise-free EGO.
- For us: a game result IS a Bernoulli/GLM observation, and the review's "model first" lesson supports
  CLOP's design (a quadratic LOGISTIC model of each game, i.e. the binary-GLM branch of BO with a different
  sampling rule). For a choice among a few DISCRETE variants of a feature, a beta-Bernoulli Thompson /
  best-arm race against main would pick the best variant before one SPRT (screen, never the judge).
  Decision unchanged.

## 5. Hansen 2016, "The CMA Evolution Strategy: A Tutorial" (arXiv:1604.00772v1)
Read in full (39 pp. incl. algorithm summary, implementation notes, MATLAB code, c_cov appendix).
- Algorithm: sample lambda points from N(m, sigma^2 C); new mean = weighted mean of the mu best (only the
  RANKING of f is used); C learned by a rank-mu update (rate c_mu ~ mu_eff/n^2) plus a rank-one update along
  the evolution path (c_1 ~ 2/n^2, cumulation recovers the sign information); step size by cumulative
  step-length adaptation (path length vs its expected length under random selection). Defaults:
  lambda = 4 + floor(3 ln n) (n = 5 -> 8, n = 11 -> 11), mu = lambda/2, active (negative) weights since 2016.
  The covariance needs a time horizon of ~n^2/mu_eff generations; C approximates the inverse Hessian.
- Noise-relevant remarks in the text itself: a mean learning rate c_m < 1 can help on noisy functions;
  lower alpha_cov on noisy functions; CSA "fails" to find near-optimal step sizes on very noisy objectives
  (Beyer & Arnold 2003); many equal f-values ("flat fitness") should make you reconsider the objective -
  with single games (three outcomes) most of a population ties, i.e. selection is nearly random.
  Restarts with growing population (IPOP) are the advised policy for multimodal problems.
- Cost in our regime, n = 11 (SPSA #1's set): lambda = 11, mu_eff ~ 3.2, c_1 + c_mu ~ 0.03 -> ~33
  generations = ~360 candidate evaluations before C is learned. Ranking 11 candidates that differ by
  5-10 Elo needs ~1,000+ games each (+/-11 Elo at 1 sigma), i.e. ~11k games = ~2.6 h per generation, ~3.6
  days for one covariance horizon. SPSA uses one game pair per step and needs no ranking. Confirms "no
  CMA-ES on game results"; CMA-ES remains fine for cheap deterministic objectives (e.g. an inner optimiser).

## 6. Hansen, Niederberger, Guzzella & Koumoutsakos 2009, "A Method for Handling Uncertainty in Evolutionary
## Optimization with an Application to Feedback Control of Combustion" (IEEE TEC 13(1)) - UH-CMA-ES
Read in full (accepted author version, HAL inria-00276216, 20 pp. incl. the MATLAB appendix).
- Core argument: noise hurts a ranking-based search only when it flips orderings, i.e. when the noise
  exceeds |f(x1) - f(x2)|. Two remedies only: raise the signal (spread the population wider) or cut the
  noise (re-sample / evaluate longer). Re-sampling usually costs 3-100x more evaluations per generation;
  to shrink the final distance to the optimum by a factor a, samples grow like a^-2.
- UH-CMA-ES: each generation re-evaluates a random fraction (max(0.1, 2/lambda)) of the population at a
  slightly perturbed point, measures the rank changes against the rank changes a random function would
  give (threshold theta = 0.2), and if the noise is too high first lengthens the evaluation (1 -> 10 s),
  then multiplies sigma by 1 + 2/(n + 10). It prevents premature convergence; final precision is capped by
  the longest allowed evaluation.
- Application: 2-3 controller parameters of a gas-turbine combustor, online, a few hundred evaluations
  of 1-10 s each, under drift (warm-up, changed air/fuel ratio).
- For us: "evaluation time" = games per candidate, so the treatment is re-sampling with an adaptive budget;
  raising sigma raises the signal only by testing settings that are far from the optimum (= weaker
  engines). Our differences are 1-30 Elo against a per-game sd of ~0.45 score - every rank comparison needs
  hundreds of games, and lambda >= 8 candidates per generation. Coulom tested UH-CMA-ES on win-rate
  problems and it left the box / did not work. Decision unchanged: no CMA-ES, even with UH.

## 7. Auger & Hansen 2005, "A Restart CMA Evolution Strategy With Increasing Population Size" (CEC 2005)
Read in full (8 pp. incl. result tables; sci2s.ugr.es copy of the CEC paper).
- IPOP-CMA-ES: run the default CMA-ES until a stop criterion fires (flat fitness history, tolerance on x,
  no effect along an axis or coordinate, condition number > 1e14), then restart from a random point with
  the population doubled (factors 1.5-5 judged reasonable). Bigger populations make the search more global.
- CEC 2005 suite (25 functions, n = 10/30/50, budget n x 10^4 evaluations, 25 runs each): same as a
  local-restart CMA-ES on unimodal functions; on multimodal ones IPOP significantly better in 29 of 60
  cases, worse in 4. Final populations reached ~640. On the one NOISY function (noisy Schwefel 1.2) it
  converged prematurely for n = 30 and 50 because the step size shrank too fast.
- For us: a remedy for multimodality bought with 10^5-10^6 evaluations; our tuning problems are local
  (a new feature's margins around a sensible default, CLOP's no-local-optima assumption), each evaluation
  is a noisy match, and the paper's only noisy case shows exactly the failure we would face. Irrelevant to
  the decision except as one more data point against CMA-ES on noisy objectives. Decision unchanged.

## 8. Loshchilov & Hutter 2016, "CMA-ES for Hyperparameter Optimization of Deep Neural Networks" (ICLR 2016
## workshop, arXiv:1604.07269)
Read in full (8 pp. incl. supplementary figures and the 19-parameter table).
- Claim: BO tends to win at small budgets (below ~10 evaluations per hyperparameter), CMA-ES at larger ones,
  and CMA-ES parallelises by design (lambda = 30 candidates on 30 GPUs); larger lambda also helps with noise
  and multimodality. No noise handling (UH) or surrogate was used.
- Experiment: 19 hyperparameters of an MNIST convnet (Adam/AdaDelta, batch selection), each evaluation a
  5- or 30-minute training run, 1,000 evaluations. CMA-ES kept improving and beat GP-BO (Spearmint EI and PES,
  noisy and noiseless settings), SMAC and TPE after ~200 evaluations; Spearmint was no better than random
  sampling early on and its O(n^3) cost made proposing 30 points take ~30 minutes after 100 evaluations.
- For us: their objective (validation error) is a low-noise number per evaluation; ours needs hundreds of
  games before one candidate can be ranked against another. 8k game pairs of SPSA budget would buy ~5 CMA-ES
  generations of lambda = 30 at 100 games per candidate - nothing. The budget rule (BO/model-based for small
  budgets per parameter, population methods for large ones) is consistent with CLOP for 1-5 parameters; for
  10+ parameters under heavy noise SPSA's one-pair gradient steps remain the efficient use of games.
  Decision unchanged.

## 9. Spall 2000, "Adaptive Stochastic Approximation by the Simultaneous Perturbation Method" (IEEE TAC 45(10))
Read in full (15 pp., author copy jhuapl.edu/spsa/PDF-SPSA/Spall_TAC00.pdf; equations partly lost in the
text extraction, prose, conditions, proofs outline, tables and conclusions complete). Not paywalled.
- 2SPSA: two parallel recursions - a stochastic Newton step theta -= a_k * f_k(Hbar_k)^-1 * g_hat, and Hbar_k =
  running mean of per-iteration Hessian estimates built from two extra one-sided simultaneous-perturbation
  gradients. 4 loss measurements per iteration whatever the dimension. Asymptotically within a factor ~2 of
  an optimally tuned 1SPSA (same iterations), with a = 1 needing no tuning; Hbar must be forced positive
  definite (f_k = sqrt(Hbar^2 + delta I), Hbar + delta I, or diagonal only for large p).
- Practical guidance: start theta with a stretch of plain 1SPSA, start Hbar at a scaled identity; gains
  a_k = a/(A+k+1)^0.602, c_k = c/(k+1)^0.101 (the slowest valid decay works best in finite samples); A ~ 5-10%
  of the planned iterations; for 2SPSA make c 2-10x the per-measurement noise sd (second-order steps are
  noise-sensitive); average several gradient/Hessian estimates per iteration in high noise; "block" steps
  whose size exceeds a tolerance (and, in low noise only, steps whose measured loss got worse).
- Iterate averaging (Polyak-Ruppert) is asymptotically optimal but often useless in finite runs: while iterates
  still drift monotonically toward the solution, averaging pulls the estimate back toward the start.
- Numbers: p = 10 quartic with mild noise - 2SPSA needed 5-10x fewer measurements than 1SPSA; with HIGH noise
  (sigma = 0.10) 2SPSA was WORSE than 1SPSA at the tested budget (better only far more asymptotically); 2SG lost
  to 1SG in high noise when loss measurements are expensive.
- For us: a game pair is the most extreme high-noise measurement there is; a Hessian from differences of
  single-pair gradients is mostly noise, and Spall's own high-noise result says stay first-order. Keep 1SPSA.
  Transferable checks for SPSA #2: gain exponents 0.602/0.101 and A ~ 10% of pairs (spsa.py uses fishtest-style
  c_end/r_end - fine), clamps on parameters (we have min/max), report the FINAL theta and don't average the
  whole run (FUT/DELTA in SPSA #1 drifted steadily, averaging would bias them back to the start).
  Decision unchanged: no 2SPSA.

## 10. Hutter, Hoos & Leyton-Brown 2011, "Sequential Model-Based Optimization for General Algorithm
## Configuration" (LION 5) - SMAC
Read in full (17 pp., cs.ubc.ca/~hutter/papers/11-LION5-SMAC.pdf).
- Problem: one configuration minimising a cost (runtime) over a SET of instances, with categorical and
  numerical parameters. SMBO loop: fit model -> select promising configurations (EI on log runtime, found by
  multistart local search plus 10,000 random samples, alternated with purely random configurations) ->
  intensify.
- Intensify (their key component): every challenger is compared with the incumbent on the SAME
  <instance, seed> pairs (blocked comparison, lower variance); the incumbent gets one extra run each time (up
  to 2,000), the challenger runs 1, 2, 4, ... times and is dropped the moment its mean is worse, or replaces
  the incumbent once it has as many runs and is not worse. Deliberately "aggressive": no significance test.
  ROAR = random configurations + this racing; already competitive on small spaces (4 params), weak on
  CPLEX's 76. SMAC = ROAR + a random-forest model (10 trees; handles categorical parameters and instance
  features; prediction variance from the spread across trees).
- Results: 17 scenarios (SAPS 4 params, SPEAR 26, CPLEX 76), 30 CPU-min to 5 h budgets, 5 s captimes:
  SMAC best or tied everywhere; full continuous spaces beat discretised ones by 1.15-1.65x.
- For us: blocked comparisons on identical instances = our paired starts (already in the farm). Aggressive
  racing would drop good challengers by noise: a truly +5 Elo setting is behind main after N games almost
  half the time, so racing without a test only works when effects are large relative to per-run noise
  (runtime ratios of 1.15-50x here, a few % score for us). SMAC targets many categorical parameters and
  instance sets; our tuning sets are 1-5 numeric parameters (CLOP) or 10-20 smooth ones (SPSA). SPRT stays
  the judge. Decision unchanged.

## 11. Li, Jamieson, DeSalvo, Rostamizadeh & Talwalkar 2018, "Hyperband: A Novel Bandit-Based Approach to
## Hyperparameter Optimization" (JMLR 18(185))
Read: sections 1-6, appendix A (experiment details) and appendix B proofs up to Theorem 5's step 2
(arxiv.org/pdf/1603.06560 = JMLR version). The fetch cap cut the last ~6 pages (rest of the Theorem 5
proof, proofs of Theorems 7-8) and the reference list; nothing in them bears on the practical question.
- Idea: speed up random search by adaptive resource allocation. SuccessiveHalving gives n random
  configurations a small resource r, keeps the best 1/eta, multiplies r by eta, repeats. Hyperband runs
  several such "brackets" trading many-configurations-little-resource against few-configurations-full-
  resource, because the right trade-off is unknown (inputs: max resource R, eta = 3 or 4; "repeat forever").
- Experiments: convnets on CIFAR-10/MRBI/SVHN (resource = iterations): Hyperband >10x faster than SMAC, TPE,
  Spearmint; SMAC with learning-curve early stopping competitive on SVHN. 117 OpenML data sets (resource =
  subsample): little gain, overheads dominate, "random 2x" beat everything. Kernel least squares 30x, random
  features 6x. The most aggressive bracket alone was usually best. Gains are largest when most random
  configurations are bad and low-resource results already rank them.
- Theory: pure-exploration, non-stochastic infinite-armed bandit; for STOCHASTIC arms (loss = mean of j noisy
  pulls, deviation ~ 1/sqrt(j)) it matches known best-arm lower bounds up to logs: identifying the best of K
  costs ~ log(K) log(1/delta) sum_i Delta_i^-2 pulls.
- For us: arms = settings, pulls = games, Delta = score gap. A 5-30 Elo gap is a score gap of ~0.007-0.04, so
  each arm needs ~600-20,000 games to be separated from the best - early halving rounds on a few dozen games
  discard on noise. Our searches start at sensible defaults where few settings are terrible and the
  differences that matter are small; CLOP pools nearby samples through one quadratic model instead of
  judging each setting alone. Possible use: choosing among 4-8 DISCRETE variants of a feature with a big
  first round (~1,000 games each vs main), halving, then one SPRT for the winner. Decision unchanged.

## 12. Chaslot, Winands, Szita & van den Herik 2008, "Cross-Entropy for Monte-Carlo Tree Search" (ICGA J. 31(3))
Read in full (pp. 145-156) from the author copy on Winands' page (dke.maastrichtuniversity.nl/m.winands/
documents/crossmc.pdf); the IOS Press version is paywalled.
- Task: 11 parameters of the Go program MANGO (UCT exploration, expansion threshold, four play-out constants,
  two progressive-bias and three progressive-widening constants), mostly with ranges spanning 10-200x,
  scored by win rate against GNU Go level 0 on 9x9 with 3,000 play-outs a move.
- Method: one independent Gaussian per parameter. Each generation draws 100 settings, scores each on a batch
  of games, keeps the best 10, and moves the means and variances toward the elite's (smoothed by a step
  size). Parameters live on a log scale (so 0.1-3 gets as many draws as 3-100), integers are rounded inside
  the fitness, out-of-range draws count as very bad. Start: mid-range mean, half-range spread (log scale).
- Batch size is the whole story. 10 games per setting rose fastest (30% -> 50% in 10k games) but stopped
  improving after ~20k games because of noise; 50 games was three times slower to 50% but reached ~60%;
  500 games was slowest and steadiest, reaching 63.9% (average of the generation-20 population). A batch
  growing 1.15x per generation was slightly worse than fixed 50 or 500. The 500-game run is 100 x 500 x 20 =
  one million games: 10 quad-core machines for 3 days.
- Result: the elite-mean setting scored 65.0% vs 61.8% for the hand-tuned default against GNU Go (10,000 games
  each, sd 0.5%), about +23 Elo against that opponent. In self-play it beat the default 55.4% (9x9, 3k
  play-outs, 10k games), 57.4% at 200k play-outs (1k games), 61.3% on 13x13 and 66.3% on 19x19: the gain held
  at the longer time control and grew on other boards. Defaults had been tuned one parameter at a time; the
  landscape was flat near the optimum (capture value 5,000 vs 7,509 made almost no difference).
- Their own next step: stop scoring a setting as soon as it cannot make the elite (bandit-style), since 90%
  of the settings never do.
- For us: CEM's noise answer is "500 games per candidate", i.e. ~1M games for 11 parameters (~120 hours of our
  farm at 8.4k games/hour; SPSA #1 used ~16k games for 11). Coulom 2011 also found CLOP better than this CEM on
  smooth problems. CEM is out. Two lessons we take: (1) a parameter whose range spans more than ~4x should be
  tuned on a log scale; (2) tune at the short time control, then check the tuned set at the longer ones
  (tonight's lane T runs the accepted set at 0.5 s and 1.0 s, docs/NIGHT_PLAN_7DEC.md).

## Verdict (12 of 12 read): the decision stands
"SPSA for joint runs, CLOP for 1-5 new-feature parameters, no CMA-ES" is unchanged for noisy win/loss tuning
at ~4.2k games/hour. Why, in one place:
- BO (Snoek, Srinivas, Frazier, Shahriari) is built for tens to a few hundred expensive, nearly noise-free
  evaluations; a game is a Bernoulli draw, so a GP needs batches of ~400 games per point (~10 points/hour).
  CLOP already is the binary-GLM branch of model-based optimisation (Shahriari: the model matters more than
  the acquisition), fitted to every game. BO stays a reserve; if ever run: Matern 5/2, integrated
  hyperparameters, KG or KGCP acquisition (EI is ill-posed with noise), fantasies to fill the runners.
- CMA-ES (Hansen 2016, UH 2009, IPOP 2005, Loshchilov & Hutter 2016): ranking needs per-candidate matches of
  hundreds of games, a covariance horizon costs ~360 candidate evaluations at n = 11 (~3.6 days of farm),
  CSA is known to fail under heavy noise, UH-CMA-ES is re-sampling plus wider steps, IPOP converged
  prematurely on its only noisy function, and the HPO success used a low-noise objective with 1,000
  evaluations on 30 GPUs. No CMA-ES.
- SPSA (Spall 2000): second-order 2SPSA loses to plain SPSA in high noise at practical budgets; keep 1SPSA
  with slow gain decay (0.602 / 0.101), A ~ 10% of the planned pairs, clamps, and the FINAL theta.
- Racing (SMAC's intensify, Hyperband's successive halving): blocked comparisons = our paired starts
  (already used); aggressive early elimination discards good settings on noise when effects are 1-30 Elo.
  Allowed use: screening 4-8 DISCRETE variants of a feature with ~1,000 games each in the first round,
  halving, then one SPRT for the winner. The SPRT stays the only keep/drop judge.
- CEM (Chaslot 2008): needs ~500 games per candidate to beat the noise, ~1M games for 11 parameters. No CEM.
- Housekeeping found on the way: tools/clop.py deviates from Coulom's algorithm in two details (sigma is the
  per-point sd of q(x), not the posterior sd of the mean; weights not kept non-increasing). Synthetic check
  passed; leave it until after submission.
