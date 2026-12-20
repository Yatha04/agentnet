#!/bin/sh
set -eu

main() {
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) pkg=agentnet-linux-x86_64 ;;
    Linux-aarch64|Linux-arm64) pkg=agentnet-linux-arm64 ;;
    Darwin-arm64) pkg=agentnet-macos-arm64 ;;
    *) echo "Unsupported platform. Build AgentNet from source." >&2; exit 1 ;;
  esac
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  cd "$tmp"
  curl -fsSL "https://github.com/Yatha04/agentnet/releases/download/v0.7.0/$pkg.tar.gz" -o "$pkg.tar.gz"
  cat > checksums <<'SUMS'
f818d59d42755ad925267461b1b2a4aef0986d51ef7879084fdc7d99fcca9607  agentnet-linux-arm64.tar.gz
eeafd3f50bfe3fbf9bb5aab83ff131ca8f9fdeb3042b0891c683c0c97350f369  agentnet-linux-x86_64.tar.gz
c8b3663829c33339eb8b19e338a9fea4a8624491c536e5e292c542da252795cd  agentnet-macos-arm64.tar.gz
SUMS
  grep -F "  $pkg.tar.gz" checksums > selected
  if command -v sha256sum >/dev/null; then
    sha256sum -c selected
  else
    shasum -a 256 -c selected
  fi
  tar -xzf "$pkg.tar.gz"
  "./$pkg/install.sh" </dev/null
}

main
