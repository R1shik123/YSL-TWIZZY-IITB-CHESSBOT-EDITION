# Training data organisation (A1, 6 Dec) - every game and position traceable to a bot version

## Start positions: seeded random split (replaces "0-719 / 720-959")
Chess960 numbers are NOT random: the knight placement changes slowest, so 720-959 holds only 15 of the
28 knight placements (mostly knights on the g/h side). A holdout drawn from that range is biased.
tools/books/starts_tune.txt (720 ids) and starts_holdout.txt (240 ids) come from a seeded shuffle
(random.Random(960)); the holdout covers all 28 knight placements and every king file.
Tuning (SPSA, Texel datagen) samples starts at random from starts_tune.txt each pair; confirmations
and the Elo ladder use only starts_holdout.txt.

## Every PGN carries these tags (farm, SPSA, ladder, lichess, datagen)
YslCommit (7 chars, bot under test), YslSource (sprt | spsa1 | spsa2 | ladder | lichess | datagen | sfgames),
YslRun (run id), YslProtocol (ts2 | nodes | docker), YslStart (Chess960 id), YslOpponent (name+version).
Engine names in PGNs: ysl@<commit7> (theta+/theta- runs: ysl@<commit7>+spsa<k>p / m).

## Storage (artifacts expire in 3 days, so the coordinator archives every run)
Orphan branch `data` (never merged into main):
  games/<source>/<commit7>/<YYYYMMDD>/<run>.pgn.gz
  positions/<label>/<commit7>/<run>.csv.gz      (fen, result, label_cp, source, commit, game, ply)
  MANIFEST.csv                                  (run, source, commit, opponent, protocol, starts file,
                                                 games, date, path, notes)
Texel rounds name the exact manifest rows they used; a weight set is reproducible from MANIFEST alone.
