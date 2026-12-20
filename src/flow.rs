use super::*;
use rusqlite::OptionalExtension;
use std::sync::OnceLock;

pub fn owner(n: &V) -> Option<&'static str> {
    match s(n, "stage") {
        "plan" | "build" => Some("builder"),
        "review_plan" | "review" => Some("reviewer"),
        _ => None,
    }
}
fn id(n: &V, role: &str) -> String {
    static SESSION: OnceLock<String> = OnceLock::new();
    let session = SESSION.get_or_init(|| {
        [
            "AGENTNET_SESSION_ID",
            "CLAUDE_CODE_SESSION_ID",
            "CODEX_THREAD_ID",
        ]
        .iter()
        .find_map(|k| {
            env::var(k)
                .ok()
                .filter(|v| !v.is_empty())
                .map(|v| format!("{k}={v}"))
        })
        .unwrap_or_else(|| random(32))
    });
    format!(
        "{:x}",
        Sha256::digest(format!("{session}:{}:{role}", s(n, "id")))
    )
}
fn owns(n: &V, role: &str) -> bool {
    n["targets"][role].is_null() && n["members"][role] == id(n, role)
}
pub fn view(n: &V) -> V {
    let instruction = match (s(n, "state"), s(n, "stage")) {
        _ if n["assignment"] == "stalled" => "Stop and inspect reason before releasing the writer.",
        ("waiting", _) => "Waiting for a second agent to join as reviewer.",
        ("completed", _) => "Approved. No further work.",
        ("active", "plan" | "build") if n["mode"] == "review" => {
            "Inspect existing work and submit. No edits."
        }
        ("active", "plan") => {
            "Submit a repository-relative plan path or an absolute path in workspace."
        }
        ("active", "build") => "Implement the goal and verify changes.",
        ("active", "review_plan" | "review") => {
            "Review in place without editing. Approve or request changes."
        }
        _ => "Do not work. Check network state.",
    };
    let mut v = pick(
        n,
        "name folder goal stage step plan_path revisions note mode state assignment health lease_until last_active writer waiting_for reason handoff",
    );
    let keys = |key: &str| n[key].as_object().map(|m| m.keys().collect::<Vec<_>>());
    v["joined"] = json!(keys("members"));
    v["wake_enabled"] = json!(
        keys("targets")
            .unwrap_or_default()
            .into_iter()
            .filter(|k| s(&n["targets"], k).starts_with("tmux:"))
            .collect::<Vec<_>>()
    );
    v["workspace"] = json!(home().join("networks").join(s(n, "name")));
    v["tmux_socket"] = n["socket"].clone();
    v["instruction"] = json!(instruction);
    if matches!(s(n, "state"), "active" | "waiting") {
        v["next"] = json!(owner(n));
    }
    v
}
pub fn record(n: &mut V, state: &str) {
    n["handoff"] = json!({"state":state,"to":owner(n),"step":n["step"],"attempts":n["handoff"]["attempts"].as_u64().unwrap_or(0),"time":now()});
}
pub fn renew(n: &mut V) {
    n["last_active"] = json!(now());
    n["lease_until"] = json!(now() + 300);
    n["health"] = json!("working");
    n["assignment"] = json!("working");
}
fn writer(c: &Connection, n: &V) -> Result<Option<String>> {
    Ok(c.query_row("SELECT name FROM networks WHERE name!=? AND json_extract(data,'$.folder')=? AND
 (json_extract(data,'$.writer') OR (json_extract(data,'$.state') IS NULL AND json_extract(data,'$.stage') IN ('plan','review_plan','build','review'))) LIMIT 1",[s(n,"name"),s(n,"folder")],|r|r.get(0)).optional()?)
}
fn clear(n: &mut V) {
    for k in ["socket", "handoff", "reason", "idle_since"] {
        n.as_object_mut().unwrap().remove(k);
    }
    for k in ["waiting_for", "queued_at", "lease_until"] {
        n[k] = V::Null;
    }
    n["writer"] = json!(false);
}
fn assign(c: &Connection, n: &mut V, event: &str) -> Result<()> {
    clear(n);
    n["last_active"] = json!(now());
    n["health"] = json!("unverified");
    if let Some(role) = owner(n) {
        // Reserve the submitted snapshot until review ends. Only builders may edit.
        if n["mode"] == "write" && matches!(s(n, "stage"), "build" | "review") {
            if let Some(other) = writer(c, n)? {
                n["state"] = json!("queued");
                n["assignment"] = json!("pending");
                n["waiting_for"] = json!(other);
                n["queued_at"] = json!(SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs_f64());
                return save(c, n, event);
            }
            n["writer"] = json!(true);
        }
        n["lease_until"] = json!(now() + 300);
        n["assignment"] = json!("assigned");
        if n["members"].get(role).is_none() {
            n["state"] = json!("waiting");
            n["waiting_for"] = json!(role);
        } else {
            n["state"] = json!("active");
        }
        if n["targets"][role].is_null() {
            if event == "created" {
                renew(n)
            } else {
                record(n, "available via MCP")
            }
        } else if s(&n["targets"], role).starts_with("tmux:") {
            record(n, "pending");
        } else {
            n["assignment"] = json!("stalled");
            n["health"] = json!("needs attention");
            n["reason"] = json!("Retired client target. Cancel and start a new network.");
            record(n, "stalled");
        }
    } else if n["stage"] == "done" {
        n["state"] = json!("completed");
        n["assignment"] = json!("finished");
    } else {
        n["state"] = json!("blocked");
        n["assignment"] = json!("blocked");
    }
    save(c, n, event)
}
fn advance(n: &mut V) {
    n["step"] = json!(n["step"].as_i64().unwrap_or_default() + 1);
}
fn promote(c: &Connection, n: &V) -> Result<()> {
    if n["writer"] == true || writer(c, n)?.is_some() {
        return Ok(());
    }
    let folder = s(n, "folder");
    let name:Option<String>=c.query_row("SELECT name FROM networks WHERE json_extract(data,'$.folder')=? AND json_extract(data,'$.state')='queued' ORDER BY json_extract(data,'$.queued_at'),rowid LIMIT 1",[folder],|r|r.get(0)).optional()?;
    if let Some(name) = name {
        let mut next = load(c, &name)?;
        advance(&mut next);
        assign(c, &mut next, "writer granted")?;
        c.execute("UPDATE networks SET data=json_set(data,'$.waiting_for',?) WHERE json_extract(data,'$.folder')=? AND json_extract(data,'$.state')='queued'",[&name,folder])?;
    }
    Ok(())
}
pub fn create(a: &V, targets: V) -> Result<V> {
    let name = s(a, "name");
    let goal = s(a, "goal");
    ensure!(
        valid(name) && (1..=1000).contains(&goal.trim().chars().count()),
        "Use a short slug and a goal of 1–1000 characters"
    );
    let folder = root(s(a, "folder"))?;
    let mode = a.get("mode").cloned().unwrap_or(json!("write"));
    ensure!(mode == "write" || mode == "review", "Invalid mode");
    let mut n = json!({"name":name,"goal":goal,"folder":folder,"id":random(8),"step":1,"stage":if a["plan_first"]==true{"plan"}else{"build"},"note":"","plan_path":null,"revisions":0,"members":{},"notify":false,"targets":targets,"mode":mode});
    for role in ["builder", "reviewer"] {
        if !n["targets"][role].is_null() {
            n["members"][role] = V::Null;
        } else if role == "builder" {
            n["members"][role] = json!(id(&n, role));
        }
    }
    edit(|c| {
        ensure!(
            !c.prepare("SELECT 1 FROM networks WHERE name=?")?
                .exists([name])?,
            "Network name taken"
        );
        workspace(name)?;
        assign(c, &mut n, "created")?;
        Ok(view(&n))
    })
}
pub fn status(a: &V, join: bool) -> Result<V> {
    let name = s(a, "name");
    if !join && a["after_step"].is_number() {
        wait(
            name,
            &a["after_step"],
            a["wait_seconds"].as_u64().unwrap_or(0).min(25),
        )?;
    }
    edit(|c| {
        let mut n = load(c, name)?;
        let mut event = "";
        if join {
            ensure!(
                root(s(a, "folder"))? == n["folder"]
                    && matches!(s(&n, "state"), "active" | "waiting" | "queued"),
                "Wrong folder or inactive network"
            );
            ensure!(!owns(&n, "builder"), "Use a different agent for review");
            if n["members"].get("reviewer").is_some() {
                ensure!(owns(&n, "reviewer"), "Reviewer seat occupied");
            } else {
                n["members"]["reviewer"] = json!(id(&n, "reviewer"));
                event = "joined";
            }
            if n["state"] == "waiting" {
                n["state"] = json!("active");
                n["waiting_for"] = V::Null;
            }
        }
        if n["state"] == "active" && owner(&n).is_some_and(|r| owns(&n, r)) {
            renew(&mut n);
            if !n["handoff"].is_null() && n["handoff"]["state"] != "received" {
                record(&mut n, "received");
                event = "delivery received";
            }
            save(c, &n, event)?;
        } else if !event.is_empty() {
            save(c, &n, event)?;
        }
        Ok(view(&n))
    })
}
pub fn finish(a: &V, socket: Option<&str>) -> Result<V> {
    let role = s(a, "role");
    let mut action = s(a, "action");
    let mut note = s(a, "note").trim();
    ensure!(
        (1..=700).contains(&note.chars().count()),
        "Provide 1–700 characters"
    );
    edit(|c| {
        let mut n = load(c, s(a, "name"))?;
        ensure!(
            n["state"] == "active"
                && a["step"] == n["step"]
                && owner(&n) == Some(role)
                && match socket {
                    Some(k) => n["socket"] == k && n["handoff"]["state"] == "received",
                    None => owns(&n, role),
                },
            "Stale step or incorrect member"
        );
        let stage = n["stage"].clone();
        let next = match (role, action) {
            (_, "block") => "blocked",
            ("builder", "submit") => {
                if stage == "plan" {
                    n["plan_path"] = json!(plan(&n, s(a, "plan_path"))?);
                }
                n["digest"] = json!(snapshot(&n)?);
                if stage == "plan" {
                    "review_plan"
                } else {
                    "review"
                }
            }
            ("reviewer", "approve" | "changes") => {
                let stale = snapshot(&n)? != n["digest"];
                if stale {
                    action = "changes";
                    note = "Files changed during review. Recheck and resubmit.";
                }
                if action == "changes" {
                    let rev = n["revisions"].as_i64().unwrap_or(0) + 1;
                    n["revisions"] = json!(rev);
                    if rev > 3 || (n["mode"] == "review" && !stale) {
                        "blocked"
                    } else if stage == "review_plan" {
                        "plan"
                    } else {
                        "build"
                    }
                } else if stage == "review_plan" {
                    "build"
                } else {
                    "done"
                }
            }
            _ => bail!("Invalid action for this role"),
        };
        if next == "blocked" {
            n["blocked_stage"] = stage;
        }
        n["note"] = json!(note);
        n["stage"] = json!(next);
        advance(&mut n);
        assign(c, &mut n, action)?;
        promote(c, &n)?;
        let mut v = view(&n);
        if n["state"] == "active" && socket.is_none() {
            v["wait"] = json!(
                "Stay active. Run wait_command in the foreground then call status, or repeat status with after_step and wait_seconds 25."
            );
            v["wait_command"] = json!([
                env::current_exe()?,
                "wait",
                n["name"],
                n["step"].to_string()
            ]);
        }
        Ok(v)
    })
}
pub fn control(a: &V, admin: bool) -> Result<V> {
    let action = s(a, "action");
    let name = s(a, "name");
    if action == "history" {
        return Ok(json!({"events":history(&read()?,name,false)?}));
    }
    edit(|c| {
        let mut n = load(c, name)?;
        ensure!(
            a["step"] == n["step"] && (admin || owns(&n, "builder")),
            "This step is no longer available. Check the current assignment and builder."
        );
        let state = s(&n, "state").to_owned();
        advance(&mut n);
        match (action, state.as_str()) {
            ("resume", "suspended" | "blocked") => {
                if state == "blocked" {
                    n["stage"] = n["blocked_stage"].clone();
                    n["revisions"] = json!(0);
                }
                assign(c, &mut n, "resumed")?;
            }
            ("archive", "cancelled" | "completed")
            | (
                "suspend" | "cancel",
                "active" | "waiting" | "queued" | "suspended" | "blocked" | "legacy",
            ) => {
                ensure!(
                    state != "legacy" || admin && a["released"] == true,
                    "Stop legacy clients and release explicitly"
                );
                if n["writer"] == true {
                    ensure!(
                        a["released"] == true && !worker::live(&n)?,
                        "Confirm worker stopped before release"
                    );
                }
                clear(&mut n);
                n["state"] = json!(match action {
                    "archive" => "archived",
                    "suspend" => "suspended",
                    _ => "cancelled",
                });
                n["assignment"] = json!("released");
                n["reason"] = json!(action);
                save(
                    c,
                    &n,
                    if action == "archive" {
                        "archived"
                    } else {
                        action
                    },
                )?;
                promote(c, &n)?;
            }
            _ => bail!("Invalid lifecycle transition"),
        }
        Ok(view(&n))
    })
}
