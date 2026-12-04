#!/usr/bin/env bash
# Run on Ubuntu with GH_TOKEN exported. Optional argument: clone directory.
# Source this file to make gitauth available for later pulls and pushes.
gitauth() (
    set +x
    set +o history
    : "${GH_TOKEN:?Export a GitHub token with access to the repository}"
    auth=$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)
    unset GH_TOKEN
    # Use a command-local header so clone, pull and push never persist credentials.
    GIT_TERMINAL_PROMPT=0 GIT_TRACE=0 GIT_TRACE_CURL=0 GIT_CURL_VERBOSE=0 \
        GIT_TRACE2=0 GIT_TRACE2_EVENT=0 GIT_TRACE2_PERF=0 \
        git -c "http.https://github.com/.extraheader=AUTHORIZATION: basic $auth" \
        -c credential.helper= "$@"
)

if [[ ${BASH_SOURCE[0]} != "$0" ]]; then
    return
fi

set +x
set +o history
set -euo pipefail
: "${GH_TOKEN:?Export a GitHub token with read access to the repository}"
repo=https://github.com/R1shik123/YSL-TWIZZY-IITB-CHESSBOT-EDITION.git
destination=${1:-YSL-TWIZZY-IITB-CHESSBOT-EDITION}
case "$(uname -m)" in
    x86_64) platform=x86-64 ;;
    aarch64) platform=arm64 ;;
    *) echo "No fastchess build for $(uname -m)" >&2; exit 1 ;;
esac

apt=(apt-get)
if (( EUID != 0 )); then apt=(sudo apt-get); fi
env -u GH_TOKEN "${apt[@]}" update
env -u GH_TOKEN "${apt[@]}" install -y git curl ca-certificates
gitauth clone -- "$repo" "$destination"
unset GH_TOKEN
cd -- "$destination"

if ! apt-cache show python3.11 python3.11-venv 2>/dev/null | grep '^Package: python3.11-venv$' >/dev/null; then
    "${apt[@]}" install -y software-properties-common
    if (( EUID == 0 )); then
        add-apt-repository -y ppa:deadsnakes/ppa
    else
        sudo add-apt-repository -y ppa:deadsnakes/ppa
    fi
    "${apt[@]}" update
fi
"${apt[@]}" install -y python3.11 python3.11-venv stockfish
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
release=v1.8.3-alpha
curl --fail --location --retry 3 \
    "https://github.com/Disservin/fastchess/releases/download/$release/fastchess-linux-$platform.tar" \
    --output "$scratch/fastchess.tar"
tar -xf "$scratch/fastchess.tar" -C "$scratch"
install -Dm755 "$scratch/fastchess-linux-$platform/fastchess" tools/bin/fastchess
tools/bin/fastchess --version
/usr/games/stockfish --help
