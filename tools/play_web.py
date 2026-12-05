#!/usr/bin/env python3
"""
Play our bot in your browser, on your own machine.

  python tools/play_web.py                      # current bot, opens http://127.0.0.1:8000
  python tools/play_web.py --bot versions/v4.py --port 8001
  python tools/play_web.py --variant atomic     # any rule set in core/variants.py

Everything runs locally: the Python standard library serves the page, python-chess applies the
rules (Chess960 castling included), and the bot is the real bot.py, imported fresh for every game
exactly like the arena does and called with the arena's per-move limit. Draws follow the arena's
referee: threefold repetition, the 50-move rule, insufficient material, stalemate and 200 plies.
Local tooling only: never submitted.
"""

import argparse
import importlib.util
import itertools
import json
import random
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import chess
import chess.pgn

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
_count = itertools.count()
LOCK = threading.Lock()
STATE = {}


def load_bot(path):
    spec = importlib.util.spec_from_file_location(f"play_bot_{next(_count)}", path)
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)
    return bot


def board_class(variant):
    if variant in (None, "", "standard"):
        return chess.Board
    from core import variants
    return variants.find(variant)


def game_over(board):
    """Same order as the kit's referee: outcome first, then the automatic draws, then the ply cap."""
    o = board.outcome()
    if o is not None:
        return o.result(), o.termination.name.replace("_", " ").lower()
    if board.is_fifty_moves():
        return "1/2-1/2", "50-move rule"
    if board.is_repetition(3):
        return "1/2-1/2", "threefold repetition"
    if board.ply() >= 200:
        return "1/2-1/2", "200-ply limit"
    return None, None


def new_game(pos, human_white, seconds):
    pos = random.randrange(960) if pos is None else pos
    board = board_class(ARGS.variant).from_chess960_pos(pos)
    STATE.update(board=board, start_fen=board.fen(), pos=pos, human=chess.WHITE if human_white else chess.BLACK,
                 seconds=seconds, bot=load_bot(ARGS.bot_file), info={}, sans=[])


def snapshot():
    b = STATE["board"]
    result, why = game_over(b)
    legal = []
    if result is None and b.turn == STATE["human"]:
        for m in b.legal_moves:
            dest = m.to_square
            if b.is_castling(m):     # let the player click the king's real destination too (g- or c-file)
                dest = chess.square(6 if b.is_kingside_castling(m) else 2, chess.square_rank(m.from_square))
            legal.append({"from": chess.square_name(m.from_square), "to": chess.square_name(m.to_square),
                          "dest": chess.square_name(dest), "uci": m.uci(), "promo": bool(m.promotion)})
    last = b.move_stack[-1] if b.move_stack else None
    pieces = {chess.square_name(sq): p.symbol() for sq, p in b.piece_map().items()}
    return {"pieces": pieces, "turn": "white" if b.turn else "black",
            "human": "white" if STATE["human"] else "black", "legal": legal, "sans": STATE["sans"],
            "last": [chess.square_name(last.from_square), chess.square_name(last.to_square)] if last else None,
            "check": chess.square_name(b.king(b.turn)) if b.is_check() and b.king(b.turn) is not None else None,
            "result": result, "why": why, "pos": STATE["pos"], "seconds": STATE["seconds"],
            "info": STATE["info"], "variant": ARGS.variant or "standard"}


def push(move):
    b = STATE["board"]
    STATE["sans"].append(b.san(move))
    b.push(move)


def bot_move():
    b = STATE["board"]
    if game_over(b)[0] is not None or b.turn == STATE["human"]:
        return
    bot = STATE["bot"]
    t0 = time.perf_counter()
    move = bot.get_move(b.copy(), STATE["seconds"])
    took = time.perf_counter() - t0
    if not isinstance(move, chess.Move) or move not in b.legal_moves:
        STATE["info"] = {"error": f"bot returned an illegal move: {move!r}"}
        return
    info = dict(getattr(bot, "LAST_INFO", {}) or {})
    score = info.get("score")
    STATE["info"] = {"seconds": round(took, 3), "depth": info.get("depth"), "nodes": info.get("nodes"),
                     "score": score if isinstance(score, int) else None}
    push(move)


def pgn_text():
    b = STATE["board"]
    game = chess.pgn.Game.from_board(b)
    game.headers["Event"] = "Sparring game vs YSL TWIZZY bot"
    human, botname = "You", f"Bot ({Path(ARGS.bot_file).parent.name if Path(ARGS.bot_file).name == 'bot.py' else Path(ARGS.bot_file).stem})"
    game.headers["White"], game.headers["Black"] = (human, botname) if STATE["human"] else (botname, human)
    game.headers["Result"] = game_over(b)[0] or "*"
    return str(game)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if self.path == "/api/state":
            with LOCK:
                return self._send(200, json.dumps(snapshot()))
        if self.path == "/api/pgn":
            with LOCK:
                return self._send(200, pgn_text(), "text/plain; charset=utf-8")
        self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(length) or b"{}")
        with LOCK:
            try:
                if self.path == "/api/new":
                    pos = req.get("pos")
                    new_game(None if pos in (None, "") else int(pos), req.get("color", "white") == "white",
                             float(req.get("seconds", 0.25)))
                elif self.path == "/api/move":
                    b = STATE["board"]
                    m = chess.Move.from_uci(req["uci"])
                    if b.turn != STATE["human"] or m not in b.legal_moves:
                        return self._send(400, json.dumps({"error": "That move isn't legal here."}))
                    push(m)
                elif self.path == "/api/bot":
                    bot_move()
                elif self.path == "/api/undo":
                    b = STATE["board"]
                    for _ in range(2 if len(b.move_stack) >= 2 and b.turn == STATE["human"] else 1):
                        if b.move_stack:
                            b.pop()
                            STATE["sans"].pop()
                    STATE["info"] = {}
                else:
                    return self._send(404, json.dumps({"error": "not found"}))
                return self._send(200, json.dumps(snapshot()))
            except Exception as e:
                return self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}))


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Spar with the bot</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&display=swap" rel="stylesheet">
<style>
:root {
  --slate: #2f3e46; --slate-deep: #26333a; --chalk: #eceee8; --chalk-dim: #aeb8b2;
  --sq-light: #d7dcd3; --sq-dark: #6f8590; --accent: #f1cf5b; --alarm: #e07a6b;
  --font: "Atkinson Hyperlegible", "Segoe UI", system-ui, sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; background: var(--slate); color: var(--chalk); font-family: var(--font);
  font-size: 17px; line-height: 1.5; }
main { display: grid; grid-template-columns: minmax(280px, 640px) minmax(260px, 360px); gap: 40px;
  justify-content: center; align-items: start; padding: 40px 24px; }
h1 { font-size: 30px; line-height: 1.15; margin: 0 0 4px; font-weight: 700; letter-spacing: 0.01em; }
.sub { color: var(--chalk-dim); margin: 0 0 20px; }
.boardwrap { display: grid; grid-template-columns: 22px 1fr; grid-template-rows: 1fr 22px; gap: 6px; }
.ranks, .files { display: grid; color: var(--chalk-dim); font-size: 13px; text-align: center; align-items: center; }
.ranks { grid-template-rows: repeat(8, 1fr); }
.files { grid-template-columns: repeat(8, 1fr); grid-column: 2; }
.board { display: grid; grid-template-columns: repeat(8, 1fr); aspect-ratio: 1; width: 100%;
  border: 3px solid var(--slate-deep); border-radius: 4px; overflow: hidden; }
.sq { position: relative; border: 0; padding: 0; margin: 0; aspect-ratio: 1; cursor: pointer;
  font: inherit; display: grid; place-items: center; }
.sq.l { background: var(--sq-light); } .sq.d { background: var(--sq-dark); }
.sq.last::after { content: ""; position: absolute; inset: 0; background: rgba(241, 207, 91, 0.42); }
.sq.sel::after { content: ""; position: absolute; inset: 0; background: rgba(241, 207, 91, 0.7); }
.sq.check { box-shadow: inset 0 0 0 4px var(--alarm); }
.sq.tgt::before { content: ""; position: absolute; width: 26%; height: 26%; border-radius: 50%;
  background: rgba(38, 51, 58, 0.55); z-index: 2; }
.sq.tgt.cap::before { width: 86%; height: 86%; background: transparent; border: 5px solid rgba(38, 51, 58, 0.55); }
.sq:focus-visible { outline: 3px solid var(--accent); outline-offset: -3px; z-index: 3; }
.pc { position: relative; z-index: 1; font-size: clamp(30px, 6.4vw, 58px); line-height: 1; user-select: none;
  font-family: "DejaVu Sans", "Segoe UI Symbol", "Noto Sans Symbols2", "Apple Symbols", serif; }
.pc.w { color: #fbfbf8; text-shadow: 0 0 1px #1b2327, 1px 1px 0 #1b2327, -1px -1px 0 #1b2327, 1px -1px 0 #1b2327, -1px 1px 0 #1b2327; }
.pc.b { color: #1b2327; text-shadow: 0 0 1px #eef0ea; }
aside { display: grid; gap: 22px; }
.status { font-size: 22px; font-weight: 700; min-height: 33px; }
.status.done { color: var(--accent); }
.mind { background: var(--slate-deep); border-radius: 6px; padding: 14px 16px; }
.mind dl { display: grid; grid-template-columns: auto 1fr; gap: 4px 16px; margin: 0; font-variant-numeric: tabular-nums; }
.mind dt { color: var(--chalk-dim); } .mind dd { margin: 0; }
.bar { height: 10px; border-radius: 5px; background: #1b2327; overflow: hidden; margin-top: 12px; }
.bar > div { height: 100%; width: 50%; background: var(--chalk); transition: width 0.3s; }
.moves { max-height: 260px; overflow-y: auto; display: grid; grid-template-columns: 34px 1fr 1fr; gap: 2px 10px;
  font-variant-numeric: tabular-nums; }
.moves .n { color: var(--chalk-dim); text-align: right; }
fieldset { border: 0; padding: 0; margin: 0; display: grid; gap: 10px; }
label { display: grid; gap: 4px; color: var(--chalk-dim); font-size: 15px; }
select, input { font: inherit; color: var(--chalk); background: var(--slate-deep); border: 1px solid #4b5d66;
  border-radius: 4px; padding: 6px 8px; }
.row { display: flex; gap: 10px; flex-wrap: wrap; }
button.act { font: inherit; font-weight: 700; color: var(--slate-deep); background: var(--chalk); border: 0;
  border-radius: 4px; padding: 8px 14px; cursor: pointer; }
button.act.quiet { background: transparent; color: var(--chalk); border: 1px solid #5d707a; font-weight: 400; }
button.act:focus-visible, select:focus-visible, input:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
.err { color: var(--alarm); min-height: 1.5em; }
@media (max-width: 860px) { main { grid-template-columns: 1fr; } }
@media (prefers-reduced-motion: reduce) { .bar > div { transition: none; } }
</style></head>
<body><main>
<section>
  <h1>Spar with the bot</h1>
  <p class="sub" id="sub">Chess960, played by the same code the arena will run.</p>
  <div class="boardwrap">
    <div class="ranks" id="ranks"></div><div class="board" id="board" role="grid" aria-label="Chess board"></div>
    <div></div><div class="files" id="files"></div>
  </div>
</section>
<aside>
  <div class="status" id="status" aria-live="polite"></div>
  <div class="mind" aria-live="polite">
    <dl id="mind"><dt>Bot's view</dt><dd>waiting for its first move</dd></dl>
    <div class="bar" title="Evaluation from your side: more chalk = better for you"><div id="bar"></div></div>
  </div>
  <div><div class="moves" id="moves"></div></div>
  <div class="err" id="err" role="alert"></div>
  <fieldset>
    <div class="row">
      <label>Start position (0-959, blank = random)<input id="pos" inputmode="numeric" placeholder="random"></label>
    </div>
    <div class="row">
      <label>You play<select id="color"><option value="white">White</option><option value="black">Black</option></select></label>
      <label>Bot's time per move<select id="secs"><option value="0.25">0.25 s (Round 1)</option>
        <option value="0.5">0.5 s (Round 2)</option><option value="1.0">1 s (finals)</option></select></label>
      <label>Promote to<select id="promo"><option value="q">Queen</option><option value="r">Rook</option>
        <option value="b">Bishop</option><option value="n">Knight</option></select></label>
    </div>
    <div class="row">
      <button class="act" id="newgame">Start new game</button>
      <button class="act quiet" id="undo">Take back</button>
      <button class="act quiet" id="flip">Flip board</button>
      <button class="act quiet" id="pgn">Copy PGN</button>
    </div>
  </fieldset>
</aside>
</main>
<script>
const GLYPH = {k: "\u265A", q: "\u265B", r: "\u265C", b: "\u265D", n: "\u265E", p: "\u265F"};
const FILES = "abcdefgh";
let S = null, sel = null, flipped = false, busy = false;
const $ = (id) => document.getElementById(id);

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"},
                                                        body: JSON.stringify(body)});
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || "Request failed");
  return data;
}

function squares() {
  const out = [];
  for (let r = 7; r >= 0; r--) for (let f = 0; f < 8; f++) out.push(FILES[f] + (r + 1));
  return flipped ? out.reverse() : out;
}

function render() {
  const board = $("board"); board.innerHTML = "";
  const targets = new Map();
  if (sel) for (const m of S.legal.filter((x) => x.from === sel)) { targets.set(m.to, m); targets.set(m.dest, m); }
  for (const name of squares()) {
    const f = FILES.indexOf(name[0]), r = +name[1] - 1;
    const b = document.createElement("button");
    b.className = "sq " + ((f + r) % 2 ? "l" : "d");
    if (S.last && S.last.includes(name)) b.classList.add("last");
    if (sel === name) b.classList.add("sel");
    if (S.check === name) b.classList.add("check");
    const p = S.pieces[name];
    if (targets.has(name)) b.classList.add("tgt", ...(p ? ["cap"] : []));
    let label = name;
    if (p) {
      const s = document.createElement("span");
      s.className = "pc " + (p === p.toUpperCase() ? "w" : "b");
      s.textContent = GLYPH[p.toLowerCase()] + "\uFE0E";
      b.appendChild(s);
      label += ", " + (p === p.toUpperCase() ? "white " : "black ") + {k: "king", q: "queen", r: "rook", b: "bishop", n: "knight", p: "pawn"}[p.toLowerCase()];
    }
    b.setAttribute("aria-label", label);
    b.onclick = () => clickSquare(name);
    board.appendChild(b);
  }
  $("ranks").innerHTML = (flipped ? "12345678" : "87654321").split("").map((x) => `<span>${x}</span>`).join("");
  $("files").innerHTML = (flipped ? "hgfedcba" : "abcdefgh").split("").map((x) => `<span>${x}</span>`).join("");
  const moves = $("moves"); moves.innerHTML = "";
  for (let i = 0; i < S.sans.length; i += 2) {
    moves.insertAdjacentHTML("beforeend", `<span class="n">${i / 2 + 1}.</span><span>${S.sans[i]}</span><span>${S.sans[i + 1] || ""}</span>`);
  }
  moves.scrollTop = moves.scrollHeight;
  const st = $("status");
  st.classList.toggle("done", !!S.result);
  st.textContent = S.result ? `${S.result}, ${S.why}` : busy ? "The bot is thinking" :
    (S.turn === S.human ? "Your move" : "Bot to move");
  $("sub").textContent = `Chess960 start #${S.pos}` + (S.variant !== "standard" ? `, ${S.variant} rules` : "") +
    `. The bot gets ${S.seconds} s a move, like the arena.`;
  const i = S.info || {};
  if (i.error) { $("mind").innerHTML = `<dt>Problem</dt><dd>${i.error}</dd>`; }
  else if (i.seconds !== undefined) {
    const pawns = i.score === null || i.score === undefined ? "n/a" :
      (Math.abs(i.score) > 90000 ? "mate found" : (i.score / 100).toFixed(2) + " (bot's side)");
    $("mind").innerHTML = `<dt>Evaluation</dt><dd>${pawns}</dd><dt>Depth</dt><dd>${i.depth ?? "n/a"}</dd>` +
      `<dt>Positions</dt><dd>${i.nodes ?? "n/a"}</dd><dt>Thought for</dt><dd>${i.seconds} s</dd>`;
    if (typeof i.score === "number") {
      const you = -Math.max(-900, Math.min(900, i.score));
      $("bar").style.width = (50 + you / 18) + "%";
    }
  }
}

async function clickSquare(name) {
  if (!S || busy || S.result || S.turn !== S.human) return;
  $("err").textContent = "";
  if (sel) {
    const cands = S.legal.filter((m) => m.from === sel && (m.to === name || m.dest === name));
    if (cands.length) {
      let m = cands[0];
      if (m.promo) m = cands.find((c) => c.uci.endsWith($("promo").value)) || m;
      sel = null;
      try { S = await api("/api/move", {uci: m.uci}); render(); await botTurn(); }
      catch (e) { $("err").textContent = e.message; }
      return;
    }
  }
  sel = S.legal.some((m) => m.from === name) ? name : null;
  render();
}

async function botTurn() {
  if (S.result || S.turn === S.human) return;
  busy = true; render();
  try { S = await api("/api/bot", {}); } catch (e) { $("err").textContent = e.message; }
  busy = false; render();
}

$("newgame").onclick = async () => {
  const pos = $("pos").value.trim();
  if (pos !== "" && !(+pos >= 0 && +pos <= 959 && Number.isInteger(+pos))) {
    $("err").textContent = "Start position must be a whole number from 0 to 959, or blank for random.";
    return;
  }
  $("err").textContent = ""; sel = null;
  flipped = $("color").value === "black";
  S = await api("/api/new", {pos: pos === "" ? null : +pos, color: $("color").value, seconds: +$("secs").value});
  render(); await botTurn();
};
$("undo").onclick = async () => { if (busy) return; sel = null; S = await api("/api/undo", {}); render(); };
$("flip").onclick = () => { flipped = !flipped; render(); };
$("pgn").onclick = async () => {
  const text = await (await fetch("/api/pgn")).text();
  try { await navigator.clipboard.writeText(text); $("err").textContent = ""; $("pgn").textContent = "PGN copied"; }
  catch { window.prompt("Copy the PGN:", text); }
  setTimeout(() => { $("pgn").textContent = "Copy PGN"; }, 1600);
};
(async () => { S = await api("/api/new", {pos: 518, color: "white", seconds: 0.25}); render(); })();
</script></body></html>
"""


def main():
    global ARGS
    ap = argparse.ArgumentParser(description="Play the bot in your browser.")
    ap.add_argument("--bot", default="my_bot", help="folder with bot.py or a .py file")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--variant", default="standard", help="a rule set from core/variants.py")
    ap.add_argument("--no-browser", action="store_true")
    ARGS = ap.parse_args()
    p = Path(ARGS.bot)
    p = p if p.is_absolute() else KIT / p
    ARGS.bot_file = str(p / "bot.py" if p.is_dir() else p)
    if not Path(ARGS.bot_file).is_file():
        sys.exit(f"No bot at {ARGS.bot_file}")
    new_game(518, True, 0.25)
    srv = ThreadingHTTPServer(("127.0.0.1", ARGS.port), Handler)
    url = f"http://127.0.0.1:{ARGS.port}"
    print(f"Playing {ARGS.bot_file} at {url}  (Ctrl+C to stop)")
    if not ARGS.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


ARGS = None
if __name__ == "__main__":
    main()
