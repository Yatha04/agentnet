# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""HTTP integration checks against an isolated coordinator. No live agents."""
import json
import os
import subprocess
import tempfile
import threading
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import agentnet as app
from dashboard import Dashboard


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
    assert not app.HOME.exists()

    app.start("first", str(repo), "Never execute <script> or a note")
    app.start("second", str(repo), "Queue this")
    with app.db() as c:
        n = app.load(c, "first")
        token = n["members"]["builder"]
        n["handoff"] = {"step":1, "state":"pending", "to":"builder", "attempts":0, "time":1}
        app.save(c,n)
    path = "/api?name=first"
    code, body, tag = request(path)
    assert code == 200 and token.encode() not in body and b"members" not in body
    assert len(json.loads(body)["rows"]) == 2
    assert request(path, **{"If-None-Match":tag})[0] == 304
    with app.db() as c:
        assert app.load(c,"first") == n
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


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, AGENTNET_NO_SERVICE="1", AGENTNET_STDIO_ONLY="1"):
        app.HOME = Path(d).resolve() / "store"
        repo = app.HOME.parent / "repo"
        subprocess.run(["git","init","-q",repo],check=True)
        with Dashboard(app) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                test(server,repo)
            finally:
                server.shutdown()
                thread.join()
    print("PASS dashboard assets, local access, read-only observation, conditional refresh, conflict and lifecycle")
