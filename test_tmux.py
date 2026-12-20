# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""Real isolated tmux servers with stub CLIs. Never use the user's providers."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

import agentnet as a

FAKE = r'''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
prompt = sys.stdin.read()
data = json.loads(prompt[prompt.index('{"goal":'):])
goal = data["goal"]
provider = Path(sys.argv[0]).name
with open(os.environ["TRACE"], "a") as f:
    print(provider, data["stage"], file=f)
if goal == 'bad':
    print("approve")
    sys.exit(0)
if goal == 'error':
    sys.exit(7)
if goal == 'orphan':
    for _ in range(200):
        if Path("release").exists():
            sys.exit(0)
        time.sleep(.05)
    sys.exit(1)
if goal == 'slow':
    time.sleep(120)
if provider == "claude":
    assert "--strict-mcp-config" in sys.argv and "claude-fable-5-2" in sys.argv
    assert sys.argv[sys.argv.index("--tools")+1] == "Read,Glob,Grep"
    action = "changes" if data["revisions"] == 0 and goal.startswith("revise") else "approve"
    print(json.dumps(dict(subtype="success", structured_output=dict(action=action, note="observed"))))
else:
    assert "workspace-write" in sys.argv
    Path("result").write_text("updated")
    print(json.dumps(dict(action="submit", note="done")))
'''


def get(name):
    with a.db() as c:
        return a.load(c, name)


def until(name, predicate):
    for _ in range(300):
        n = get(name)
        if predicate(n):
            return n
        time.sleep(.1)
    raise AssertionError(a.view(n))


def run(name, goal):
    return a.deliver(a.create(name, str(repo), goal, False, {"builder":a.tm.target("codex"),
                                                            "reviewer":a.tm.target("fable")}))


def orphan():
    targets = {"builder":"tmux:codex", "reviewer":"tmux:fable"}
    try:
        a.create("plan", str(repo), "plan", True, targets)
    except ValueError as exc:
        assert "interactive builder" in str(exc)
    else:
        raise AssertionError("managed plan builder accepted")
    n = a.create("orphan", str(repo), "orphan", False, targets)
    n["socket"] = "an-" + "a"*20
    a.record(n, "sending", 1)
    with a.db() as c:
        a.save(c, n)
    with subprocess.Popen([sys.executable, a.__file__, "_turn", "orphan", "1", n["socket"]]) as wrapper:
        try:
            until("orphan", lambda _:trace.read_text().count("codex build")==7)
            wrapper.kill()
            wrapper.wait(timeout=5)
            assert a.worker_live(get("orphan")), "surviving CLI lost the lock"
            a.sweep()
            assert get("orphan")["writer"] and get("orphan")["assignment"]=="working"
        finally:
            (repo/"release").touch()
    until("orphan", lambda n:not a.worker_live(n))
    a.sweep()
    assert get("orphan")["assignment"] == "stalled"


def exercise():
    run("loop", "revise $(touch INJECTED); ' $HOME")
    done = until("loop", lambda n:n["state"]=="completed")
    assert done["step"] == 5 and done["revisions"] == 1 and not (repo/"INJECTED").exists()
    assert trace.read_text().splitlines() == ["codex build","claude review"] * 2
    with patch.dict(os.environ, TMUX="/unused,2,0", TMUX_PANE="%1"):
        n = a.recruit("manual",str(repo),"inspect","fable",mode="review")
        assert n["reviewer"] == "tmux:fable" and not n["writer"]
        a.finish("manual","builder",1,"submit","ready")
        until("manual",lambda n:n["state"]=="completed")
    for name in ("bad","error"):
        run(name,name)
        x = until(name,lambda n:n["assignment"]=="stalled")
        assert x["writer"] and x["step"]==1 and x["reason"]
        assert a.deliver(x)["delivery"]=="stalled"
        with a.db() as c:
            a.control(c,x,"cancel",True)
    run("slow","slow")
    n = until("slow", lambda n:a.worker_live(n))
    assert run("queue","ok")["state"]=="queued"
    a.turn("slow",1,n["socket"])
    try:
        with a.db() as c:
            a.control(c,n,"cancel",True)
    except ValueError:
        pass
    else:
        raise AssertionError("released a live writer")
    until("slow",lambda _:trace.read_text().count("codex build")==5)
    subprocess.run(["tmux","-L",n["socket"],"kill-server"],check=True)
    for _ in range(100):
        if not a.worker_live(n):
            break
        time.sleep(.1)
    a.sweep()
    assert get("slow")["assignment"]=="stalled" and get("queue")["state"]=="queued", a.view(get("slow"))
    with a.db() as c:
        a.control(c,a.load(c,"slow"),"suspend",True)
    a.sweep()
    until("queue",lambda n:n["state"]=="completed")
    assert trace.read_text().count("codex build") == 6
    orphan()
    print("PASS orphan lock, plan guard, tmux revision, interactive recruit, quoting, malformed output, nonzero exit, duplicate claim, dead worker, writer queue")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:
        base=Path(d).resolve()
        repo=base/"repo with spaces"
        trace=base/"trace"
        subprocess.run(["git","init","-q",repo],check=True)
        for provider in ("claude","codex"):
            file=base/provider
            file.write_text(FAKE)
            file.chmod(0o700)
        a.HOME=base/"state"
        with patch.dict(os.environ, PATH=str(base)+os.pathsep+os.environ["PATH"], TRACE=str(trace),
                        AGENTNET_HOME=str(a.HOME), AGENTNET_NO_SERVICE="1", AGENTNET_STDIO_ONLY="1"):
            exercise()
