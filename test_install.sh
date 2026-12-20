#!/usr/bin/env bash
# Exercise the public bootstrap with a local tagged repository and fake providers.
set -euo pipefail
cd "$(dirname "$0")"
for dep in git tmux uv; do command -v "$dep" >/dev/null || exit 1; done
lab=$(mktemp -d)
trap 'rm -rf "$lab"' EXIT
export HOME="$lab/test home" GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file
export GIT_CONFIG_GLOBAL="$HOME/.gitconfig"
export PATH="$lab/bin:$PATH"
mkdir -p "$HOME" "$lab/bin" "$lab/source"
cp -R .gitignore Setup.command agentnet.py tmux_runner.py dashboard.py web agentnet "$lab/source/"
git init -q "$lab/source"
git -C "$lab/source" add .
git -C "$lab/source" -c user.name=test -c user.email=test@localhost commit -qm test
git -C "$lab/source" tag v0.5.0
git -C "$lab/source" -c user.name=test -c user.email=test@localhost commit --allow-empty -qm release
git -C "$lab/source" tag v0.6.0
git config --global "url.file://$lab/source.insteadOf" https://github.com/Yatha04/agentnet.git
cat >"$lab/bin/codex" <<'STUB'
#!/usr/bin/env bash
set -eu
file="$HOME/${0##*/}.registration"
case "$1 $2" in
  "mcp get") cat "$file" ;;
  "mcp add") [[ ! -e "$file" ]] && echo "$*" >"$file" ;;
  *) exit 1 ;;
esac
STUB
chmod +x "$lab/bin/codex"
cp "$lab/bin/codex" "$lab/bin/claude"
bash install.sh
bash install.sh
dest="$HOME/.local/share/agentnet"
git -C "$dest" fetch --depth 1 origin tag v0.5.0
git -C "$dest" checkout --detach v0.5.0
bash install.sh
test "$(git -C "$dest" describe --tags --exact-match)" = v0.6.0
"$HOME/.local/bin/agentnet" --help >/dev/null
test -f "$HOME/.local/share/agentnet/web/app.js"
"$HOME/.local/bin/agentnet" dashboard --help >/dev/null
for host in claude codex; do
  test -L "$HOME/.$host/skills/agentnet"
  grep -q 'agentnet.py' "$HOME/$host.registration"
done
echo 'unrelated' > "$HOME/codex.registration"
if bash install.sh; then exit 1; fi
grep -qx unrelated "$HOME/codex.registration"
echo 'local edit' >> "$HOME/.local/share/agentnet/agentnet.py"
if bash install.sh; then exit 1; fi
grep -qx 'local edit' "$HOME/.local/share/agentnet/agentnet.py"
echo 'PASS fresh install, v0.5 upgrade, repeat setup, conflicts and local changes'
