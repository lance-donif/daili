//! Bridge between Clash Verge Rev (`src-tauri`) and the Blood-rewritten
//! `daili-cli` sidecar module (core types, config/allowInsecure guard,
//! DNS/routing policy, IPC request builders, backoff, and backup pruning).

use std::path::PathBuf;
use std::process::Command;

fn sidecar_path() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    let dir = exe.parent()?;
    let candidates = [
        dir.join("daili-cli.exe"),
        dir.join("resources").join("daili-cli.exe"),
        dir.join("sidecar").join("daili-cli-x86_64-pc-windows-msvc.exe"),
        dir.join("daili-cli"),
    ];
    candidates.into_iter().find(|p| p.is_file())
}

fn run_cli(args: &[&str]) -> Option<String> {
    let bin = sidecar_path()?;
    let output = Command::new(bin).args(args).output().ok()?;
    if !output.status.success() {
        return None;
    }
    Some(String::from_utf8_lossy(&output.stdout).trim().to_string())
}

pub fn self_check() -> Option<String> {
    run_cli(&["self-check"])
}

pub fn route_decision(mode: &str, host: &str, port: u16) -> Option<String> {
    let port_s = port.to_string();
    run_cli(&["route", mode, host, &port_s])
}

pub fn allocate_fake_ip(slot: u64) -> Option<String> {
    let slot_s = slot.to_string();
    run_cli(&["fake-ip", &slot_s])
}

/// Returns `true` if `raw` contains the removed legacy `allowInsecure: true` setting.
pub fn has_forbidden_allow_insecure(raw: &str) -> Option<bool> {
    let bin = sidecar_path()?;
    let output = Command::new(bin).args(["check-legacy", raw]).output().ok()?;
    match output.status.code() {
        Some(0) => Some(false),
        Some(1) => Some(true),
        _ => None,
    }
}

pub fn backoff_delay_ms(attempt: u64, base_ms: u64, max_ms: u64) -> Option<u64> {
    let a = attempt.to_string();
    let b = base_ms.to_string();
    let m = max_ms.to_string();
    run_cli(&["backoff", &a, &b, &m])?.parse().ok()
}

pub fn backup_prune_count(total: u64, max_keep: u64) -> Option<u64> {
    let t = total.to_string();
    let k = max_keep.to_string();
    run_cli(&["prune", &t, &k])?.parse().ok()
}
