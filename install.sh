#!/usr/bin/env bash
# Install a tagged release for the current user. Run setup only after a complete download.
set -euo pipefail

main() {
  local repo=https://github.com/Yatha04/agentnet.git version=v0.6.0
  local dest="$HOME/.local/share/agentnet" dep
  local missing=()
  export PATH="$HOME/.local/bin:$PATH:/opt/homebrew/bin:/usr/local/bin"
  for dep in git tmux uv; do
    if ! command -v "$dep" >/dev/null; then missing+=("$dep"); fi
  done
  if (( ${#missing[@]} )); then
    if ! command -v pacman >/dev/null; then
      echo "Install ${missing[*]} and run this command again." >&2
      return 1
    fi
    echo "Installing missing packages with pacman: ${missing[*]}"
    sudo pacman -S --needed "${missing[@]}" </dev/tty
  fi

  if [[ -e "$dest" || -L "$dest" ]]; then
    if [[ -L "$dest" || ! -d "$dest/.git" ||
          "$(git -C "$dest" config --get remote.origin.url)" != "$repo" ||
          -n "$(git -C "$dest" status --porcelain)" ]]; then
      echo "Left existing $dest untouched. See the README for upgrades." >&2
      return 1
    fi
    local current
    current=$(git -C "$dest" describe --tags --exact-match HEAD 2>/dev/null || true)
    if [[ "$current" == v0.5.0 ]] && ! git -C "$dest" symbolic-ref -q HEAD >/dev/null; then
      echo "Upgrading the clean AgentNet v0.5.0 checkout to $version"
      git -C "$dest" fetch --depth 1 origin "refs/tags/$version:refs/tags/$version"
      git -C "$dest" checkout --detach "refs/tags/$version"
    elif [[ "$current" != "$version" ]]; then
      echo "Left existing $dest untouched. See the README for upgrades." >&2
      return 1
    fi
  else
    mkdir -p "$(dirname "$dest")"
    git -c advice.detachedHead=false clone --depth 1 --branch "$version" "$repo" "$dest"
  fi
  bash "$dest/Setup.command"
}

main
