#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

//! Tauri shell. The UI is a single local WebView (never a browser tab), and
//! the Python kernel is spawned as a sidecar-like child process.
//!
//! IPC contract: `kernel(args, stdin?) -> JSON string` from `core.cli`.
//! No HTTP server, no Node backend, no extra runtime services.

use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

fn has_kernel(p: &PathBuf) -> bool {
    p.join("core").join("cli.py").is_file()
}

/// Locate the workbench root at runtime (works in dev and in an installed app).
/// Override with AIDOGUI_WORKBENCH_ROOT when the kernel lives elsewhere.
fn workspace_root() -> Result<PathBuf, String> {
    if let Ok(v) = std::env::var("AIDOGUI_WORKBENCH_ROOT") {
        let p = PathBuf::from(v);
        if has_kernel(&p) {
            return Ok(p);
        }
        return Err(format!("AIDOGUI_WORKBENCH_ROOT has no core/cli.py: {}", p.display()));
    }

    let mut candidates: Vec<PathBuf> = Vec::new();
    // Dev: compiled manifest dir is <root>/app/src-tauri
    candidates.push(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../.."));
    if let Ok(exe) = std::env::current_exe() {
        let mut cur = exe.parent().map(|p| p.to_path_buf());
        for _ in 0..8 {
            match cur {
                Some(ref p) => {
                    candidates.push(p.clone());
                    cur = p.parent().map(|q| q.to_path_buf());
                }
                None => break,
            }
        }
    }
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd);
    }
    for c in &candidates {
        if has_kernel(c) {
            return Ok(c.clone());
        }
    }
    Err("workbench root not found: set AIDOGUI_WORKBENCH_ROOT to the folder containing core/cli.py".into())
}

fn python_exe(root: &PathBuf) -> String {
    let embedded = [
        "toolchain/python/python.exe",
        "toolchain/python/bin/python3",
        ".venv/Scripts/python.exe",
        ".venv/bin/python3",
    ];
    for rel in embedded {
        let p = root.join(rel);
        if p.is_file() {
            return p.to_string_lossy().to_string();
        }
    }
    if cfg!(windows) { "python".into() } else { "python3".into() }
}

#[tauri::command]
fn workspace_info() -> Result<serde_json::Value, String> {
    let root = workspace_root()?;
    Ok(serde_json::json!({
        "root": root.to_string_lossy(),
        "python": python_exe(&root),
    }))
}

/// Run one `core.cli` command and return its JSON envelope verbatim.
#[tauri::command]
fn kernel(args: Vec<String>, stdin: Option<String>) -> Result<String, String> {
    let root = workspace_root()?;
    let mut cmd = Command::new(python_exe(&root));
    cmd.arg("-X")
        .arg("utf8")
        .arg("-m")
        .arg("core.cli");
    for a in &args {
        cmd.arg(a);
    }
    cmd.current_dir(&root)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .env("PYTHONIOENCODING", "utf-8")
        .env("PYTHONUTF8", "1");
    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);

    let mut child = cmd.spawn().map_err(|e| format!("cannot start python kernel: {e}"))?;
    if let Some(payload) = stdin {
        if let Some(mut pipe) = child.stdin.take() {
            pipe.write_all(payload.as_bytes())
                .map_err(|e| format!("cannot write kernel stdin: {e}"))?;
        } // dropped here: closes stdin so the child can finish
    }

    let out = child
        .wait_with_output()
        .map_err(|e| format!("kernel failed: {e}"))?;
    let stdout = String::from_utf8_lossy(&out.stdout).to_string();
    if stdout.trim().is_empty() {
        let stderr = String::from_utf8_lossy(&out.stderr);
        return Err(format!("kernel produced no output (exit {:?}): {}", out.status.code(), stderr));
    }
    Ok(stdout)
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![kernel, workspace_info])
        .run(tauri::generate_context!())
        .expect("error while running the workbench");
}
