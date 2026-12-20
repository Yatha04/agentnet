# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""Run with uv run test_agentnet.py. No live chats or AI models."""
import asyncio
import json
from contextlib import asynccontextmanager
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import agentnet as app
os.environ["AGENTNET_NO_SERVICE"] = "1"
os.environ.pop("TMUX", None)


@asynccontextmanager
async def client(home, thread="reviewer"):
    params = StdioServerParameters(command=sys.executable, args=[app.__file__],
                                   env={**os.environ, "AGENTNET_HOME": str(home), "CODEX_THREAD_ID": thread, "CLAUDE_CODE_SESSION_ID": "", "AGENTNET_STDIO_ONLY": "1"})
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        assert {t.name for t in (await session.list_tools()).tools} == {"start", "join", "finish", "status", "recruit", "lifecycle"}

        async def call(tool, fail=False, **kwargs):
            result = await session.call_tool(tool, {"name": "demo", **kwargs})
            assert result.isError == fail, result.content
            return None if fail else json.loads(result.content[0].text)
        yield call


async def workflow(home, folder):
    async with client(home, "builder") as builder, client(home) as reviewer:
        b = await builder("start", folder=str(folder), goal="Add greeting", plan_first=True)
        r = await reviewer("join", folder=str(folder))
        assert "member_key" not in r and "member_key" not in b
        await reviewer("join", folder=str(folder))
        async with client(home, "outsider") as outsider:
            await outsider("join", folder=str(folder), fail=True)
        assert "member_key" not in await reviewer("status")
        build = dict(role="builder", action="submit", note="Ready")
        check = dict(role="reviewer", action="approve", note="Verified")
        (folder / "plan.md").write_text("Unique private plan text")
        await builder("finish", **build, step=1, plan_path="../outside", fail=True)
        assert (await builder("finish", **build, step=1, plan_path="plan.md"))["stage"] == "review_plan"
        await reviewer("finish", **check, step=2)
        file = folder / "hello.py"
        file.write_text("print('Hi')")
        waiting = asyncio.create_task(reviewer("status", after_step=3, wait_seconds=4))
        await asyncio.sleep(.15)
        sleeper = await asyncio.create_subprocess_exec(
            sys.executable, app.__file__, "wait", "demo", "3", env={**os.environ, "AGENTNET_HOME": str(home)},
            stdout=subprocess.PIPE)
        await builder("finish", **build, step=3)
        output, _ = await asyncio.wait_for(sleeper.communicate(), timeout=15)
        assert b"step 4" in output
        assert (await waiting)["stage"] == "review"
        await builder("finish", **build, step=3, fail=True)
        await builder("finish", **check, step=4, fail=True)
        await reviewer("finish", **(check | {"action": "changes", "note": "Use Hello"}), step=4)
        file.write_text("print('Hello')")
        await builder("finish", **build, step=5)
        file.write_text("print('Hello!')")
        assert (await reviewer("finish", **check, step=6))["stage"] == "build"
        await builder("finish", **build, step=7)
    async with client(home) as restarted:
        assert (await restarted("finish", **check, step=8))["stage"] == "done"
        assert (await restarted("status"))["revisions"] == 2
    assert b"Unique private plan text" not in (home / "networks.db").read_bytes()
    assert sorted(p.name for p in folder.iterdir()) == [".git", "hello.py", "plan.md"]


def native(folder):
    sent = []
    def mock_se(path, *args):
        assert path == str(folder)
        if args[0] == "agents":
            return {"response": {"agents": [
                dict(ui="chat", stable_target_id="chat:"+i, provider_key=i, capabilities={"queue": True})
                for i in ("b", "r")] + [{"ui": "terminal"}]}}
        assert args[:3] == ("agent", "send", "--to") and "--queue" in args
        sent.append((args[3], args[-1]))
        return {"kind": "ok"}
    app.se = mock_se
    app.schedule = lambda: None
    app.identity = lambda folder: ("chat:b", None)
    n = app.create("pair", str(folder), "Build", False, {"builder": "chat:b", "reviewer": "chat:r"})
    for _ in range(2):
        assert app.deliver(n)["delivery"] == "queued"
    assert len(sent) == 1
    for i in range(4):
        for role, action in [("builder", "submit"), ("reviewer", "changes")]:
            app.identity = lambda folder: ("chat:"+role[0], None)
            result = app.finish("pair", role, len(sent), action, "Check")
    assert result["stage"] == "blocked"
    assert [s[0] for s in sent] == ["id:chat:b", "id:chat:r"] * 4
    mixed = app.create("mixed", str(folder), "Build", False, {"builder": "chat:b"})
    app.identity = lambda folder: (None, None)
    app.join("mixed", str(folder))
    app.identity = lambda folder: ("chat:b", None)
    assert app.finish("mixed", "builder", 1, "submit", "ready")["delivery"] == "available via MCP"
    app.identity = lambda folder: (None, None)
    assert app.finish("mixed", "reviewer", 2, "changes", "add tests")["stage"] == "build"
    assert sent[-1][0] == "id:chat:b"


def recruitment(folder):
    sent = []
    agents = [dict(ui="chat", stable_target_id="chat:"+i, provider_key="codex", state="idle",
                   capabilities={"queue": True}) for i in ("builder", "unrelated", "reviewer")]

    launches = []

    def host(path, *args):
        if args[:2] == ("layout", "run"):
            assert args[args.index("--ui")+1] == "chat"
            launches.append(args)
            agents.append(dict(agents[1], stable_target_id="chat:new", label="agentnet-codex"))
            return {}
        if args[0] == "layout":
            return {"response": {"targets": agents[:1]}}
        if args[:2] == ("agents", "list"):
            return {"response": {"agents": agents}}
        sent.append(args[3])
        return {}

    app.se = host
    app.schedule = lambda: None
    app.identity = lambda folder: ("chat:builder", None)
    n = app.create("old", str(folder), "previous", False, {"builder": "chat:builder", "reviewer": "chat:reviewer"})
    app.finish("old", "builder", 1, "submit", "ready")
    app.identity = lambda folder: ("chat:reviewer", None)
    app.finish("old", "reviewer", 2, "approve", "ok")
    app.identity = lambda folder: ("chat:builder", None)
    agents[2]["state"] = "working"
    try:
        app.recruit("auto", str(folder), "test", "codex")
    except ValueError as error:
        assert "No eligible" in str(error)
    else:
        raise AssertionError("Must not recruit a busy or unrelated chat")
    agents[2]["state"] = "idle"
    b = app.recruit("auto", str(folder), "test", "codex")
    assert b["reviewer"] == "chat:reviewer"
    app.finish("auto", "builder", 1, "submit", "ready")
    assert "member_key" not in b
    app.identity = lambda folder: ("chat:reviewer", None)
    app.finish("auto", "reviewer", 2, "approve", "ok")
    app.identity = lambda folder: ("chat:builder", None)
    assert sent[-2:] == ["id:chat:reviewer", "id:chat:builder"]
    agents[1]["label"] = "agentnet-codex"
    assert app.recruit("preferred", str(folder), "new task", "codex")["reviewer"] == "chat:unrelated"
    assert not launches
    del agents[1]["label"]
    clean = folder.parent / "new repo"
    subprocess.run(["git", "init", "-q", clean], check=True)
    assert app.recruit("first", str(clean), "test", "codex")["reviewer"] == "chat:new"
    assert len(launches) == 1


def age_handoff(name, seconds):
    with app.db() as c:
        n = app.load(c, name)
        n["handoff"]["time"] -= seconds
        app.save(c, n)


def terminals(folder):
    from unittest.mock import patch
    builder = dict(ui="terminal", provider_key="claude", session_registered=True,
                   stable_target_id="terminal:t", session_id="s1", ok=True, can_send=True,
                   phase="idle", has_active_turn=False)
    reviewer = dict(ui="chat", provider_key="codex", model="gpt-6.2-sol", label="agentnet-codex",
                    stable_target_id="chat:r", state="idle", capabilities={"queue": True})
    sent = []
    caller = builder

    def host(path, *args):
        if args[0] == "layout":
            return {"response": {"targets": [caller if "--self" in args else builder]}}
        if args[0] == "agents":
            return {"response": {"agents": [builder, reviewer]}}
        assert args[:2] == ("agent", "send")
        assert "member_key" not in str(args)
        sent.append(args)
        if len(sent) == 1:
            raise subprocess.TimeoutExpired("se", 15)
        return {"kind": "ok"}

    with patch.object(app, "se", host), patch.object(app, "schedule"), patch.object(app.time, "sleep"):
        network = app.recruit("terminal", str(folder), "plan", "sol", True)
        plan = Path(network["workspace"]) / "plan.md"
        plan.write_text("First plan")
        assert "member_key" not in network
        with patch.object(app, "status", return_value={"step": 2, "next":"reviewer", "joined":["reviewer"]}):
            app.finish("terminal", "builder", 1, "submit", "review plan", str(plan))
        assert app.status("terminal")["handoff"]["state"] == "unconfirmed"
        age_handoff("terminal", 6)
        app.sweep()
        age_handoff("terminal", 91)
        app.sweep()
        assert len(sent) == 2 and sent[0] == sent[1]
        assert app.status("terminal")["handoff"]["state"] == "stalled"
        caller = reviewer
        assert app.status("terminal")["handoff"]["state"] == "received"
        plan.write_text("Changed plan")
        result = app.finish("terminal", "reviewer", 2, "approve", "ok")
        assert result["stage"] == "plan" and result["revisions"] == 1
        assert sent[-1][3] == "id:terminal:t" and "--queue" not in sent[-1]
        age_handoff("terminal", 91)
        app.sweep()
        assert len(sent) == 3
        caller = builder
        assert app.status("terminal")["handoff"]["state"] == "received"
        with patch.object(app, "status", return_value={"step": 4, "next":"reviewer", "joined":["reviewer"]}):
            app.finish("terminal", "builder", 3, "submit", "revised", str(plan))
        caller = reviewer
        builder["session_id"] = "another-session"
        assert app.finish("terminal", "reviewer", 4, "approve", "ok")["delivery"] == "session changed"
        assert len(sent) == 4
        caller = builder
        try:
            app.finish("terminal", "builder", 5, "submit", "wrong owner")
        except ValueError:
            pass
        else:
            raise AssertionError("reused terminal must not inherit membership")

        builder.update(provider_key="codex", session_id="new-codex")
        reviewer.update(provider_key="claude", model="claude-opus-5-5", label="agentnet-claude")
        other = folder.parent / "reverse"
        subprocess.run(["git", "init", "-q", other], check=True)
        assert app.recruit("reverse", str(other), "test", "opus")["reviewer"] == "chat:r"
        third = folder.parent / "both"
        subprocess.run(["git", "init", "-q", third], check=True)
        app.start("both", str(third), "test")
        reviewer.update(ui="terminal", session_registered=True, stable_target_id="terminal:second", session_id="s2")
        caller = reviewer
        assert app.join("both", str(third))["wake_enabled"] == ["builder", "reviewer"]
        with app.db() as c:
            legacy = app.load(c, "both")
            legacy["targets"].pop("builder")
            legacy["terminals"].pop("builder")
            legacy["members"]["builder"] = "a"*32
            app.save(c, legacy)
        with patch.object(Path, "cwd", return_value=third):
            result = app.reconnect("both", "builder", "terminal:t")
            assert "builder" in result["wake_enabled"] and "a"*32 not in str(result)
            try:
                app.reconnect("both", "builder", "terminal:t")
            except ValueError:
                pass
            else:
                raise AssertionError("Cannot replace an existing managed seat")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        base = Path(d).resolve()
        folder = base / "shared repo"
        app.HOME = base / "state"
        subprocess.run(["git", "init", "-q", folder], check=True)
        (base / "outside").write_text("not a plan")
        asyncio.run(workflow(app.HOME, folder))
        second = base / "second"
        subprocess.run(["git", "init", "-q", second], check=True)
        terminal_repo = base / "terminal"
        subprocess.run(["git", "init", "-q", terminal_repo], check=True)
        terminals(terminal_repo)
        recruitment(second)
        native(folder)
        print("PASS: terminal identity, recovery, bounded retry, recruitment, verdict routing, two MCP clients, plan, changes, stale approval, restart, routing and loop limit")
