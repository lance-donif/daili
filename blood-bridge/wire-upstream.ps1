param(
    [Parameter(Mandatory = $true)][string]$UpstreamDir,
    [Parameter(Mandatory = $true)][string]$BloodCliExe,
    [Parameter(Mandatory = $true)][string]$BridgeRs
)

$ErrorActionPreference = "Stop"

# 1. Copy compiled Blood CLI sidecar into Tauri resources/
$resDir = Join-Path $UpstreamDir "src-tauri\resources"
New-Item -ItemType Directory -Force -Path $resDir | Out-Null
Copy-Item $BloodCliExe (Join-Path $resDir "daili-cli.exe") -Force

# 2. Copy Rust bridge module into src-tauri/src/
$srcDir = Join-Path $UpstreamDir "src-tauri\src"
Copy-Item $BridgeRs (Join-Path $srcDir "daili_blood.rs") -Force

# 3. Disable updater artifact signing when TAURI_SIGNING_PRIVATE_KEY is not set
$tauriConfPath = Join-Path $UpstreamDir "src-tauri\tauri.conf.json"
if (-not $env:TAURI_SIGNING_PRIVATE_KEY) {
    $tauriConf = Get-Content -Path $tauriConfPath -Raw -Encoding utf8 | ConvertFrom-Json
    if ($tauriConf.bundle -and ($tauriConf.bundle.PSObject.Properties.Name -contains "createUpdaterArtifacts")) {
        $tauriConf.bundle.createUpdaterArtifacts = $false
        $tauriConf | ConvertTo-Json -Depth 32 | Set-Content -Path $tauriConfPath -Encoding utf8
        Write-Host "Disabled createUpdaterArtifacts (no TAURI_SIGNING_PRIVATE_KEY set)"
    }
}

# 4. Wire pub mod daili_blood; and startup self_check() into src-tauri/src/lib.rs
$libPath = Join-Path $srcDir "lib.rs"
$lib = Get-Content -Path $libPath -Raw -Encoding utf8
if ($lib -notmatch "pub mod daili_blood;") {
    $lib = $lib -replace "mod cmd;", "mod cmd;`r`npub mod daili_blood;"
}
$anchor = 'logging!(debug, Type::Setup, "开始应用初始化...");'
$hook = @'
logging!(debug, Type::Setup, "开始应用初始化...");
                match crate::daili_blood::self_check() {
                    Some(status) => logging!(info, Type::Setup, "daili_blood active: {}", status),
                    None => logging!(warn, Type::Setup, "daili_blood sidecar unavailable"),
                }
'@
if ($lib -notmatch "daili_blood::self_check") {
    if ($lib -notmatch [regex]::Escape($anchor)) {
        throw "Could not find startup anchor in lib.rs"
    }
    $lib = $lib.Replace($anchor, $hook)
}
Set-Content -Path $libPath -Value $lib -Encoding utf8

# 5. Wire allowInsecure guard into src-tauri/src/config/prfitem.rs
$prfPath = Join-Path $srcDir "config\prfitem.rs"
$prf = Get-Content -Path $prfPath -Raw -Encoding utf8
$prfAnchor = '    Ok(content.into())'
$prfHook = @'
    if crate::daili_blood::has_forbidden_allow_insecure(&content) == Some(true) {
        anyhow::bail!("profile contains forbidden legacy allowInsecure: true (blocked by daili_blood)");
    }
    Ok(content.into())
'@
if ($prf -notmatch "daili_blood::has_forbidden_allow_insecure") {
    if ($prf -notmatch [regex]::Escape($prfAnchor)) {
        throw "Could not find read_profile_item_file return anchor in prfitem.rs"
    }
    $idx = $prf.IndexOf($prfAnchor)
    $prf = $prf.Substring(0, $idx) + $prfHook + $prf.Substring($idx + $prfAnchor.Length)
}
Set-Content -Path $prfPath -Value $prf -Encoding utf8

# 6. DELETE replaced Rust crate: crates/clash-verge-limiter
$limiterCrateDir = Join-Path $UpstreamDir "crates\clash-verge-limiter"
if (Test-Path $limiterCrateDir) {
    Remove-Item -Recurse -Force $limiterCrateDir
    Write-Host "Deleted replaced Rust crate: crates/clash-verge-limiter"
}

$rootCargo = Join-Path $UpstreamDir "Cargo.toml"
$rc = Get-Content -Path $rootCargo -Raw -Encoding utf8
$rc = ($rc -split "`r?`n" | Where-Object { $_ -notmatch 'clash-verge-limiter' }) -join "`n"
Set-Content -Path $rootCargo -Value $rc -Encoding utf8

$appCargo = Join-Path $UpstreamDir "src-tauri\Cargo.toml"
$ac = Get-Content -Path $appCargo -Raw -Encoding utf8
$ac = ($ac -split "`r?`n" | Where-Object { $_ -notmatch 'clash-verge-limiter' }) -join "`n"
Set-Content -Path $appCargo -Value $ac -Encoding utf8

$trayMod = Join-Path $srcDir "core\tray\mod.rs"
$tm = Get-Content -Path $trayMod -Raw -Encoding utf8
$tm = $tm.Replace(
    'use clash_verge_limiter::{Limiter, SystemClock, SystemLimiter};',
    'use crate::daili_blood::{Limiter, SystemClock, SystemLimiter};'
)
Set-Content -Path $trayMod -Value $tm -Encoding utf8

$winMgr = Join-Path $srcDir "utils\window_manager.rs"
$wm = Get-Content -Path $winMgr -Raw -Encoding utf8
$wm = $wm.Replace(
    'use clash_verge_limiter::Limiter;',
    'use crate::daili_blood::Limiter;'
)
$wm = $wm.Replace(
    'clash_verge_limiter::SystemClock,',
    'crate::daili_blood::SystemClock,'
)
Set-Content -Path $winMgr -Value $wm -Encoding utf8


# 7. DELETE replaced Rust crates: crates/clash-verge-signal & crates/clash-verge-backup-archive
foreach ($crate in @("clash-verge-signal", "clash-verge-backup-archive")) {
    $crateDir = Join-Path $UpstreamDir "crates\$crate"
    if (Test-Path $crateDir) {
        Remove-Item -Recurse -Force $crateDir
        Write-Host "Deleted replaced Rust crate: crates/$crate"
    }
    $rc = Get-Content -Path $rootCargo -Raw -Encoding utf8
    $rc = ($rc -split "`r?`n" | Where-Object { $_ -notmatch [regex]::Escape($crate) }) -join "`n"
    Set-Content -Path $rootCargo -Value $rc -Encoding utf8

    $ac = Get-Content -Path $appCargo -Raw -Encoding utf8
    $ac = ($ac -split "`r?`n" | Where-Object { $_ -notmatch [regex]::Escape($crate) }) -join "`n"
    Set-Content -Path $appCargo -Value $ac -Encoding utf8
}

$backupRs = Join-Path $srcDir "core\backup.rs"
$bk = Get-Content -Path $backupRs -Raw -Encoding utf8
$bk = $bk.Replace(
    'use clash_verge_backup_archive::BackupWriter;',
    'use crate::daili_blood::BackupWriter;'
)
Set-Content -Path $backupRs -Value $bk -Encoding utf8

$resolveMod = Join-Path $srcDir "utils\resolve\mod.rs"
$rm = Get-Content -Path $resolveMod -Raw -Encoding utf8
$rm = $rm.Replace(
    'clash_verge_signal::register(feat::quit);',
    'crate::daili_blood::signal_register(feat::quit);'
)
Set-Content -Path $resolveMod -Value $rm -Encoding utf8

Write-Host "Successfully wired daili_blood and deleted limiter + signal + backup-archive in $UpstreamDir"

# 8. DELETE replaced Rust crate: crates/clash-verge-i18n (all 15 locales verified in Blood daili-blood/core/i18n-v2)
$i18nCrateDir = Join-Path $UpstreamDir "crates\clash-verge-i18n"
if (Test-Path $i18nCrateDir) {
    Remove-Item -Recurse -Force $i18nCrateDir
    Write-Host "Deleted replaced Rust crate: crates/clash-verge-i18n"
}
$rc = Get-Content -Path $rootCargo -Raw -Encoding utf8
$rc = ($rc -split "`r?`n" | Where-Object { $_ -notmatch 'clash-verge-i18n' }) -join "`n"
Set-Content -Path $rootCargo -Value $rc -Encoding utf8

$ac = Get-Content -Path $appCargo -Raw -Encoding utf8
$ac = ($ac -split "`r?`n" | Where-Object { $_ -notmatch 'clash-verge-i18n' }) -join "`n"
Set-Content -Path $appCargo -Value $ac -Encoding utf8

Get-ChildItem -Path $srcDir -Recurse -Filter "*.rs" | ForEach-Object {
    $content = Get-Content -Path $_.FullName -Raw -Encoding utf8
    if ($content -match "clash_verge_i18n") {
        $updated = $content.Replace("use clash_verge_i18n;", "")
        $updated = $updated.Replace("use clash_verge_i18n::", "use crate::daili_blood::i18n::")
        $updated = $updated.Replace("clash_verge_i18n::", "crate::daili_blood::i18n::")
        if ($updated -ne $content) {
            Set-Content -Path $_.FullName -Value $updated -Encoding utf8
        }
    }
}

# 9. Wire WebDAV URL and backup filename guards in src-tauri/src/cmd/webdav.rs
$webdavCmd = Join-Path $srcDir "cmd\webdav.rs"
$wd = Get-Content -Path $webdavCmd -Raw -Encoding utf8
$wdUrlAnchor = '    let url: String = url.into();'
$wdUrlHook = @'
    if crate::daili_blood::validate_webdav_url(&url) == Some(false) {
        return Err("invalid WebDAV URL (blocked by daili_blood)".into());
    }
    let url: String = url.into();
'@
if ($wd -notmatch "daili_blood::validate_webdav_url") {
    if ($wd -notmatch [regex]::Escape($wdUrlAnchor)) {
        throw "Could not find save_webdav_config anchor in cmd/webdav.rs"
    }
    $wd = $wd.Replace($wdUrlAnchor, $wdUrlHook)
}
$wdFileAnchor = '    let filename: String = filename.into();'
$wdFileHook = @'
    if crate::daili_blood::validate_webdav_filename(&filename) == Some(false) {
        return Err("invalid WebDAV backup filename (blocked by daili_blood)".into());
    }
    let filename: String = filename.into();
'@
if ($wd -notmatch "daili_blood::validate_webdav_filename") {
    $wd = $wd.Replace($wdFileAnchor, $wdFileHook)
}
Set-Content -Path $webdavCmd -Value $wd -Encoding utf8

# 10. Wire hotkey normalization in src-tauri/src/core/hotkey.rs
$hotkeyRs = Join-Path $srcDir "core\hotkey.rs"
$hk = Get-Content -Path $hotkeyRs -Raw -Encoding utf8
$hkAnchor = '    pub async fn register_hotkey_with_function(&self, hotkey: &str, function: HotkeyFunction) -> Result<()> {'
$hkHook = @'
    pub async fn register_hotkey_with_function(&self, hotkey: &str, function: HotkeyFunction) -> Result<()> {
        let _daili_norm_hotkey = crate::daili_blood::normalize_hotkey(hotkey);
        let hotkey = _daili_norm_hotkey.as_deref().unwrap_or(hotkey);
'@
if ($hk -notmatch "daili_blood::normalize_hotkey") {
    if ($hk -notmatch [regex]::Escape($hkAnchor)) {
        throw "Could not find register_hotkey_with_function anchor in core/hotkey.rs"
    }
    $hk = $hk.Replace($hkAnchor, $hkHook)
    Set-Content -Path $hotkeyRs -Value $hk -Encoding utf8
}

Write-Host "Successfully wired i18n + webdav + hotkey and deleted clash-verge-i18n in $UpstreamDir"

# 11. Wire Blood subscription URL normalization (core/subscription) into src-tauri/src/config/prfitem.rs
$prfSubAnchor = '    let document = decode_subscription(&url, resp.headers(), resp.text())?;'
$prfSubHook = @'
    let _daili_norm_url = crate::daili_blood::normalize_subscription_url(&url);
    let _daili_decode_url: &str = _daili_norm_url.as_deref().unwrap_or(url.as_ref());
    let document = decode_subscription(_daili_decode_url, resp.headers(), resp.text())?;
'@
$prfContent = Get-Content -Path $prfPath -Raw -Encoding utf8
if ($prfContent -notmatch "daili_blood::normalize_subscription_url") {
    if ($prfContent -notmatch [regex]::Escape($prfSubAnchor)) {
        throw "Could not find decode_subscription anchor in config/prfitem.rs"
    }
    $prfContent = $prfContent.Replace($prfSubAnchor, $prfSubHook)
    Set-Content -Path $prfPath -Value $prfContent -Encoding utf8
}

# 12. Wire Blood subscription URL redaction logging (core/subscription-v2) into src-tauri/src/utils/resolve/scheme.rs
$schemePath = Join-Path $srcDir "utils\resolve\scheme.rs"
$scContent = Get-Content -Path $schemePath -Raw -Encoding utf8
$scAnchor = '    let Some(link) = decode_subscription_link(&link_parsed) else {'
$scHook = @'
    let _daili_redacted_link = crate::daili_blood::redact_subscription_url(link_parsed.as_str());
    logging!(debug, Type::Setup, "resolving subscription scheme: {}", _daili_redacted_link.as_deref().unwrap_or("<redacted>"));
    let Some(link) = decode_subscription_link(&link_parsed) else {
'@
if ($scContent -notmatch "daili_blood::redact_subscription_url") {
    if ($scContent -notmatch [regex]::Escape($scAnchor)) {
        throw "Could not find decode_subscription_link anchor in utils/resolve/scheme.rs"
    }
    $scContent = $scContent.Replace($scAnchor, $scHook)
    Set-Content -Path $schemePath -Value $scContent -Encoding utf8
}

Write-Host "Successfully wired subscription URL normalization & redaction into prfitem.rs and scheme.rs"
