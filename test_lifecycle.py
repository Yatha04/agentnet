# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""Lifecycle and recovery checks. Uses an isolated store and a simulated clock."""
import os
import sys
import time
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

import agentnet as a


def check(name):
    with a.db() as c:
        return a.load(c, name)


def reject(f, *args):
    try:
        f(*args)
    except ValueError:
        return
    raise AssertionError("Expected refusal")


def exercise(folder):
    def start(name, mode="write"):
        return a.start(name, str(folder), "Test lifecycle", mode=mode)
    def sweep(now, signal):
        with patch.object(a,"health",return_value=signal), patch.object(a.time, "time", return_value=now):
            a.sweep()

    with ThreadPoolExecutor(2) as pool:
        pair = list(pool.map(start, ["first", "second"]))
    assert {n["state"] for n in pair} == {"queued", "active"}
    owner, queued = sorted(pair,key=lambda n: not n["writer"])
    o, q = owner["name"], queued["name"]
    assert check(q)["waiting_for"] == o
    for name in ("read1","read2"):
        n=start(name, "review")
        assert n["state"]=="active" and not n["writer"]
    a.finish("read1","builder",1,"submit","inspect")
    with patch.object(a,"SESSION","reviewer"):
        a.join("read1",str(folder))
        assert a.finish("read1","reviewer",2,"changes","needs edits")["state"]=="blocked"
    reject(a.finish, q,"builder",1,"submit","no reservation")
    reject(a.lifecycle,o,"suspend",1)
    now = owner["last_active"]
    sweep(now + 1900,"working")
    assert check(o)["writer"]
    sweep(now + 3900,"unknown")
    assert check(o)["health"] == "needs attention" and check(q)["state"]=="queued"
    sweep(now + 4000,"idle")
    assert check(o)["writer"]
    sweep(now + 4070,"idle")
    assert check(o)["state"]=="suspended" and check(q)["writer"]
    reject(a.finish,o,"builder",1,"submit","old")
    assert a.lifecycle(o,"resume",2)["state"]=="queued"
    assert start("fourth")["waiting_for"] == q
    assert a.lifecycle(q,"cancel",2,True)["state"]=="cancelled"
    assert a.lifecycle(q,"archive",3)["state"]=="archived"
    assert check(o)["writer"] and check(o)["step"]==4
    assert check("fourth")["waiting_for"] == o
    a.lifecycle("fourth","cancel",1)
    reject(a.finish,q,"builder",2,"submit","obsolete")
    assert any(row["event"]=="confirmed idle" for row in a.lifecycle(o,"history")["events"])
    a.finish(o,"builder",4,"submit","check")
    assert check(o)["state"]=="waiting" and not check(o)["writer"]
    assert start("third")["writer"]
    with patch.object(a,"SESSION","reviewer"):
        assert a.join(o,str(folder))["state"]=="active"
        (folder/"changed").write_text("new")
        n=a.finish(o,"reviewer",5,"approve","stale")
        assert n["state"]=="queued" and n["revisions"]==1
    a.lifecycle("third","cancel",1,True)
    assert check(o)["writer"]
    assert a.lifecycle(o,"suspend",7,True)["state"]=="suspended"
    assert a.lifecycle(o,"resume",8)["writer"]
    reject(a.finish,o,"builder",7,"submit","old")
    assert a.finish(o,"builder",9,"block","needs help")["state"]=="blocked"
    assert a.lifecycle(o,"resume",10)["writer"]
    assert a.lifecycle(o,"cancel",11,True)["state"]=="cancelled"
    assert sqlite3.connect(a.HOME/"networks.db").execute("pragma integrity_check").fetchone()[0]=="ok"


def recovery(folder):
    a.start("old", str(folder), "previous release")
    with a.db() as c:
        c.execute("UPDATE networks SET data=json_remove(data,'$.state','$.writer','$.mode') WHERE name='old'")
    assert a.start("new", str(folder), "next job")["state"] == "queued"
    assert check("old")["state"] == "legacy"
    reject(a.lifecycle, "old", "cancel", 1, True)
    env = dict(os.environ, AGENTNET_HOME=str(a.HOME))
    command = [sys.executable, a.__file__]
    def cli(*args):
        return subprocess.run(command + list(args), env=env, capture_output=True, timeout=15)
    assert cli("cancel","old","--step","1").returncode
    assert cli("cancel","old","--step","1","--released").returncode == 0
    assert check("new")["writer"] and check("old")["state"] == "cancelled"
    for attempt in range(2):
        with a.db() as c:
            n = a.load(c, "new")
            n.update(health="unverified", lease_until=0)
            a.save(c, n)
        with subprocess.Popen(command + ["_service"], env=env) as worker:
            try:
                for _ in range(200):
                    if check("new")["health"] == "unknown":
                        break
                    time.sleep(.05)
                assert check("new")["health"] == "unknown" and check("new")["writer"]
                assert cli("_service").returncode == 0 and worker.poll() is None
            finally:
                worker.terminate()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as t, patch.dict(os.environ, AGENTNET_NO_SERVICE="1", AGENTNET_STDIO_ONLY="1"):
        a.HOME = Path(t)/"state"
        repository = Path(t)/"repo"
        subprocess.run(["git","init","-q", repository],check=True)
        exercise(repository)
        recovery(repository)
        print("PASS concurrent writers, reviews, recovery, expiry, stale results, controls, audit trail, legacy protection and coordinator restart")
