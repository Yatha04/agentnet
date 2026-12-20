"""Real isolated tmux servers with stub CLIs. Never use the user's providers."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import json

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



with tempfile.TemporaryDirectory() as d:
    tmp=Path(d)
    repo=tmp/"repo"
    subprocess.run(["git","init","-q",repo],check=True)
    for cli in ["claude","codex"]:
        exe=tmp/cli
        exe.write_text(FAKE)
        exe.chmod(0o700)
    os.environ.update(PATH=d+":"+os.environ["PATH"],AGENTNET_HOME=d+"/state",TRACE=d+"/trace")
    os.environ.pop("AGENTNET_NO_SERVICE",None)
    def call(*args,fail=False):
        result=subprocess.run([os.environ["BINARY"],*args],cwd=repo,capture_output=True,text=True,timeout=10)
        assert bool(result.returncode)==fail,result.stderr
        if not fail:return json.loads(result.stdout)
    def until(name,key,value):
        for _ in range(200):
            row=call("status",name)
            if row[key]==value:return row
            time.sleep(.1)
        raise AssertionError(row)
    call("run","loop","revise")
    assert until("loop","state","completed")["revisions"]==1
    assert (tmp/"trace").read_text().splitlines()==["codex build","claude review"]*2
    for goal in ["bad","error"]:
        call("run",goal,goal)
        row=until(goal,"assignment","stalled")
        assert row["writer"]
        call("cancel",goal,"--step","1",fail=True)
        call("cancel",goal,"--step","1","--released")
    call("run","slow","slow")
    row=until("slow","assignment","working")
    try:
        call("suspend","slow","--step","1","--released",fail=True)
    finally:
        subprocess.run(["tmux","-L",row["tmux_socket"],"kill-server"],check=True)
    until("slow","assignment","stalled")
