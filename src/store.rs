use super::*;
use rusqlite::{OpenFlags, TransactionBehavior, params};
use std::collections::BTreeSet;
use std::ffi::OsStr;
use std::os::unix::{ffi::OsStrExt, fs::MetadataExt};

pub fn home() -> PathBuf {
    env::var_os("AGENTNET_HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            PathBuf::from(env::var_os("HOME").expect("HOME required")).join(".agentnet")
        })
}
pub fn workspace(name: &str) -> Result<PathBuf> {
    ensure!(valid(name), "Invalid network name");
    let p = home().join("networks").join(name);
    ensure!(!p.is_symlink(), "Linked workspace");
    fs::create_dir_all(&p)?;
    Ok(p.canonicalize()?)
}
pub fn valid(name: &str) -> bool {
    (1..=48).contains(&name.len())
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b))
}
pub fn read() -> Result<Connection> {
    Ok(Connection::open_with_flags(
        home().join("networks.db"),
        OpenFlags::SQLITE_OPEN_READ_ONLY,
    )?)
}
pub fn edit<T>(f: impl FnOnce(&Connection) -> Result<T>) -> Result<T> {
    fs::create_dir_all(home())?;
    let mut c = Connection::open(home().join("networks.db"))?;
    c.busy_timeout(Duration::from_secs(10))?;
    c.execute_batch("CREATE TABLE IF NOT EXISTS networks(name TEXT PRIMARY KEY,data TEXT);
 CREATE TABLE IF NOT EXISTS events(t INTEGER,name TEXT,step INTEGER,event TEXT,stage TEXT,state TEXT,assignment TEXT)")?;
    let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    let value = f(&tx)?;
    tx.commit()?;
    Ok(value)
}
pub fn decode(data: String) -> Result<V> {
    let mut n: V = serde_json::from_str(&data)?;
    ensure!(n.is_object() && valid(s(&n, "name")), "Malformed network");
    if n.get("state").is_none() {
        let active = owner(&n).is_some();
        n["state"] = json!(if active {
            "legacy"
        } else if n["stage"] == "done" {
            "completed"
        } else {
            "cancelled"
        });
        n["writer"] = json!(active);
        if active {
            n["mode"] = json!("write");
            n["assignment"] = json!("protected");
        }
        n.as_object_mut().unwrap().remove("handoff");
    }
    if n["state"] == "active"
        && n["lease_until"].as_u64().is_some_and(|t| t < now())
        && n["socket"].is_null()
    {
        n["health"] = json!("needs attention");
    }
    Ok(n)
}
pub fn load(c: &Connection, name: &str) -> Result<V> {
    decode(
        c.query_row("SELECT data FROM networks WHERE name=?", [name], |r| {
            r.get(0)
        })
        .context("Unknown network")?,
    )
}
pub fn save(c: &Connection, n: &V, event: &str) -> Result<()> {
    c.execute(
        "INSERT OR REPLACE INTO networks VALUES (?,?)",
        params![s(n, "name"), n.to_string()],
    )?;
    if !event.is_empty() {
        c.execute(
            "INSERT INTO events VALUES(?,?,?,?,?,?,?)",
            params![
                now(),
                s(n, "name"),
                n["step"].as_i64(),
                event,
                s(n, "stage"),
                s(n, "state"),
                s(n, "assignment")
            ],
        )?;
    }
    Ok(())
}
pub fn history(c: &Connection, name: &str, short: bool) -> Result<V> {
    let order = if short { "DESC LIMIT 200" } else { "ASC" };
    let mut q=c.prepare(&format!("SELECT json_object('time',t,'step',step,'event',event,'stage',stage,'state',state,'assignment',assignment) FROM events WHERE name=? ORDER BY rowid {order}"))?;
    let mut rows = vec![];
    for item in q.query_map([name], |r| r.get::<_, String>(0))? {
        rows.push(serde_json::from_str::<V>(&item?)?);
    }
    Ok(V::Array(rows))
}
fn git(folder: &str, args: &[&str]) -> Result<Vec<u8>> {
    let out = Command::new("git")
        .args(["-C", folder])
        .args(args)
        .output()?;
    ensure!(out.status.success(), "Check Git worktree and paths");
    Ok(out.stdout)
}
pub fn root(folder: &str) -> Result<String> {
    ensure!(
        Path::new(folder).is_absolute(),
        "Supply an absolute Git root"
    );
    let p = fs::canonicalize(folder)?;
    let top = git(folder, &["rev-parse", "--show-toplevel"])?;
    ensure!(
        fs::canonicalize(OsStr::from_bytes(top.strip_suffix(b"\n").unwrap_or(&top)))? == p,
        "Use the Git root"
    );
    Ok(p.to_str().context("Invalid folder")?.into())
}
fn hash(path: &Path) -> Result<[u8; 32]> {
    let mut h = Sha256::new();
    std::io::copy(&mut File::open(path)?, &mut h)?;
    Ok(h.finalize().into())
}
pub fn plan(n: &V, path: &str) -> Result<String> {
    let abs = Path::new(path).is_absolute();
    let base = if abs {
        workspace(s(n, "name"))?
    } else {
        PathBuf::from(s(n, "folder"))
    };
    let raw = base.join(path);
    let p = raw.canonicalize()?;
    ensure!(
        !raw.is_symlink() && p.starts_with(&base) && p.is_file(),
        "Invalid plan path"
    );
    if abs {
        return Ok(p.to_str().context("Invalid path")?.into());
    }
    let rel = p.strip_prefix(base)?.to_str().context("Invalid path")?;
    git(
        s(n, "folder"),
        &[
            "ls-files",
            "--error-unmatch",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            &format!(":(literal){rel}"),
        ],
    )?;
    Ok(rel.into())
}
pub fn snapshot(n: &V) -> Result<String> {
    let folder = s(n, "folder");
    ensure!(root(folder)? == folder, "Worktree moved");
    let paths = git(
        folder,
        &[
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
    )?;
    let mut h = Sha256::new();
    for name in paths
        .split(|b| *b == 0)
        .filter(|x| !x.is_empty())
        .collect::<BTreeSet<_>>()
    {
        let p = Path::new(folder).join(OsStr::from_bytes(name));
        h.update(name);
        h.update([0]);
        let mut parent = p.parent().context("Missing parent")?;
        while !parent.try_exists()? {
            parent = parent.parent().context("Missing root")?;
        }
        ensure!(
            parent.canonicalize()?.starts_with(folder),
            "Path escapes worktree"
        );
        match p.symlink_metadata() {
            Ok(m) if m.is_symlink() => {
                h.update(b"link");
                h.update(Sha256::digest(p.read_link()?.as_os_str().as_bytes()));
            }
            Ok(m) if m.is_file() => {
                h.update(m.mode().to_string());
                h.update(hash(&p)?);
            }
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => h.update(b"deleted"),
            _ => bail!("Cannot review special path {}", p.display()),
        }
    }
    let mut result = format!("{:x}", h.finalize());
    let path = s(n, "plan_path");
    if Path::new(path).is_absolute() {
        result += &hex(&hash(Path::new(&plan(n, path)?))?);
    }
    Ok(result)
}
