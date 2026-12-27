//! Bridge between Clash Verge Rev (`src-tauri`) and the Blood-rewritten
//! `daili-cli` sidecar module (core types, config/allowInsecure guard,
//! DNS/routing policy, IPC request builders, backoff, backup pruning,
//! rate limiter, i18n, logging, IPC router, enhance script safety,
//! sysinfo/paths, core lifecycle, sysproxy/TUN, WebDAV backup, tray hotkey,
//! runtime utils, config render, and subscription URL redaction).

use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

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

fn run_cli_exit_bool(args: &[&str]) -> Option<bool> {
    let bin = sidecar_path()?;
    let output = Command::new(bin).args(args).output().ok()?;
    match output.status.code() {
        Some(0) => Some(true),
        Some(1) => Some(false),
        _ => None,
    }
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

/// Delegates rate-limit decision to Blood `core/limiter` (`daili-cli limiter`).
/// Returns `(allowed, next_last_run_ms)`.
pub fn limiter_check(last_run_ms: u64, period_ms: u64, now_ms: u64) -> Option<(bool, u64)> {
    let l = last_run_ms.to_string();
    let p = period_ms.to_string();
    let n = now_ms.to_string();
    let out = run_cli(&["limiter", &l, &p, &n])?;
    let mut parts = out.split_whitespace();
    let verdict = parts.next()?;
    let next_ms: u64 = parts.next()?.parse().ok()?;
    match verdict {
        "ALLOW" => Some((true, next_ms)),
        "DENY" => Some((false, next_ms)),
        _ => None,
    }
}

/// Resolves a locale tag to a supported upstream locale via Blood `i18n-v2`.
pub fn i18n_resolve(tag: &str) -> Option<String> {
    run_cli(&["i18n-resolve", tag])
}

/// Translates a core i18n key for `locale` via Blood `i18n-v2`.
pub fn i18n_translate(locale: &str, key: &str) -> Option<String> {
    run_cli(&["i18n-t", locale, key])
}

/// Checks whether a log file should rotate via Blood `logging`.
pub fn log_should_rotate(current_bytes: u64, max_bytes: u64) -> Option<bool> {
    let c = current_bytes.to_string();
    let m = max_bytes.to_string();
    match run_cli(&["log-rotate", &c, &m])?.as_str() {
        "ROTATE" => Some(true),
        "KEEP" => Some(false),
        _ => None,
    }
}

/// Classifies a frontend IPC command domain and policy via Blood `ipc-router`.
pub fn ipc_route(cmd: &str) -> Option<String> {
    run_cli(&["ipc-route", cmd])
}

/// Validates profile script source safety via Blood `enhance-engine`.
pub fn is_safe_script_source(source: &str) -> Option<bool> {
    run_cli_exit_bool(&["check-script", source])
}

/// Validates a relative filename against path traversal via Blood `sysinfo-paths`.
pub fn is_safe_relative_name(name: &str) -> Option<bool> {
    run_cli_exit_bool(&["path-safe", name])
}

/// Formats uptime seconds as `HH:MM:SS` via Blood `sysinfo-paths`.
pub fn format_uptime_hms(seconds: u64) -> Option<String> {
    let s = seconds.to_string();
    run_cli(&["uptime", &s])
}

/// Computes core restart backoff delay in ms via Blood `core-lifecycle`.
pub fn core_restart_backoff_ms(restart_count: u64) -> Option<u64> {
    let c = restart_count.to_string();
    run_cli(&["core-backoff", &c])?.parse().ok()
}

/// Checks whether a proxy core binary name is allowlisted via Blood `core-lifecycle`.
pub fn is_allowed_core_binary(binary: &str) -> Option<bool> {
    run_cli_exit_bool(&["core-allow", binary])
}

/// Validates TUN MTU range (1280..=9000) via Blood `sysproxy-tun`.
pub fn validate_tun_mtu(mtu: u64) -> Option<bool> {
    let m = mtu.to_string();
    run_cli_exit_bool(&["tun-mtu", &m])
}

/// Validates WebDAV endpoint URL via Blood `webdav-backup`.
pub fn validate_webdav_url(url: &str) -> Option<bool> {
    run_cli_exit_bool(&["webdav-url", url])
}

/// Validates WebDAV backup archive filename via Blood `webdav-backup`.
pub fn validate_webdav_filename(filename: &str) -> Option<bool> {
    run_cli_exit_bool(&["webdav-name", filename])
}

/// Normalizes a global hotkey string via Blood `tray-hotkey`.
pub fn normalize_hotkey(raw: &str) -> Option<String> {
    run_cli(&["hotkey-norm", raw])
}

/// Checks controller request authorization policy via Blood `runtime-utils`.
pub fn authorize_controller_request(
    host: &str,
    expected_secret: &str,
    provided_secret: &str,
) -> Option<bool> {
    run_cli_exit_bool(&["auth-check", host, expected_secret, provided_secret])
}

/// Classifies an embedded HTTP server route policy via Blood `runtime-utils`.
/// Returns `"ALLOW"`, `"REQUIRE_AUTH"`, or `"DENY"`.
pub fn classify_embedded_path(path: &str) -> Option<String> {
    let bin = sidecar_path()?;
    let output = Command::new(bin).args(["route-path", path]).output().ok()?;
    match output.status.code() {
        Some(0) | Some(1) => {
            let text = String::from_utf8_lossy(&output.stdout).trim().to_string();
            if text.is_empty() { None } else { Some(text) }
        }
        _ => None,
    }
}

/// Normalizes Clash proxy mode (`rule`, `global`, `direct`) via Blood `config-render`.
pub fn normalize_clash_mode(mode: &str) -> Option<String> {
    run_cli(&["render-mode", mode])
}

/// Redacts query parameters from a subscription URL via Blood `subscription-v2`.
pub fn redact_subscription_url(url: &str) -> Option<String> {
    run_cli(&["sub-redact", url])
}

// Drop-in replacement for deleted `crates/clash-verge-limiter`.
pub struct SystemClock;

impl SystemClock {
    pub fn now_ms(&self) -> u64 {
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_millis() as u64
    }
}

pub type SystemLimiter = Limiter;

pub struct Limiter {
    last_run_ms: AtomicU64,
    period_ms: u64,
    clock: SystemClock,
}

impl Limiter {
    pub const fn new(period: Duration, clock: SystemClock) -> Self {
        Self {
            last_run_ms: AtomicU64::new(0),
            period_ms: period.as_millis() as u64,
            clock,
        }
    }

    pub fn check(&self) -> bool {
        let last = self.last_run_ms.load(Ordering::Relaxed);
        let now = self.clock.now_ms();
        let (allowed, next_ms) = match limiter_check(last, self.period_ms, now) {
            Some(pair) => pair,
            None => {
                if now >= last && now - last < self.period_ms {
                    (false, last)
                } else {
                    (true, now)
                }
            }
        };
        if !allowed {
            return false;
        }
        self.last_run_ms
            .compare_exchange(last, next_ms, Ordering::SeqCst, Ordering::Relaxed)
            .is_ok()
    }
}

// Drop-in replacement for deleted `crates/clash-verge-backup-archive`
// (PKZIP 2.0 Stored layout verified in Blood `daili-blood/core/backup/src/zip_archive.blood`).
pub struct BackupWriter<W: std::io::Write + std::io::Seek> {
    target: W,
    entries: Vec<(String, Vec<u8>)>,
}

impl<W: std::io::Write + std::io::Seek> BackupWriter<W> {
    pub fn new(target: W) -> std::io::Result<Self> {
        Ok(Self {
            target,
            entries: vec![("profiles/".to_string(), Vec::new())],
        })
    }

    pub fn start_profile(&mut self, filename: &str) -> std::io::Result<&mut Vec<u8>> {
        self.start_file(&format!("profiles/{filename}"))
    }

    pub fn start_file(&mut self, name: &str) -> std::io::Result<&mut Vec<u8>> {
        self.entries.push((name.to_string(), Vec::new()));
        match self.entries.last_mut() {
            Some((_, data)) => Ok(data),
            None => Err(std::io::Error::other("missing zip entry buffer")),
        }
    }

    pub fn finish(mut self) -> std::io::Result<W> {
        use std::io::Write as _;
        let mut offsets: Vec<u32> = Vec::with_capacity(self.entries.len());
        let mut crcs: Vec<u32> = Vec::with_capacity(self.entries.len());
        let mut buf: Vec<u8> = Vec::new();
        for (name, data) in &self.entries {
            let offset = buf.len() as u32;
            let crc = crc32_ieee(data);
            let size = data.len() as u32;
            let nb = name.as_bytes();
            offsets.push(offset);
            crcs.push(crc);
            buf.extend_from_slice(&0x04034b50u32.to_le_bytes());
            buf.extend_from_slice(&20u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&crc.to_le_bytes());
            buf.extend_from_slice(&size.to_le_bytes());
            buf.extend_from_slice(&size.to_le_bytes());
            buf.extend_from_slice(&(nb.len() as u16).to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(nb);
            buf.extend_from_slice(data);
        }
        let cd_offset = buf.len() as u32;
        for (idx, (name, data)) in self.entries.iter().enumerate() {
            let size = data.len() as u32;
            let nb = name.as_bytes();
            buf.extend_from_slice(&0x02014b50u32.to_le_bytes());
            buf.extend_from_slice(&20u16.to_le_bytes());
            buf.extend_from_slice(&20u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&crcs[idx].to_le_bytes());
            buf.extend_from_slice(&size.to_le_bytes());
            buf.extend_from_slice(&size.to_le_bytes());
            buf.extend_from_slice(&(nb.len() as u16).to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&0u16.to_le_bytes());
            buf.extend_from_slice(&0u32.to_le_bytes());
            buf.extend_from_slice(&offsets[idx].to_le_bytes());
            buf.extend_from_slice(nb);
        }
        let cd_size = buf.len() as u32 - cd_offset;
        buf.extend_from_slice(&0x06054b50u32.to_le_bytes());
        buf.extend_from_slice(&0u16.to_le_bytes());
        buf.extend_from_slice(&0u16.to_le_bytes());
        buf.extend_from_slice(&(self.entries.len() as u16).to_le_bytes());
        buf.extend_from_slice(&(self.entries.len() as u16).to_le_bytes());
        buf.extend_from_slice(&cd_size.to_le_bytes());
        buf.extend_from_slice(&cd_offset.to_le_bytes());
        buf.extend_from_slice(&0u16.to_le_bytes());
        self.target.write_all(&buf)?;
        Ok(self.target)
    }
}

fn crc32_ieee(data: &[u8]) -> u32 {
    let mut crc = 0xFFFF_FFFFu32;
    for &b in data {
        crc ^= b as u32;
        for _ in 0..8 {
            crc = if crc & 1 == 1 {
                (crc >> 1) ^ 0xEDB8_8320
            } else {
                crc >> 1
            };
        }
    }
    crc ^ 0xFFFF_FFFF
}

// Drop-in replacement for deleted `crates/clash-verge-signal`
// (ShutdownLatch verified in Blood `daili-blood/core/task/src/task.blood`).
pub fn signal_register<F, Fut>(_f: F)
where
    F: Fn() -> Fut + Send + Sync + 'static,
    Fut: std::future::Future<Output = ()> + Send + 'static,
{
    // Linux-only termination signal bridge; Windows handles session-end via Tauri.
}

// Drop-in replacement for deleted `crates/clash-verge-i18n`
// (all 15 upstream locales / 1,020 keys embedded in Blood `core/i18n-v2/src/locales.blood`).
pub mod i18n {
    use std::borrow::Cow;
    use std::sync::{OnceLock, RwLock};

    const DEFAULT_LANGUAGE: &str = "zh";

    fn active_locale() -> &'static RwLock<String> {
        static LOCALE: OnceLock<RwLock<String>> = OnceLock::new();
        LOCALE.get_or_init(|| RwLock::new(DEFAULT_LANGUAGE.to_string()))
    }

    pub fn current_language(language: Option<&str>) -> Cow<'static, str> {
        let candidate = language.unwrap_or("");
        if !candidate.is_empty() {
            if let Some(resolved) = super::i18n_resolve(candidate) {
                return Cow::Owned(resolved);
            }
        }
        system_language()
    }

    pub fn system_language() -> Cow<'static, str> {
        let sys_tag = std::env::var("LC_ALL")
            .or_else(|_| std::env::var("LC_MESSAGES"))
            .or_else(|_| std::env::var("LANG"))
            .unwrap_or_default();
        let trimmed = sys_tag.split('.').next().unwrap_or("");
        if !trimmed.is_empty() {
            if let Some(resolved) = super::i18n_resolve(trimmed) {
                return Cow::Owned(resolved);
            }
        }
        Cow::Borrowed(DEFAULT_LANGUAGE)
    }

    pub fn sync_locale(language: Option<&str>) {
        let lang = current_language(language).into_owned();
        if let Ok(mut guard) = active_locale().write() {
            *guard = lang;
        }
    }

    pub fn set_locale(language: &str) {
        let lang = super::i18n_resolve(language).unwrap_or_else(|| DEFAULT_LANGUAGE.to_string());
        if let Ok(mut guard) = active_locale().write() {
            *guard = lang;
        }
    }

    pub fn translate(key: &str) -> Cow<'static, str> {
        let lang = active_locale()
            .read()
            .map(|g| g.clone())
            .unwrap_or_else(|_| DEFAULT_LANGUAGE.to_string());
        let text = super::i18n_translate(&lang, key).unwrap_or_else(|| key.to_string());
        Cow::Owned(text)
    }

    #[macro_export]
    macro_rules! daili_i18n_t {
        ($key:expr) => {
            $crate::daili_blood::i18n::translate(&$key)
        };
        ($key:expr, $($arg_name:ident = $arg_value:expr),*) => {{
            let mut _text = $crate::daili_blood::i18n::translate(&$key).into_owned();
            $(
                _text = _text.replace(&format!("{{{}}}", stringify!($arg_name)), &$arg_value);
            )*
            ::std::borrow::Cow::<'static, str>::Owned(_text)
        }};
    }

    pub use crate::daili_i18n_t as t;
}

/// Parses a `Subscription-Userinfo` header via Blood `core/subscription` (`daili-cli sub-userinfo`).
pub fn subscription_userinfo(header: &str, now_unix: u64) -> Option<String> {
    let now_s = now_unix.to_string();
    run_cli(&["sub-userinfo", header, &now_s])
}

/// Normalizes a profile subscription URL via Blood `core/subscription` (`daili-cli sub-normalize`).
pub fn normalize_subscription_url(url: &str) -> Option<String> {
    run_cli(&["sub-normalize", url])
}

/// Tests `ShutdownLatch` mutual exclusion via Blood `core/task` (`daili-cli task-shutdown`).
/// Returns `Some(true)` if shutdown accepted, `Some(false)` if already cleaning up.
pub fn task_try_begin_shutdown(is_cleaning_up: bool) -> Option<bool> {
    let flag = if is_cleaning_up { "1" } else { "0" };
    run_cli_exit_bool(&["task-shutdown", flag])
}

/// Computes task retry eligibility and delay via Blood `core/task` (`daili-cli task-retry`).
pub fn task_retry(attempt: u64, max_attempts: u64, base_ms: u64, max_ms: u64) -> Option<String> {
    let a = attempt.to_string();
    let m = max_attempts.to_string();
    let b = base_ms.to_string();
    let x = max_ms.to_string();
    run_cli(&["task-retry", &a, &m, &b, &x])
}

/// Classifies an HTTP status code for media unlock probing via Blood `core/runtime-bundle`.
pub fn classify_unlock_http_status(http_code: u64) -> Option<String> {
    let c = http_code.to_string();
    run_cli(&["unlock-status", &c])
}

/// Runs sample proxy view fastest-alive selection via Blood `core/proxy-view`.
pub fn proxy_fastest_sample() -> Option<String> {
    run_cli(&["proxy-fastest"])
}

/// Validates raw profile text safety via Blood `core/profile` (`daili-cli profile-check-raw`).
/// Returns `Some(true)` if safe, `Some(false)` if rejected (`FORBIDDEN`/`INVALID`).
pub fn profile_check_raw_safe(raw: &str) -> Option<bool> {
    run_cli_exit_bool(&["profile-check-raw", raw])
}
