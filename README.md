# AgentNet

Give a coding agent a task and a second agent the review. AgentNet passes findings back to the builder until the reviewer approves, an agent reports a blocker, or the team reaches its revision limit.

Agents read the same Git worktree. A local MCP server and SQLite coordinator track roles, paths and progress. Detached tasks run in private tmux sessions without sending keystrokes to your existing panes.

## Install on Omarchy

Run as your regular user. If you installed v0.5.0 with the one-command installer, finish active jobs and close AgentNet clients first. This command upgrades a clean, detached v0.5.0 installation in place.

```sh
curl -fsSL https://raw.githubusercontent.com/Yatha04/agentnet/v0.6.0/install.sh | bash
```

Open the local dashboard in your default browser.

```sh
~/.local/bin/agentnet dashboard
```

The [installer](install.sh) asks pacman for missing Git, tmux or uv packages. It clones the tagged release into `~/.local/share/agentnet`, links `~/.local/bin/agentnet`, and registers the skill and MCP server with the provider CLIs it finds. Keep `~/.local/bin` on PATH. On other Linux distributions and macOS, install Git, tmux and uv first. For a manual checkout run `bash Setup.command` in the repository.

Install and sign in to [Codex](https://developers.openai.com/codex/cli/) and [Claude Code](https://code.claude.com/docs/en/quickstart) for the default pair. If you add a CLI later, run `agentnet setup`. Open fresh CLI sessions to load MCP and the skill. Provider calls use your account and may incur charges.

## Start a task

From the root of a trusted Git worktree, try a small change.

```sh
agentnet run parity "Add is_even(n) to even.py. Write and run tests for negative numbers, zero and positive numbers. Do not commit."
agentnet watch parity
```

Codex builds and Claude Fable 5.2 reviews by default. Use `--builder` and `--reviewer` to select `codex`, `sol` (gpt-6.2-sol), `claude`, `opus` or `fable` (claude-fable-5-2). Check that your account supports the selected models. Each step starts a fresh process with the goal, stage, latest note and file paths. Closing your terminal or pressing Ctrl-C in watch leaves the task running.

Codex uses workspace-write for implementation and read-only for review. Its managed runs ignore user configuration and rules. Claude can read, search and, as builder, edit files. It has no shell tool to run tests. Check the reported verification. Only use trusted projects and review changes before committing. Host hooks and subprocesses can operate outside AgentNet's controls.

## Dashboard

![Workflow map with sample data](docs/dashboard.png)

Run `agentnet dashboard` on the same computer as your agents. The server binds to IPv4 loopback and prints a private link. Keep the link private. Anyone with access to that link on the machine can read local tasks and use operator controls. Use `--no-open` to print the link without opening a browser or `--port 8765` to prefer a port. If occupied, AgentNet chooses a free one.

Press `/` to switch networks or search by folder. Drag to explore the workflow, select a stage to see its runs, or open Activity for handoffs and review notes. Use + and − to zoom and 0 to fit. The network status and three-dot menu open details and controls. The last 200 events are available in the dashboard. Use `agentnet history NAME` for the full log. A green Live indicator means the dashboard can read the local store. The dashboard never sends model requests or acknowledges a handoff just by observing.

Pause, resume, cancel and archive require confirmation. A stale step is rejected. Stop any active writer and verify its subprocesses have stopped before releasing a worktree. Closing the tab leaves the server running. Use Ctrl-C in its terminal to stop the dashboard without affecting agents.

## Use an existing session

In tmux, ask your agent to act as builder.

> Use AgentNet in tmux to add tests for the login form. Have Codex review them and fix any issues until approved.

The builder calls `recruit` with `transport="tmux"`, then waits for a private reviewer. This also works in a local MCP client with access to the same tools and filesystem. Request `plan_first` for a separate plan review or `mode="review"` to inspect existing work without edits. Plan review requires an interactive builder.

- **super.engineering** supports native recruitment and handoffs. A designated reviewer takes priority, followed by a previous reviewer in that worktree. A busy designated reviewer stays busy. Use `agentnet chats` and `agentnet pair --help` for manual pairing.
- **Two standalone CLIs** can use `start` and `join` with the same network name and Git root. Set `AGENTNET_STDIO_ONLY=1` on the MCP server to disable host discovery. Keep both sessions active. A wait lasts up to ten minutes, and an idle CLI may need a prompt to check status. If the host supplies no stable thread ID, identity lasts only for that MCP process. Never supply member keys.

## Monitor and recover

Use a unique name for each task. `agentnet status NAME` shows the current role, step, reservation, handoff and any error. `agentnet history NAME` shows transitions. A queued handoff means the host accepted it. A received handoff means the recipient checked in.

Only one builder holds the writer reservation per worktree. Other builds queue in order. Reviews and plans can overlap. Submitting releases the reservation. If tracked or non-ignored untracked content changes during review, the builder must resubmit. Ignored files, external symlink targets and Git history are outside the check. Submodules are unsupported. A fourth revision request blocks the workflow.

- **Waiting** means a participant needs to join. **Blocked** requires a decision. **Suspended** releases the current assignment. Resume uses a new step. Completed and cancelled networks can be archived.
- **Stalled** can mean a failed launch, invalid verdict or lost worker. Check the reason and provider login. Managed provider turns time out after 20 minutes. A surviving writer can retain its lock. Check for remaining subprocesses before releasing any worktree.
- To inspect a managed turn use `tmux -L SOCKET attach -r -t agentnet` with the current `tmux_socket` from status. To interrupt that specific worker, verify the socket again and use `tmux -L SOCKET kill-session -t agentnet`. Lifecycle controls do not kill existing processes.
- After confirming edits have stopped, use `agentnet suspend NAME --step N --released` or `cancel` with the current step. This may wake the next writer. Check status again before `agentnet resume NAME --step N` or `archive`. Resume authorizes a new attempt.
- Reopening MCP restarts the local coordinator after a reboot. Interrupted model processes need recovery. For super.engineering, confirmed inactivity can suspend an assignment after 15 minutes and two idle checks at least a minute apart. Unknown host status keeps the reservation.

## Local data and upgrades

The default store is `~/.agentnet/networks.db`. New plans and long findings live under `~/.agentnet/networks/NAME/`. Existing project files stay in place. Keep secrets out of prompts and notes. Set `AGENTNET_HOME` consistently across clients to isolate another store.

Setup preserves conflicting registrations and links. To upgrade an older checkout, stop all jobs and clients, wait for the old coordinator to exit, and back up the installation and store. Replace the release files at the same registered path, run `bash Setup.command` and restart clients. Never run two versions against the same store. Old unfinished assignments retain their reservation. Confirm the old worker has stopped before suspending or cancelling them. Use `agentnet reconnect --help` to recover an unbound managed seat.

To disconnect, run `codex mcp remove agentnet` and `claude mcp remove --scope user agentnet` for configured clients. Remove only the links setup created in `~/.local/bin`, `~/.codex/skills` and `~/.claude/skills`. This preserves local history.

## Tests

Run from the checkout. The suites use temporary stores, real MCP clients and isolated tmux servers with simulated provider commands. They require no provider credentials.

```sh
uv run test_agentnet.py
uv run test_lifecycle.py
uv run test_tmux.py
uv run test_dashboard.py
bash test_install.sh
```
