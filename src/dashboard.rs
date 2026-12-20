use super::*;
use tiny_http::{Header, Method, Request, Response, Server};
fn snapshot(selected: &str) -> Result<V> {
    let mut rows = vec![];
    let mut detail = V::Null;
    if home().join("networks.db").try_exists()? {
        let mut c = read()?;
        let tx = c.transaction()?;
        let events = tx.table_exists(None, "events")?;
        let query = if events {
            "SELECT data,t FROM networks LEFT JOIN (SELECT name,max(t) t FROM events GROUP BY name) USING(name) ORDER BY networks.rowid DESC"
        } else {
            "SELECT data,NULL FROM networks ORDER BY rowid DESC"
        };
        let mut q = tx.prepare(query)?;
        for item in q.query_map([], |r| Ok((r.get(0)?, r.get::<_, Option<i64>>(1)?)))? {
            let (data, time) = item?;
            let n = decode(data)?;
            let mut row = pick(&n, "name state stage step health assignment folder mode");
            row["updated"] = time.map_or_else(|| n["last_active"].clone(), V::from);
            row["delivery"] = n["handoff"]["state"].clone();
            if n["name"] == selected {
                detail = row.clone();
                for key in
                    "goal writer revisions reason waiting_for note plan_path last_active socket"
                        .split_whitespace()
                {
                    detail[key] = n[key].clone();
                }
                for role in ["builder", "reviewer"] {
                    detail["agents"][role] = if n["members"].get(role).is_none() {
                        V::Null
                    } else {
                        json!(
                            s(&n["targets"], role)
                                .strip_prefix("tmux:")
                                .unwrap_or("mcp")
                        )
                    };
                }
                detail["owner"] = json!(owner(&n));
                detail["events"] = if events {
                    history(&tx, selected, true)?
                } else {
                    json!([])
                };
            }
            rows.push(row);
        }
    }
    Ok(json!({"rows":rows,"detail":detail}))
}
fn header<'a>(req: &'a Request, key: &'static str) -> Option<&'a str> {
    req.headers()
        .iter()
        .find(|h| h.field.equiv(key))
        .map(|h| h.value.as_str())
}
fn send(req: Request, status: u16, body: &str, mime: &str, tag: &str) {
    let mut res = Response::from_string(body).with_status_code(status);
    for (k, v) in [
        ("Content-Type", mime),
        ("Cache-Control", "no-store"),
        ("Referrer-Policy", "no-referrer"),
        ("X-Content-Type-Options", "nosniff"),
        (
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'",
        ),
        ("ETag", tag),
    ] {
        if !v.is_empty() {
            res.add_header(Header::from_bytes(k, v).unwrap());
        }
    }
    let _ = req.respond(res);
}
fn reply(req: Request, status: u16, body: V) {
    send(req, status, &body.to_string(), "application/json", "")
}
fn handle(mut req: Request, host: &str, auth: &str) {
    if header(&req, "Host") != Some(host) {
        return reply(req, 403, V::Null);
    }
    let url = req.url().to_owned();
    let (path, query) = url.split_once('?').unwrap_or((&url, ""));
    if req.method() == &Method::Get {
        let asset = match path {
            "/" => Some((
                include_str!("../web/index.html"),
                "text/html; charset=utf-8",
            )),
            "/app.js" => Some((
                include_str!("../web/app.js"),
                "text/javascript; charset=utf-8",
            )),
            "/style.css" => Some((include_str!("../web/style.css"), "text/css")),
            "/mark.svg" => Some((include_str!("../web/mark.svg"), "image/svg+xml")),
            _ => None,
        };
        if let Some((body, mime)) = asset {
            return send(req, 200, body, mime, "");
        }
    }
    let origin = format!("http://{host}");
    if header(&req, "Authorization") != Some(auth)
        || header(&req, "Origin").is_some_and(|o| o != origin)
    {
        return reply(req, 403, V::Null);
    }
    if req.method() == &Method::Get && path == "/api" {
        let name = query.strip_prefix("name=").unwrap_or("");
        if !name.is_empty() && !valid(name) {
            return reply(req, 400, V::Null);
        }
        let Ok(data) = snapshot(name) else {
            return reply(
                req,
                503,
                json!({"error":"Store unavailable. Retry shortly."}),
            );
        };
        let body = data.to_string();
        let tag = format!("\"{:x}\"", Sha256::digest(body.as_bytes()));
        if header(&req, "If-None-Match") == Some(&tag) {
            return send(req, 304, "", "application/json", &tag);
        }
        return send(req, 200, &body, "application/json", &tag);
    }
    if req.method() == &Method::Get {
        return reply(req, 404, V::Null);
    }
    if req.method() != &Method::Post
        || url != "/control"
        || header(&req, "Origin") != Some(&origin)
        || header(&req, "Content-Type").and_then(|x| x.split(';').next())
            != Some("application/json")
    {
        return reply(req, 403, V::Null);
    }
    if !matches!(req.body_length(), Some(1..=1024)) {
        return reply(req, 400, V::Null);
    }
    let Ok(a) = serde_json::from_reader::<_, V>(req.as_reader().take(1025)) else {
        return reply(req, 400, V::Null);
    };
    if !valid(s(&a, "name"))
        || !matches!(s(&a, "action"), "suspend" | "resume" | "cancel" | "archive")
        || !a["step"].is_u64()
    {
        return reply(req, 400, V::Null);
    }
    match control(&a, true) {
        Ok(_) => {
            if worker::schedule().is_ok() {
                reply(req, 200, json!({"ok":true}))
            } else {
                reply(
                    req,
                    503,
                    json!({"error":"Saved. Restart coordinator with retry."}),
                )
            }
        }
        Err(e) => reply(req, 409, json!({"error":e.to_string()})),
    }
}
pub fn serve(port: u16, open: bool) -> Result<()> {
    let server = Server::http(("127.0.0.1", port))
        .or_else(|e| {
            if e.downcast_ref::<std::io::Error>()
                .is_some_and(|e| e.kind() == std::io::ErrorKind::AddrInUse)
            {
                Server::http(("127.0.0.1", 0))
            } else {
                Err(e)
            }
        })
        .map_err(|e| anyhow::anyhow!("{e}"))?;
    let host = server.server_addr().to_string();
    let token = random(32);
    let url = format!("http://{host}/#{token}");
    println!("AgentNet dashboard · private link · Ctrl-C to stop\n{url}");
    if open {
        let _ = Command::new(if cfg!(target_os = "macos") {
            "open"
        } else {
            "xdg-open"
        })
        .arg(url)
        .spawn();
    }
    for req in server.incoming_requests() {
        handle(req, &host, &format!("Bearer {token}"));
    }
    Ok(())
}
