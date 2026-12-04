#!/usr/bin/env bash
# Test-farm setup (idempotent): Python packages, fastchess and Stockfish for Linux x86-64, then the
# parity check (tools/bench.py node count must equal the Mac's for the same commit).
set -euo pipefail
cd "$(dirname "$0")/.."

python -m pip install -q --disable-pip-version-check -r requirements.txt -r tools/farm/requirements.txt
mkdir -p tools/bin runs

fetch_binary() {   # fetch_binary URL NAME-PATTERN DEST: download a release archive, keep one binary
    local url=$1 pattern=$2 dest=$3 tmp
    tmp=$(mktemp -d)
    curl -sSLf -o "$tmp/archive" "$url"
    tar -xf "$tmp/archive" -C "$tmp"
    cp "$(find "$tmp" -type f -name "$pattern" -perm -u+x | head -1)" "$dest"
    chmod +x "$dest"
    rm -rf "$tmp"
}

[ -x tools/bin/fastchess ] || fetch_binary \
    https://github.com/Disservin/fastchess/releases/download/v1.8.3-alpha/fastchess-linux-x86-64.tar \
    'fastchess' tools/bin/fastchess
[ -x tools/bin/stockfish ] || fetch_binary \
    https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz \
    'stockfish*' tools/bin/stockfish

python --version
python -c "import chess, numpy; print('python-chess', chess.__version__, '| numpy', numpy.__version__)"
tools/bin/fastchess -version | head -1
printf 'uci\nquit\n' | tools/bin/stockfish | grep -m1 'id name'
echo "cores: $(nproc) logical"
python tools/bench.py --quiet
