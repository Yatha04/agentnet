"""HTTP integration checks against an isolated coordinator. No live agents."""
import json
import os
import subprocess
import tempfile
from http.client import HTTPConnection
from pathlib import Path

from types import SimpleNamespace
import sqlite3


def test(server, repo):
    origin = "http://" + server.host

    def request(path="/api", data=None, **extra):
        client = HTTPConnection(server.host, timeout=5)
        headers = {"Authorization":"Bearer "+server.token, "Origin":origin,
                   "Content-Type":"application/json"} | extra
        client.request("GET" if data is None else "POST", path, None if data is None else json.dumps(data), headers)
        res = client.getresponse()
        body = res.read()
        client.close()
        return res.status, body, res.getheader("ETag")

    for path in ("/","/mark.svg","/style.css","/app.js"):
        assert request(path)[0] == 200
    assert request("/../agentnet.py")[0] == 404
    assert request(Authorization="")[0] == 403
    assert request(Origin="https://example.org")[0] == 403
    assert request(Host="example.org")[0] == 403
    assert request("/api?name=%0a")[0] == 400
    assert json.loads(request()[1]) == {"rows":[], "detail":None}
    assert not home.exists()
    for name in ("first","second"):
        subprocess.run([binary,"start",name,"Check <script>"],cwd=repo,check=True,stdout=subprocess.DEVNULL)
    def stored():
        with sqlite3.connect(home/"networks.db") as c:
            return json.loads(c.execute("select data from networks where name='first'").fetchone()[0])
    n=stored()
    token=n["members"]["builder"]
    path = "/api?name=first"
    code, body, tag = request(path)
    assert code == 200 and token.encode() not in body and b"members" not in body
    assert len(json.loads(body)["rows"]) == 2
    assert request(path, **{"If-None-Match":tag})[0] == 304
    assert stored()==n
    pause = dict(name="first", step=1, action="suspend", released=True)
    for headers in ({"Authorization":"Bearer wrong"}, {"Origin":"null"}, {"Content-Type":"text/plain"}):
        assert request("/control",pause,**headers)[0] == 403
    assert request("/control",pause|{"released":"yes"})[0] == 409
    assert request("/control",pause|{"step":2})[0] == 409
    assert request("/control",pause|{"action":"run"})[0] == 400
    assert request("/control",pause|{"name":"../other"})[0] == 400
    assert request("/control",pause)[0] == 200
    assert request("/control",pause)[0] == 409
    code, body, _ = request(path, **{"If-None-Match":tag})
    assert code == 200 and json.loads(body)["detail"]["state"] == "suspended"
    assert json.loads(request("/api?name=second")[1])["detail"]["writer"]
    for step,action in enumerate(("resume","cancel","archive"),2):
        assert request("/control",dict(name="first", step=step, action=action))[0] == 200
    detail = json.loads(request(path)[1])["detail"]
    assert detail["state"] == "archived" and detail["events"][0]["event"] == "archived"


with tempfile.TemporaryDirectory() as d:
    home = Path(d)/"state"
    repo = Path(d)/"repo"
    binary=os.environ["BINARY"]
    os.environ.update(AGENTNET_HOME=str(home), AGENTNET_SESSION_ID="test")
    subprocess.run(["git","init","-q",repo],check=True)
    server=subprocess.Popen([binary,"dashboard","--no-open"],stdout=subprocess.PIPE,text=True)
    try:
        server.stdout.readline()
        host,token=server.stdout.readline().strip().removeprefix("http://").split("/#")
        test(SimpleNamespace(host=host,token=token),repo)
    finally:
        server.terminate()
        server.wait(timeout=5)
