# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""Run with uv run tests/mcp_client.py. No live chats or AI models."""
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

BIN=os.environ["BINARY"]
os.environ["AGENTNET_NO_SERVICE"] = "1"
os.environ.pop("TMUX", None)


@asynccontextmanager
async def client(home, thread="reviewer"):
    params = StdioServerParameters(command=BIN,
                                   env={**os.environ, "AGENTNET_HOME": str(home), "AGENTNET_SESSION_ID": "", "CODEX_THREAD_ID": thread, "CLAUDE_CODE_SESSION_ID": "", "AGENTNET_STDIO_ONLY": "1"})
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
            BIN, "wait", "demo", "3", env={**os.environ, "AGENTNET_HOME": str(home)},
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

with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)/"repo"
    subprocess.run(["git","init","-q",folder],check=True)
    asyncio.run(workflow(Path(tmp)/"state",folder))
