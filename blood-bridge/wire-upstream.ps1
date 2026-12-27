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

# 3. Wire pub mod daili_blood; and startup self_check() into src-tauri/src/lib.rs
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

# 4. Wire allowInsecure guard into src-tauri/src/config/prfitem.rs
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

Write-Host "Successfully wired daili_blood into $UpstreamDir"
