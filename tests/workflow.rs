use serde_json::{Value, json};
use std::path::Path;
use std::process::Command;
fn run(dir: &Path, id: &str, args: &[&str], success: bool) -> Value {
    let r = Command::new(env!("CARGO_BIN_EXE_agentnet"))
        .args(args)
        .current_dir(dir.join("repo"))
        .env("AGENTNET_HOME", dir.join("state"))
        .env("AGENTNET_SESSION_ID", id)
        .output()
        .unwrap();
    assert_eq!(
        r.status.success(),
        success,
        "{args:?} {}",
        String::from_utf8_lossy(&r.stderr)
    );
    if success {
        serde_json::from_slice(&r.stdout).unwrap()
    } else {
        Value::Null
    }
}
fn fixture() -> tempfile::TempDir {
    let d = tempfile::tempdir().unwrap();
    assert!(
        Command::new("git")
            .args(["init", "-q", "repo"])
            .current_dir(d.path())
            .status()
            .unwrap()
            .success()
    );
    d
}
#[test]
fn waiting_and_release() {
    let d = fixture();
    let call = |id, args: &[&str], ok| run(d.path(), id, args, ok);
    let n = call("a", &["start", "one", "first"], true);
    assert_eq!(n["writer"], true);
    call("a", &["join", "one"], false);
    for name in ["two", "three"] {
        assert_eq!(
            call("b", &["start", name, "next"], true)["waiting_for"],
            "one"
        );
    }
    call("a", &["suspend", "one", "--step", "1"], false);
    assert_eq!(
        call(
            "a",
            &["finish", "one", "builder", "1", "submit", "ready"],
            true
        )["state"],
        "waiting"
    );
    assert_eq!(call("a", &["status", "two"], true)["state"], "queued");
    assert_eq!(call("b", &["join", "one"], true)["state"], "active");
    assert_eq!(call("a", &["status", "one"], true)["writer"], true);
    assert_eq!(call("a", &["status", "two"], true)["waiting_for"], "one");
    call(
        "c",
        &["finish", "one", "reviewer", "2", "approve", "verified"],
        false,
    );
    assert_eq!(
        call(
            "b",
            &["finish", "one", "reviewer", "2", "approve", "verified"],
            true
        )["state"],
        "completed"
    );
    assert_eq!(call("a", &["status", "two"], true)["writer"], true);
    assert_eq!(call("a", &["status", "three"], true)["waiting_for"], "two");
}
#[test]
fn revision_cap() {
    let d = fixture();
    let call = |id, args: &[&str]| run(d.path(), id, args, true);
    call("a", &["start", "one", "first"]);
    call("b", &["join", "one"]);
    for i in 1..=4 {
        call(
            "a",
            &[
                "finish",
                "one",
                "builder",
                &(2 * i - 1).to_string(),
                "submit",
                "ready",
            ],
        );
        let n = call(
            "b",
            &[
                "finish",
                "one",
                "reviewer",
                &(2 * i).to_string(),
                "changes",
                "fix",
            ],
        );
        assert_eq!(n["revisions"], json!(i));
        assert_eq!(n["state"], if i == 4 { "blocked" } else { "active" });
    }
}
