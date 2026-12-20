#!/bin/sh
# Install from an extracted release or a local source checkout.
set -eu
cd "$(dirname "$0")"
dest="$HOME/.local/bin/agentnet"
if [ -e "$dest" ] || [ -L "$dest" ]; then
  echo "Existing $dest preserved. Check your current version before upgrading." >&2
  exit 1
fi
command -v git >/dev/null || { echo "Install Git first" >&2; exit 1; }
if [ -f ./agentnet ]; then
  src=./agentnet
else
  cargo build --locked --release
  src="${CARGO_TARGET_DIR:-target}/release/agentnet"
fi
mkdir -p "$HOME/.local/bin"
install -m 755 "$src" "$dest"
"$dest" setup
echo "Restart your clients. Run $dest dashboard to follow a network."
