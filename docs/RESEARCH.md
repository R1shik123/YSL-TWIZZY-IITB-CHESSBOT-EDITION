# RESEARCH: what to use beyond the build spec (4 Dec 2026)

Findings from the research side while Claude Code builds. Each section ends with what to do.
Nothing here goes into bot.py except the numbers we derive ourselves.

## 1. Testing at scale: fastchess + SPRT (done, in the repo)

- `tools/uci_bot.py` wraps any bot file as a UCI engine the way the arena's worker runs it (fresh
  import per game, board rebuilt from the move list, `go movetime` -> get_move, crash -> loss).
- `tools/sprt.py` drives fastchess (v1.8.3-alpha, Nov 2026, MIT): Chess960 starts from all 960
  positions (`tools/books/chess960.epd`), `st` per-move limit + 50 ms margin like the arena,
  draw at 100 moves (= the 200-ply cap), crash recovery, pentanomial stats, and a sequential
  probability ratio test that stops as soon as a change is proven good or bad.
  Verified here: skeleton vs level2, level2 vs random (SPRT), level2 vs Elo-limited Stockfish.
- Why it matters: fixed-length matches waste games. With SPRT [0, 10] a big gain is accepted in
  a few hundred games, a dud rejected early, and nobody stops a run because it "looks good".
- Speed recipe for the week: screen each bundle at `--st 0.1` (2.5x more games per hour), then
  confirm each finished phase at `--st 0.25` (Round 1 is what eliminates teams).
- Bounds: `--elo1 20` for big early features (qsearch, TT, NMP), `--elo1 10` default,
  `--elo1 5` for late small tweaks. alpha = beta = 0.05.
- fastchess cannot play rule variants: for those, `tools/match.py --variant NAME` (kit referee).

## 2. More cores: where the extra games can run

Local: each teammate's laptop, `--concurrency` = physical cores - 1, plugged in, nothing else
running. Two laptops = two SPRTs in parallel (different bundles), or split a fixed match and
pool the logs with `match.py --report`.

Free or student-funded compute (check eligibility; IIT Bombay email works for student offers):
- GitHub Actions on our private repo: the Free plan includes $12/month of compute (about 2,000
  Linux minutes), Pro $18 (about 3,000; Pro comes with the Student Pack). Private-repo standard
  Linux runners have 2 vCPUs and 8 GB. Up to 20 jobs at once, so a fixed match can be sharded
  into 20 jobs of N games and pooled. The repo must stay private (code-sharing rule), so the
  "free for public repos" tier is not an option. Needs a workflow file (fine-grained tokens need
  the Workflows permission to push it; Claude Code pushing with your own git credentials can).
- GitHub Student Developer Pack: DigitalOcean $200 credit (1 year) and Azure for Students $100
  (no card in principle; some users still get a card prompt). A 16-32 vCPU droplet for 2-3 days
  is enough for thousands of games; destroy it when done.
- Oracle Cloud: Always Free Arm (Ampere A1) was cut from 4 OCPU / 24 GB to 2 OCPU / 12 GB for
  free-only accounts in mid-2026; new sign-ups still get a $300 / 30-day trial credit, which can
  rent a large x86 VM for the week. Card required; capacity can be patchy.
Cloud vCPUs are usually hyperthreads: run `--concurrency` <= vCPUs / 2, and remember results
there are for A vs B comparisons. Absolute timing safety is tested on our own laptops.

Do: claim the Student Pack today (it takes hours to days to verify). Use DigitalOcean credit
for a big box from Phase 2 on, when every bundle needs an SPRT.

## 3. "Training" without a network: tuning our own numbers

Networks and data files are banned in the submission, but numbers we fit ourselves and write
into bot.py are "our own numeric tables". (Ask the organisers once on WhatsApp whether fitting
weights to a public position set is fine, to be safe.)
- Texel tuning: label positions with a result (or engine score), predict the result with
  sigmoid(K * eval), minimise squared error over the weights. Make every eval term linear in its
  weight (Appendix A is already written that way: counts x weights, per MG/EG) so a numpy
  logistic regression over a feature matrix fits all weights in minutes, not hours.
- Datasets in common use: Zurichess `quiet-labeled` (about 725k quiet positions, results from
  Stockfish self-play), `lichess-big3-resolved` (Ethereal's starter set, millions of positions;
  a 5M-position `big3.epd.bz2` is mirrored by Arasan), `lichess-new-labeled` (2.5M), and Chris
  Whittington's 41M Lichess positions with Stockfish evaluations (rebel13.nl).
- Better for us: our own Chess960 positions. Play fast Stockfish-vs-Stockfish Chess960 games
  locally (fastchess, all 960 starts), keep quiet positions (side to move not in check, no
  capture available), label each with the game result or a Stockfish score. Chess960 openings
  are where the standard sets are weakest.
- Bingoat lesson: shallow self-play results teach "who blundered", so piece values come out
  wrong. Keep material fixed; tune positional weights; accept only what wins an SPRT.
- Search parameters (margins, reductions): SPSA plays many short games between theta+delta and
  theta-delta and nudges every parameter at once. Tools that exist: zamar/spsa (the original
  Stockfish tuner), jnlt3/weather-factory (SPSA over UCI options), kiudee/chess-tuning-tools
  (Bayesian). For us a 60-line SPSA loop around fastchess with `option.*` passed through
  uci_bot.py is simpler. Only worth it after Phase 3.

## 4. Game analysis

- `tools/blunder_check.py` (Stockfish) on every loss and every draw from a won position.
- fastchess PGNs carry our nodes/depth per move (`nodes=true`), so slow or shallow moves stand
  out next to the blunders.
- After Round 1 and 2 (12-13 Dec) all PGNs are published: run the blunder audit on our games
  and on the finalists' games before adapting for the finals (what do they misplay?).

## 5. Finals: preparing for an unknown rule change (24 h on 13-14 Dec)

- The rule arrives as an updated `core/variants.py`: either a python-chess variant that works
  from Chess960 starts (3check, antichess, atomic, crazyhouse, giveaway, kingofthehill, suicide)
  or a custom Board subclass. BUILD_SPEC Phase 4b makes the bot correct under any of them.
- Piece values change a lot by variant. Fairy-Stockfish self-play fitted by logistic regression
  (lichess blog by its author): chess Q 9.82, R 4.93, B 3.28, N 3.16; crazyhouse Q 3.94, R 3.05,
  N 1.73, B 1.69 (drops compress values; tempo worth more); atomic Q 5.57, R 2.72, B 1.92,
  N 1.53 (pawns relatively strong). Antichess and atomic values are smaller in absolute terms.
  Starting presets: crazyhouse (100, 173, 169, 305, 394) plus pocket pieces at the same value and
  doubled king-safety weight; atomic (100, 153, 192, 272, 557); king of the hill: + 40 per step
  the own king is closer to the centre than the enemy's; 3check: +120 per check already given;
  antichess family: material counts against you.
- The same logistic-regression trick works for a rule nobody has seen: play a few thousand fast
  self-play games under the new rules (our engine at 0.05 s), regress result on material
  difference (skip positions right after a capture), and read off piece values. That fits in
  the 24 hours. Prepare the script before 13 Dec (`tools/fit_values.py`).
- Sparring partner for variants: Fairy-Stockfish plays every lichess variant (local only, like
  Stockfish). python-chess's engine module drives it for variant boards. Useful for the blunder
  audit too, if the finals rule is a known variant.

## 6. Chess960 specifics for the evaluation

- Bishops starting in corners need the b/g pawn moved early (long-diagonal fianchetto): the
  long-diagonal PST bonus and bishop mobility cover it.
- King safety varies a lot by start: castling to g/c files is handled by python-chess; the
  king PST rewards c/g/b/h/a back-rank squares; shelter (A6) keeps the pawns in front.
- Stockfish 17.1 at depth 30 finds some start positions clearly unbalanced, but every pairing
  plays each position with both colours, so this washes out of the scores.

## 7. Open questions to ask the organisers (WhatsApp)

1. Is tuning our own weights on public positions (or Stockfish-labelled positions) allowed?
2. Which OS does the arena laptop run? (Affects nothing in bot.py if we stay stdlib-only, but
   tells us which timings to trust.)
3. The house-bot docstrings mention a different Round 1 format: PDF/README win, right?

## Sources

fastchess man page and releases (github.com/Disservin/fastchess); GitHub Actions billing docs and
2026 pricing changes; GitHub Student Developer Pack page; Oracle Always Free docs and the mid-2026
A1 reduction (InfoQ); talkchess threads on Texel datasets; "Finding the value of pieces" (lichess
blog, Fairy-Stockfish author); arXiv 2509.04691 (piece values in variants); arXiv 2512.14319
(Chess960 start positions); zamar/spsa, jnlt3/weather-factory, kiudee/chess-tuning-tools.
