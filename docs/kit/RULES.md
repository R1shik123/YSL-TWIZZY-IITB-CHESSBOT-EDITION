# Rules that bind every change (summary; the official text is problem_statement.pdf, copied to .txt)

| topic | rule |
|---|---|
| Interface | `bot.py` defines `get_move(board: chess.Board, time_limit: float) -> chess.Move`; the board is a python-chess Board in Chess960 mode with the full move history, rebuilt every move (push/pop on it is safe). Return a move from `board.legal_moves`; anything else loses. |
| Process | Loaded once per game, stays loaded between moves (globals such as a transposition table persist for the game); each game starts a fresh process. print() is fine. |
| Language and libraries | Python 3.11; standard library, python-chess 1.11.2, numpy 2.4. Nothing else is installed. |
| Hardware | 1 CPU core, 256 MB RAM, no GPU, no network. |
| Time | Per move, no game clock: Round 1 0.25 s, Round 2 0.5 s, Round 3 1 s, plus 50 ms tolerance for overhead. |
| Startup | Importing bot.py (including building tables) may take up to 5 s; not counted against moves. |
| Submission | One file `bot.py`, at most 100 KB, zipped with a short README.md (make_submission.py). Only bot.py runs. One submission per team, cannot be replaced. Deadline 11 Dec 2026 23:59 IST (our team submits; you don't). |
| Instant loss | Illegal or non-Move answer, over the time limit, crash, failing to load, exceeding memory. |
| Draws | Stalemate, threefold repetition, 50-move rule, insufficient material, 200 plies. |
| Banned | Existing engines (Stockfish, Sunfish, ... incl. `chess.engine`), opening books, endgame tablebases, pretrained networks or any external files, threads and extra processes, network, exec/eval/compile, loading packed code or data (pickle, base64, zlib, marshal, ...). |
| Allowed | Your own numeric tables written into the code (e.g. piece-square tables); very long embedded data is reviewed. |
| Fair play | Automatic code check and a code-similarity check (Dolos) against all teams and public engines; violations disqualify. AI tools are allowed, but both members must understand the bot; winners take a viva. |
| Rules of chess | Use python-chess for them and for variants (the finals change the rules). Organisers' clarification (6 Dec): an own board, move generator and make/unmake inside the search is allowed as long as the returned move is verified against board.legal_moves. |

## Round 1 (the qualifier, 12 Dec) - the focus of this kit
24 games: 4 against each house bot level 2 to 7 (2 positions, both colours), rising in strength. A win is worth
1 to 6 points by level (level 2 = 1 ... level 7 = 6), a draw half (maximum 84). Ties: points against the strongest
levels first. Top 16 advance. Every team plays the same Chess960 positions. 0.25 s per move.

## Later rounds (for context)
Round 2 (13 Dec): round robin of the 16, 4 games per pair, win 1 / draw 1/2, 0.5 s per move, top 8 advance.
Round 3 (14 Dec): the top 8 get a surprise rule change and 24 hours to adapt; round robin, 8 games per pair, 1 s.
