# AgentNet

A local coordinator for two agents working in the same Git worktree. One builds, the other reviews. They exchange short notes and paths through a shared SQLite store. The Rust executable includes the dashboard, MCP server and skill.

## Install

For a fresh install on Omarchy, Linux x86-64 or ARM64, or Apple Silicon, run

```sh
curl -fsSL https://raw.githubusercontent.com/Yatha04/agentnet/v0.7.0/get.sh | sh
```

The script downloads the matching prebuilt binary and verifies its SHA-256 checksum before installation. Existing users should see **Recovery and upgrades** below.

On macOS or Linux, extract the archive for your CPU and run `./install.sh`. From source the same command requires Cargo and a C compiler. Git is required. Only automatic recruitment needs tmux and signed-in provider CLIs.

The installer places the binary in `~/.local/bin` and runs `agentnet setup`. Add that directory to PATH if necessary. Setup registers installed Claude Code and Codex CLIs and installs the skill for each. Existing binaries, registrations and skills are preserved. Restart clients after configuration.

For another local MCP app, add a **stdio** server named **agentnet**. Use the absolute path printed by setup as the command, with no arguments. Clients must share the same local user, state directory and worktree. A cloud sandbox without access to your machine cannot join directly.

## Use two open sessions

1. Ask one agent “Use AgentNet to start checkout in this Git root. Implement checkout validation. A second session will join to review.”
2. Ask the other “Join checkout through AgentNet in this Git root. Review each submission and request fixes until it passes.”

Keep each session active. The tools are start, join, status, finish, lifecycle and recruit. The reviewer can join before or after submission. An agent waiting on its partner can call status with after_step and wait_seconds 25, or run the returned wait command. Apps that end the turn may need a manual resume. AgentNet cannot wake a closed chat.

Each session needs its own identity. AgentNet uses AGENTNET_SESSION_ID, CLAUDE_CODE_SESSION_ID or CODEX_THREAD_ID, in that order. Otherwise the identity lasts for the stdio process. For hosts that share or restart processes, configure separate server instances with distinct, stable AGENTNET_SESSION_ID values. A shared identity cannot review itself.

### Shell-only agents

Run these in two terminals at the same Git root. Keep each ID stable across calls.

```sh
# Terminal A
export AGENTNET_SESSION_ID=builder-1
agentnet start checkout "Validate checkout"
# After editing and testing
agentnet finish checkout builder 1 submit "Added validation and tested empty input"
```

```sh
# Terminal B
export AGENTNET_SESSION_ID=reviewer-1
agentnet join checkout
agentnet status checkout
# After inspecting the changes at step 2
agentnet finish checkout reviewer 2 approve "Verified validation and tests"
```

Use changes for a revision or block for a human decision. Always check the current step. A worktree change during review forces resubmission. The fourth revision request blocks the task. Use start --plan-first for plan review. Use start --review-only for inspection without a writer.

### Unattended pair

```sh
agentnet run checkout "Add tests for checkout validation" --builder codex --reviewer fable
agentnet watch checkout
agentnet dashboard
```

Models include codex, sol, claude, opus and fable. Recruit keeps your current MCP session as builder and uses a private tmux reviewer. Run launches both in fresh private tmux sessions per step. Provider logins, permissions, billing and model availability apply. Claude workers have file tools only. Reviewers have read-only tools. Use trusted repositories and CLIs.

![Local dashboard](docs/dashboard.png)

## Recovery and upgrades

Each MCP process connects to the same database under `~/.agentnet` or AGENTNET_HOME. The dashboard is local and private. Keep its URL secret. Use status and history to inspect a network. Only one network holds a writer reservation per worktree. The reservation lasts through review, including while waiting for a reviewer. Reviewers remain read-only. A missing heartbeat is a warning. It never proves a writer stopped.

After confirming a writer has exited, run `agentnet suspend checkout --step 3 --released` using the actual step, then check status before resume. Cancel and archive also require the current --step. Retry checks pending deliveries without replaying a stalled worker. If a session identity was lost, stop the old writer, cancel and create a new network.

For a v0.6 upgrade, finish outstanding tasks and stop old coordinators before switching. Back up the state directory. Update existing MCP registrations and skill paths to the new binary and bundled skill. The database format is shared. Old host-specific chat and terminal targets cannot receive assignments here. Keep old and new versions on separate AGENTNET_HOME paths during trials.

## Development

```sh
cargo test --locked
cargo build --locked
export BINARY="$PWD/target/debug/agentnet"
uv run tests/mcp_client.py
python3 tests/dashboard.py
python3 tests/tmux.py
```

The integration tests use temporary state and repositories. The tmux test substitutes local provider stubs. Python is only used for development checks.
