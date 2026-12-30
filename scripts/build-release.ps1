<#
Builds the Windows release: the packaged backend, the installer, and the portable archive.

  .\scripts\build-release.ps1                          uses the FFmpeg on PATH
  .\scripts\build-release.ps1 -FfmpegDir C:\ffmpeg     uses the build in that folder (with bin, LICENSE, README.txt)

Needs Node.js, Rust (MSVC), Python 3.12, and an FFmpeg build. Results are written to release\.
The first run downloads Python packages, and Tauri downloads NSIS and the WebView2 bootstrapper.
#>
param([string]$FfmpegDir, [switch]$SkipInstall)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$desktop = Join-Path $root 'apps\desktop'
$backend = Join-Path $root 'services\backend'
$build = Join-Path $root 'build'
$bundle = Join-Path $build 'bundle'
$release = Join-Path $root 'release'
$version = (Get-Content (Join-Path $desktop 'src-tauri\tauri.conf.json') -Raw | ConvertFrom-Json).version

function Invoke-Tool([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program ended with code $LASTEXITCODE." }
}
function Remove-Output([string]$Path) { if (Test-Path -LiteralPath $Path) { Remove-Item -LiteralPath $Path -Recurse -Force } }

# One version number everywhere.
foreach ($file in @((Join-Path $desktop 'package.json'), (Join-Path $desktop 'src-tauri\Cargo.toml'), (Join-Path $backend 'pyproject.toml'))) {
    if (-not (Select-String -LiteralPath $file -Pattern "version`"?\s*[=:]\s*`"$([regex]::Escape($version))`"" -Quiet)) { throw "$file does not have version $version." }
}

Write-Host "GeoChronicle $version" -ForegroundColor Cyan
Write-Host '1/5 FFmpeg'
if (-not $FfmpegDir) {
    $found = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
    if (-not $found) { throw 'FFmpeg was not found. Pass -FfmpegDir with the folder of an FFmpeg build.' }
    $file = Get-Item -LiteralPath $found.Source
    if ($file.Target) { $file = Get-Item -LiteralPath @($file.Target)[0] }
    $FfmpegDir = Split-Path $file.DirectoryName -Parent
}
Remove-Output $bundle
$ffmpeg = New-Item -ItemType Directory (Join-Path $bundle 'ffmpeg')
foreach ($name in 'bin\ffmpeg.exe', 'bin\ffprobe.exe', 'LICENSE', 'README.txt') {
    $source = Join-Path $FfmpegDir $name
    if (-not (Test-Path -LiteralPath $source)) { throw "$source is missing. The license and readme must be distributed with FFmpeg." }
    Copy-Item -LiteralPath $source -Destination $ffmpeg
}
$tool = Join-Path $ffmpeg 'ffmpeg.exe'
$encoders = (& $tool -hide_banner -encoders) -join "`n"
$filters = (& $tool -hide_banner -filters) -join "`n"
foreach ($name in 'libx264', 'aac') { if ($encoders -notmatch "\b$name\b") { throw "This FFmpeg build has no $name encoder." } }
foreach ($name in 'ass', 'subtitles', 'xfade', 'sidechaincompress', 'alimiter') { if ($filters -notmatch "\b$name\b") { throw "This FFmpeg build has no $name filter." } }

Write-Host '2/5 Backend'
$environment = Join-Path $build 'backend-env'
$python = Join-Path $environment 'Scripts\python.exe'
if (-not $SkipInstall) {
    if (-not (Test-Path -LiteralPath $python)) { Invoke-Tool 'py' @('-3.12', '-m', 'venv', $environment) }
    Invoke-Tool $python @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '-r', (Join-Path $backend 'requirements-release.txt'), 'pyinstaller>=6.11,<7')
    Invoke-Tool $python @('-m', 'pip', 'check')
}
Invoke-Tool $python @('-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN', '--distpath', $bundle, '--workpath', (Join-Path $build 'pyinstaller'), (Join-Path $backend 'geochronicle-backend.spec'))

Write-Host '3/5 Licenses'
Invoke-Tool $python @((Join-Path $PSScriptRoot 'third_party_notices.py'), $root, (Join-Path $environment 'Lib\site-packages'), (Join-Path $bundle 'THIRD-PARTY-NOTICES.txt'))

Write-Host '4/5 Desktop app and installer'
Push-Location $desktop
try {
    if (-not $SkipInstall) { Invoke-Tool 'npm' @('ci', '--no-audit', '--no-fund') }
    $target = Join-Path $desktop 'src-tauri\target\release'
    Remove-Output (Join-Path $target 'backend'); Remove-Output (Join-Path $target 'ffmpeg'); Remove-Output (Join-Path $target 'bundle\nsis')
    # Rust writes source paths into the program. Without this, they would contain the builder's Windows account name.
    $cargo = if ($env:CARGO_HOME) { $env:CARGO_HOME } else { Join-Path $env:USERPROFILE '.cargo' }
    $env:CARGO_ENCODED_RUSTFLAGS = "--remap-path-prefix=$env:USERPROFILE=home", "--remap-path-prefix=$cargo=cargo", "--remap-path-prefix=$root=geochronicle" -join [char]0x1f
    try { Invoke-Tool 'npm' @('run', 'tauri', '--', 'build', '--config', 'src-tauri/tauri.release.conf.json') }
    finally { Remove-Item Env:CARGO_ENCODED_RUSTFLAGS }
    $program = [Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes((Join-Path $target 'geochronicle.exe')))
    if ($program.IndexOf($env:USERPROFILE, [StringComparison]::OrdinalIgnoreCase) -ge 0) { throw 'The program contains the path of your user folder.' }
} finally { Pop-Location }

Write-Host '5/5 Release folder'
Remove-Output $release
New-Item -ItemType Directory $release | Out-Null
Copy-Item (Join-Path $target 'bundle\nsis\*-setup.exe') (Join-Path $release "GeoChronicle-$version-setup.exe")
$portable = Join-Path $build 'portable\GeoChronicle'
Remove-Output (Split-Path $portable -Parent)
New-Item -ItemType Directory $portable | Out-Null
Copy-Item (Join-Path $target 'geochronicle.exe') (Join-Path $portable 'GeoChronicle.exe')
Copy-Item (Join-Path $bundle '*') $portable -Recurse
Set-Content (Join-Path $portable 'portable.txt') 'This file makes this copy portable: projects are kept in the data folder beside it. Do not delete it.' -Encoding ascii
Invoke-Tool "$env:SystemRoot\System32\tar.exe" @('-a', '-c', '-f', (Join-Path $release "GeoChronicle-$version-portable.zip"), '-C', (Split-Path $portable -Parent), 'GeoChronicle')
foreach ($name in 'RELEASE-NOTES', 'INSTALLATION', 'UPGRADING', 'BACKUP-AND-RECOVERY') { Copy-Item (Join-Path $root "docs\$name.md") $release }
# Plain line feeds, so that `sha256sum -c` can read the list too.
$sums = Get-ChildItem $release -File | Where-Object Extension -In '.exe', '.zip' | ForEach-Object { "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)`n" }
Set-Content (Join-Path $release 'SHA256SUMS.txt') (-join $sums) -Encoding ascii -NoNewline
Get-ChildItem $release | Select-Object Name, @{ n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } } | Format-Table -AutoSize
