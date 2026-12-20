#!/usr/bin/env bash
set -eu
export PATH="$HOME/.local/bin:$PATH:/opt/homebrew/bin:/usr/local/bin"
cd "$(dirname "$0")"
echo 'AgentNet  •  Connecting Claude Code and Codex'
echo 'This adds the AgentNet skill and local MCP server. Existing entries are preserved.'
for dep in git uv; do
  command -v "$dep" >/dev/null || { echo "Install $dep first, then reopen Setup.command. See README.md."; exit 1; }
done
uv_path=$(command -v uv)
"$uv_path" run --script "$PWD/agentnet.py" --help >/dev/null
mkdir -p "$HOME/.local/bin"
link="$HOME/.local/bin/agentnet"
if [[ ! -e "$link" && ! -L "$link" ]]; then
  ln -s "$PWD/agentnet.py" "$link"
elif [[ ! "$link" -ef "$PWD/agentnet.py" ]]; then
  echo "Existing $link left unchanged. See README.md to upgrade."
  exit 1
fi
if ! command -v tmux >/dev/null; then
  echo "Install tmux for autonomous terminal workers."
fi
ready=0
found=0
for host in codex claude; do
  if ! command -v "$host" >/dev/null; then
    echo "Could not find $host. Install its CLI and run setup again."
    continue
  fi
  found=$((found+1))
  if entry=$("$host" mcp get agentnet 2>/dev/null); then
    if [[ "$entry" != *"$PWD/agentnet.py"* || "$entry" == *'enabled: false'* ]]; then
      echo "$host has a different or disabled AgentNet connection. Left it unchanged."
      continue
    fi
  else
    entry=""
  fi
  skills="$HOME/.$host/skills"
  mkdir -p "$skills"
  if [[ ! -e "$skills/agentnet" && ! -L "$skills/agentnet" ]]; then
    ln -s "$PWD/agentnet" "$skills/agentnet"
  elif [[ ! "$skills/agentnet" -ef "$PWD/agentnet" ]]; then
    echo "$host has a different AgentNet skill. Left it unchanged."
    continue
  fi
  if [[ -n "$entry" ]]; then
    echo "Using existing $host connection."
  elif [[ "$host" == codex ]]; then
    codex mcp add agentnet -- "$uv_path" run --script "$PWD/agentnet.py" >/dev/null
  else
    claude mcp add --scope user agentnet -- "$uv_path" run --script "$PWD/agentnet.py" >/dev/null
  fi
  echo "✓ $host configured"
  ready=$((ready+1))
done
echo "AgentNet installed at $link"
echo 'Open the dashboard with ~/.local/bin/agentnet dashboard'
echo 'Include ~/.local/bin in PATH for the shorter agentnet command.'
if (( ready != found )); then
  echo 'Resolve the conflicts above, then run agentnet setup.'
  exit 1
fi
if (( ready )); then
  echo 'Open a fresh CLI session in tmux or super.engineering to use AgentNet.'
else
  echo 'Install and sign in to Codex or Claude Code, then run agentnet setup.'
fi
