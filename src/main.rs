use anyhow::{Context, Result, bail, ensure};
use clap::{Parser, Subcommand};
use rusqlite::Connection;
use serde_json::{Value as V, json};
use sha2::{Digest, Sha256};
use std::{
    env,
    fs::{self, File},
    io::{Read, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
mod dashboard;
mod flow;
mod mcp;
mod store;
mod worker;
use flow::*;
use store::*;
fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_secs()
}
fn s<'a>(v: &'a V, key: &str) -> &'a str {
    v[key].as_str().unwrap_or("")
}
fn pick(v: &V, keys: &str) -> V {
    V::Object(
        keys.split_whitespace()
            .map(|k| (k.to_owned(), v[k].clone()))
            .collect(),
    )
}
fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}
fn random(size: usize) -> String {
    let mut bytes = vec![0; size];
    File::open("/dev/urandom")
        .unwrap()
        .read_exact(&mut bytes)
        .unwrap();
    hex(&bytes)
}
fn wait(name: &str, step: &V, seconds: u64) -> Result<V> {
    let start = Instant::now();
    let c = read()?;
    loop {
        let n = load(&c, name)?;
        if n["step"] != *step
            || n["assignment"] == "stalled"
            || owner(&n).is_none()
            || start.elapsed().as_secs() >= seconds
        {
            return Ok(n);
        }
        thread::sleep(Duration::from_millis(400));
    }
}
#[derive(Parser)]
#[command(
    version,
    about = "Local AgentNet coordinator. With no command, serve MCP over stdio."
)]
struct Cli {
    #[command(subcommand)]
    command: Option<Cmd>,
}
#[derive(Subcommand)]
enum Cmd {
    /// Register installed clients
    Setup,
    /// Open the private local dashboard
    Dashboard {
        #[arg(long)]
        no_open: bool,
        #[arg(long, default_value_t = 0)]
        port: u16,
    },
    /// Run an autonomous pair in private tmux sessions
    Run {
        name: String,
        goal: String,
        #[arg(long, default_value = "codex")]
        builder: String,
        #[arg(long, default_value = "fable")]
        reviewer: String,
    },
    /// Start in the current Git root using a stable session identity
    Start {
        name: String,
        goal: String,
        #[arg(long)]
        plan_first: bool,
        #[arg(long)]
        review_only: bool,
    },
    /// Join as reviewer from another session
    Join {
        name: String,
    },
    Finish {
        name: String,
        role: String,
        step: u64,
        action: String,
        note: String,
        #[arg(long, default_value = "")]
        plan_path: String,
    },
    Status {
        name: String,
    },
    History {
        name: String,
    },
    Retry {
        name: String,
    },
    Watch {
        name: String,
    },
    Wait {
        name: String,
        step: u64,
    },
    #[command(alias = "stop")]
    Cancel(Control),
    Suspend(Control),
    Resume(Control),
    Archive(Control),
    #[command(name = "_turn", hide = true)]
    Turn {
        name: String,
        step: u64,
        socket: String,
    },
    #[command(name = "_service", hide = true)]
    Service,
}
#[derive(clap::Args)]
struct Control {
    name: String,
    #[arg(long)]
    step: u64,
    #[arg(long)]
    released: bool,
}
fn main() -> Result<()> {
    unsafe {
        libc::umask(0o077);
    }
    let Some(cmd) = Cli::parse().command else {
        worker::schedule()?;
        return mcp::serve();
    };
    use Cmd::*;
    if matches!(cmd, Start { .. } | Join { .. } | Finish { .. }) {
        ensure!(
            [
                "AGENTNET_SESSION_ID",
                "CLAUDE_CODE_SESSION_ID",
                "CODEX_THREAD_ID"
            ]
            .iter()
            .any(|k| env::var(k).is_ok_and(|s| !s.is_empty())),
            "Set a distinct stable AGENTNET_SESSION_ID per agent"
        );
    }
    let folder = env::current_dir()?;
    let v = match &cmd {
        Setup => return setup(),
        Dashboard { port, no_open } => return dashboard::serve(*port, !no_open),
        Service => return worker::service(),
        Turn { name, step, socket } => return worker::turn(name, *step, socket),
        Run {
            name,
            goal,
            builder,
            reviewer,
        } => create(
            &json!({"name":name,"folder":folder,"goal":goal}),
            json!({"builder":worker::target(builder)?,"reviewer":worker::target(reviewer)?}),
        )?,
        Start {
            name,
            goal,
            plan_first,
            review_only,
        } => create(
            &json!({"name":name,"goal":goal,"folder":folder,"plan_first":plan_first,"mode":if *review_only{"review"}else{"write"}}),
            json!({}),
        )?,
        Join { name } => status(&json!({"name":name,"folder":folder}), true)?,
        Finish {
            name,
            role,
            step,
            action,
            note,
            plan_path,
        } => finish(
            &json!({"name":name,"role":role,"step":step,"action":action,"note":note,"plan_path":plan_path}),
            None,
        )?,
        Status { name } => view(&load(&read()?, name)?),
        History { name } => json!({"events":history(&read()?,name,false)?}),
        Retry { name } => {
            worker::sweep()?;
            view(&load(&read()?, name)?)
        }
        Wait { name, step } => {
            let n = wait(name, &json!(step), 600)?;
            println!(
                "{name} step {} ({}). Call AgentNet status.",
                n["step"],
                s(&n, "stage")
            );
            return Ok(());
        }
        Watch { name } => {
            let mut prev = String::new();
            let c = read()?;
            loop {
                let n = load(&c, name)?;
                let line = format!(
                    "{} {} {} {} {}",
                    n["step"],
                    s(&n, "state"),
                    s(&n, "stage"),
                    s(&n, "assignment"),
                    n.get("reason").unwrap_or(&n["note"])
                );
                if line != prev {
                    println!("{line}");
                    prev = line;
                }
                if !matches!(s(&n, "state"), "active" | "queued") || n["assignment"] == "stalled" {
                    return Ok(());
                }
                thread::sleep(Duration::from_secs(1));
            }
        }
        Suspend(a) | Resume(a) | Cancel(a) | Archive(a) => control(
            &json!({"name":a.name,"step":a.step,"released":a.released,"action":match cmd{Suspend(_)=>"suspend",Resume(_)=>"resume",Cancel(_)=>"cancel",_=>"archive"}}),
            true,
        )?,
    };
    if !matches!(cmd, Status { .. } | History { .. }) {
        worker::schedule()?;
    }
    println!("{}", serde_json::to_string_pretty(&v)?);
    Ok(())
}
fn setup() -> Result<()> {
    let bin = env::current_exe()?;
    let base = PathBuf::from(env::var_os("HOME").context("Missing HOME")?);
    println!("MCP stdio command: {}", bin.display());
    for host in ["claude", "codex"] {
        let Ok(info) = Command::new(host).args(["mcp", "get", "agentnet"]).output() else {
            continue;
        };
        if info.status.success() {
            println!("{host} already configured. Verify its command points to this binary.");
        } else {
            let mut cmd = Command::new(host);
            cmd.args(["mcp", "add"]);
            if host == "claude" {
                cmd.args(["--scope", "user"]);
            }
            ensure!(
                cmd.args(["agentnet", "--"]).arg(&bin).status()?.success(),
                "Registration failed for {host}"
            );
        }
        let dir = base.join(format!(".{host}/skills/agentnet"));
        if dir.try_exists()? || dir.is_symlink() {
            println!("Preserved {}", dir.display());
            continue;
        }
        fs::create_dir_all(&dir)?;
        File::create_new(dir.join("SKILL.md"))?
            .write_all(include_bytes!("../agentnet/SKILL.md"))?;
    }
    Ok(())
}
