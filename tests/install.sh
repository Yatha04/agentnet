#!/bin/sh
set -eu
base=$(mktemp -d)
trap 'rm -rf "$base"' EXIT
export HOME="$base/home" PATH="$base/bin:/usr/bin:/bin" AGENTNET_HOME="$base/state"
mkdir -p "$base/bin" "$base/pkg"
cp "$BINARY" "$base/pkg/agentnet"
cp install.sh "$base/pkg"
for cli in codex claude; do
cat >"$base/bin/$cli" <<'MOCK'
#!/bin/sh
case "$2" in
get) exit 1;;
add) echo "$@" >> "$HOME/calls";;
*) exit 1;;
esac
MOCK
chmod +x "$base/bin/$cli"
done
"$base/pkg/install.sh"
test "$(wc -l < "$HOME/calls" | tr -d ' ')" = 2
cmp "$HOME/.codex/skills/agentnet/SKILL.md" agentnet/SKILL.md
cmp "$HOME/.claude/skills/agentnet/SKILL.md" agentnet/SKILL.md
if "$base/pkg/install.sh"; then exit 1; fi
cd "$base"
git init -q repo
cd repo
export PATH="$HOME/.local/bin:$PATH"
export AGENTNET_SESSION_ID=a
agentnet start xyz "check" >/dev/null
AGENTNET_SESSION_ID=b agentnet join xyz >/dev/null
agentnet finish xyz builder 1 submit "done" >/dev/null
AGENTNET_SESSION_ID=b agentnet finish xyz reviewer 2 approve "ok" | grep completed
