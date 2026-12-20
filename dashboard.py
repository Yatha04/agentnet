"""Local browser interface. Observation must never acknowledge or renew an assignment."""
import errno
import json
import re
import secrets
import sqlite3
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

NAME = re.compile(r"[a-zA-Z0-9_-]{1,48}")
WEB = Path(__file__).resolve().parent / "web"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/mark.svg": ("mark.svg", "image/svg+xml")}


def agent(n, role):
    target = n["targets"].get(role, "")
    if target.startswith("tmux:"):
        return target.split(":", 1)[1]
    if target.startswith("chat:"):
        return next((p for p in ("claude", "codex") if target.startswith("chat:" + p + "-")), "chat")
    if target.startswith("terminal:"):
        return "terminal"
    return "mcp" if role in n["members"] else None


def snapshot(app, c, selected):
    has_history = c.execute("SELECT 1 FROM sqlite_master WHERE name='events'").fetchone()
    updates = dict(c.execute("SELECT name,max(t) FROM events GROUP BY name")) if has_history else {}
    rows = []
    detail = None
    for data, in c.execute("SELECT data FROM networks ORDER BY rowid DESC"):
        n = app.decode(data)
        row = {key:n.get(key) for key in ("name","state","stage","step","health","assignment","folder","mode")}
        row["updated"] = updates.get(n["name"], n.get("last_active"))
        row["delivery"] = (n.get("handoff") or {}).get("state")
        rows.append(row)
        if n["name"] == selected:
            detail = row | {k:n.get(k) for k in ("goal","writer","revisions","reason","waiting_for",
                                                  "note","plan_path","last_active","socket")}
            detail["agents"] = {r:agent(n,r) for r in ("builder","reviewer")}
            detail["owner"] = app.OWNERS.get(n["stage"])
            detail["events"] = []
            if has_history:
                detail["events"] = [dict(zip(("time","step","event","stage","state"), e))
                                    for e in c.execute("""SELECT t,step,event,stage,state FROM events
                                      WHERE name=? ORDER BY rowid DESC LIMIT 200""", (selected,))]
    return {"rows":rows, "detail":detail}


class Dashboard(ThreadingHTTPServer):
    def __init__(self, app, port=0):
        self.app = app
        self.token = secrets.token_urlsafe(32)
        self.reader = None
        self.lock = threading.Lock()
        self.source = None
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"

    def read(self, name, previous):
        with self.lock:
            path = self.app.HOME / "networks.db"
            try:
                info = path.stat()
            except FileNotFoundError:
                return None, {"rows":[], "detail":None}
            identity = (info.st_dev,info.st_ino)
            if identity != self.source:
                if self.reader:
                    self.reader.close()
                self.reader = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=1, check_same_thread=False)
                self.source = identity
            c = self.reader
            with c:
                c.execute("BEGIN")
                version = c.execute("PRAGMA data_version").fetchone()[0]
                tag = f'"{info.st_ino}-{version}-{name}"'
                if tag == previous:
                    return tag, None
                return tag, snapshot(self.app, c, name)

    def server_close(self):
        super().server_close()
        with self.lock:
            if self.reader:
                self.reader.close()


class Handler(BaseHTTPRequestHandler):
    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError):
            pass  # A navigation closed a pending poll.

    def log_message(self, *args):
        pass

    def send(self, code, data=None, mime="application/json", etag=None):
        body = b"" if data is None else data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
        if etag:
            self.send_header("ETag", etag)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self, api=True):
        h = self.headers
        return (h.get("Host") == self.server.host
                and (not api or (secrets.compare_digest(h.get("Authorization","").encode(),
                                                      ("Bearer "+self.server.token).encode())
                                 and h.get("Origin", "http://"+self.server.host) == "http://"+self.server.host)))

    def do_GET(self):
        url = urlsplit(self.path)
        if not self.allowed(url.path not in ASSETS):
            return self.send(403)
        if url.path in ASSETS:
            file, mime = ASSETS[url.path]
            return self.send(200, (WEB / file).read_bytes(), mime)
        if url.path != "/api":
            return self.send(404)
        name = parse_qs(url.query).get("name", [""])[0]
        if name and not NAME.fullmatch(name):
            return self.send(400)
        try:
            tag, result = self.server.read(name, self.headers.get("If-None-Match"))
            self.send(304 if result is None else 200, result, etag=tag)
        except sqlite3.Error:
            self.send(503, {"error":"Store unavailable. Retrying shortly."})

    def do_POST(self):
        if (not self.allowed() or self.headers.get("Origin") != "http://"+self.server.host
                or self.headers.get_content_type() != "application/json" or self.path != "/control"):
            return self.send(403)
        try:
            size = int(self.headers.get("Content-Length","0"))
            if not 0 < size <= 1024:
                return self.send(400)
            request = json.loads(self.rfile.read(size))
            name, action, step = request["name"], request["action"], request["step"]
            if (not isinstance(name,str) or not NAME.fullmatch(name) or type(step) is not int
                    or action not in ("suspend","resume","cancel","archive")):
                return self.send(400)
        except (ValueError, KeyError, TypeError):
            return self.send(400)
        app = self.server.app
        try:
            with app.db() as c:
                n = app.load(c, name)
                if step != n["step"] or n["state"] == "legacy":
                    raise ValueError("This step is no longer available. Check the current assignment.")
                app.control(c, n, action, request.get("released") is True)
            self.send(200, {"ok":True})
        except ValueError as exc:
            self.send(409, {"error":str(exc)})
        except (sqlite3.Error, OSError):
            self.send(503, {"error":"Could not apply the action. Refresh before trying again."})


def serve(app, port, launch):
    try:
        server = Dashboard(app, port)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        server = Dashboard(app)
    with server:
        url = f"http://{server.host}/#{server.token}"
        print("AgentNet dashboard · private link · Ctrl-C to stop", url, sep="\n", flush=True)
        if launch:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
