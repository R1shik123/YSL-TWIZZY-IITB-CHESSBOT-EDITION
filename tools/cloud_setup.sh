#!/usr/bin/env bash
# Run on Ubuntu with GH_TOKEN exported. Optional argument: clone directory.
# Source this file to make gitauth available for later pulls and pushes.
gitauth() (
    set +x
    set +o history
    : "${GH_TOKEN:?Export a GitHub token with access to the repository}"
    auth=$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)
    unset GH_TOKEN
    # Limit the header to GitHub and pass it in the child environment, outside argv.
    GIT_TERMINAL_PROMPT=0 GIT_CONFIG_COUNT=2 \
        GIT_CONFIG_KEY_0=http.https://github.com/.extraheader \
        GIT_CONFIG_VALUE_0="AUTHORIZATION: basic $auth" \
        GIT_CONFIG_KEY_1=credential.helper GIT_CONFIG_VALUE_1= git "$@"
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
