<#
Installs, starts, upgrades, and removes GeoChronicle, and checks each step.

  .\tests\release\installer.ps1 -Setup release\GeoChronicle-1.1.0-setup.exe -Work C:\Temp\gc-installer [-Newer <setup of a later version>]

It refuses to run where GeoChronicle is or was installed. All project data goes to the work folder.
#>
param([Parameter(Mandatory)][string]$Setup, [Parameter(Mandatory)][string]$Work, [string]$Newer, [string]$Database)
$ErrorActionPreference = 'Stop'
$uninstall = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\GeoChronicle'
$memory = 'HKCU:\Software\GeoChronicle'  # The installer remembers its folder here, also after uninstalling.
$default = Join-Path $env:LOCALAPPDATA 'Programs\GeoChronicle'
$real = Join-Path $env:LOCALAPPDATA 'GeoChronicle'
$startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) 'GeoChronicle\GeoChronicle.lnk'
$desktop = Join-Path ([Environment]::GetFolderPath('Desktop')) 'GeoChronicle.lnk'
foreach ($path in $uninstall, $memory, $default, $startMenu, $desktop) { if (Test-Path $path) { throw "GeoChronicle is or was installed here ($path). Use a virtual machine." } }
if ((Test-Path $Work) -and (Get-ChildItem $Work)) { throw 'The work folder must be empty.' }
$Work = (New-Item -ItemType Directory -Force $Work).FullName
if ($Work.StartsWith($real, 'OrdinalIgnoreCase')) { throw 'The work folder must not be inside the real data folder.' }
$app = Join-Path $Work 'app'; $data = Join-Path $Work 'data'
$failed = 0

function Test-That([string]$Name, [bool]$Passed, $Detail = '') {
    if (-not $Passed) { $script:failed++ }
    "$(if ($Passed) { 'PASS' } else { 'FAIL' })  $Name$(if ("$Detail") { "  [$Detail]" })"
}
function Get-RealData { if (Test-Path "$real\geochronicle.db") { (Get-FileHash "$real\geochronicle.db").Hash } else { 'none' } }
function Install([string]$File, [string[]]$Options) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $process = Start-Process $File -ArgumentList $Options -PassThru -Wait
    [pscustomobject]@{ Code = $process.ExitCode; Seconds = [math]::Round($clock.Elapsed.TotalSeconds) }
}
function Uninstall([string]$Folder) {
    # With _?= the uninstaller does not copy itself away first, so it can be waited for. It then leaves its own file.
    $process = Start-Process (Join-Path $Folder 'uninstall.exe') -ArgumentList '/S', "_?=$Folder" -PassThru -Wait
    Remove-Item (Join-Path $Folder 'uninstall.exe') -ErrorAction SilentlyContinue
    if ((Test-Path $Folder) -and -not (Get-ChildItem $Folder -Force)) { Remove-Item $Folder }
    $process.ExitCode
}
function Get-Children([int]$Id) { @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$Id") }
function Test-App([string]$Folder, [string]$Label) {
    $env:GEOCHRONICLE_DATA_DIR = $data; $env:GEOCHRONICLE_TEST_MODE = '1'; $env:WEBVIEW2_USER_DATA_FOLDER = Join-Path $Work 'webview'
    try {
        $process = Start-Process (Join-Path $Folder 'geochronicle.exe') -PassThru
        $until = (Get-Date).AddSeconds(60)
        do { Start-Sleep -Milliseconds 500; $log = Get-Content (Join-Path $data 'logs\backend.log') -Raw -ErrorAction SilentlyContinue }
        until ((Get-Date) -gt $until -or $process.HasExited -or ((Test-Path "$data\geochronicle.db") -and (Get-Children $process.Id | Where-Object Name -eq 'geochronicle-backend.exe') -and $process.MainWindowHandle -ne 0))
        Start-Sleep 4
        $process.Refresh()
        $backend = Get-Children $process.Id | Where-Object Name -eq 'geochronicle-backend.exe'
        Test-That "$Label starts with a window and its own backend" (-not $process.HasExited -and $process.MainWindowTitle -eq 'GeoChronicle' -and $backend -and $backend.ExecutablePath -eq (Join-Path $Folder 'backend\geochronicle-backend.exe')) $process.MainWindowTitle
        [void]$process.CloseMainWindow()
        $ended = $process.WaitForExit(15000)
        Start-Sleep 1
        Test-That "$Label closes, and its backend with it" ($ended -and -not ($backend | Where-Object { Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }))
        if (-not $ended) { $process.Kill() }
    } finally { Remove-Item Env:GEOCHRONICLE_DATA_DIR, Env:GEOCHRONICLE_TEST_MODE, Env:WEBVIEW2_USER_DATA_FOLDER -ErrorAction SilentlyContinue }
}

$before = Get-RealData
New-Item -ItemType Directory $data | Out-Null
if ($Database) { Copy-Item -LiteralPath $Database (Join-Path $data 'geochronicle.db') }

# Default folder, with shortcuts.
$result = Install $Setup @('/S')
Test-That 'installs without questions or administrator rights' ($result.Code -eq 0) "$($result.Seconds) s"
Test-That 'the default folder is Programs\GeoChronicle' (Test-Path "$default\geochronicle.exe")
if ($failed) { throw 'The first installation failed. Remove what it left before trying again.' }
$entry = Get-ItemProperty $uninstall -ErrorAction SilentlyContinue
Test-That 'is registered with Windows' ($entry.DisplayName -eq 'GeoChronicle' -and $entry.DisplayVersion -and $entry.UninstallString) "$($entry.DisplayName) $($entry.DisplayVersion), $($entry.Publisher), $([math]::Round($entry.EstimatedSize / 1KB)) MB"
Test-That 'has a Start menu shortcut' (Test-Path $startMenu)
Test-That 'has a desktop shortcut after a silent installation' (Test-Path $desktop)
Test-That 'uninstalls' ((Uninstall $default) -eq 0)
Test-That 'leaves no program files, shortcuts, or registration' (-not ((Test-Path $default) -or (Test-Path $startMenu) -or (Test-Path $desktop) -or (Test-Path $uninstall)))

# Chosen folder.
$result = Install $Setup @('/S', '/NS', "/D=$app")
Test-That 'installs into a chosen folder' ($result.Code -eq 0 -and (Test-Path "$app\geochronicle.exe") -and (Test-Path "$app\backend\geochronicle-backend.exe") -and (Test-Path "$app\ffmpeg\ffmpeg.exe") -and (Test-Path "$app\ffmpeg\ffprobe.exe")) "$($result.Seconds) s, $((Get-ChildItem $app -Recurse -File).Count) files"
Test-That 'creates no shortcuts when told not to' (-not ((Test-Path $startMenu) -or (Test-Path $desktop)))
Test-That 'includes the licenses' ((Test-Path "$app\ffmpeg\LICENSE") -and (Get-Item "$app\THIRD-PARTY-NOTICES.txt").Length -gt 100KB)
Test-App $app 'the installed app'

if ($Newer) {
    Set-Content "$app\backend\_internal\left-over.txt" 'from the old version'
    Set-Content "$data\media-marker.txt" 'user data'
    $old = $entry.DisplayVersion
    $result = Install $Newer @('/S', '/NS')
    $entry = Get-ItemProperty $uninstall
    Test-That 'upgrades in the folder of the old version' ($result.Code -eq 0 -and $entry.DisplayVersion -ne $old -and $entry.InstallLocation.Trim('"') -eq $app) "$old to $($entry.DisplayVersion)"
    Test-That 'leaves no file of the old version among the new ones' (-not (Test-Path "$app\backend\_internal\left-over.txt"))
    Test-That 'keeps user data when upgrading' (Test-Path "$data\media-marker.txt")
    Test-App $app 'the upgraded app'
    $result = Install $Setup @('/S', '/NS')
    Test-That 'refuses to replace it with an older version' ((Get-ItemProperty $uninstall).DisplayVersion -eq $entry.DisplayVersion) "exit code $($result.Code)"
}

$files = @(Get-ChildItem $data -Recurse -File | ForEach-Object FullName)
Test-That 'uninstalls from the chosen folder' ((Uninstall $app) -eq 0 -and -not (Test-Path $app))
Test-That 'remembers only its folder in the registry' ((Get-ItemProperty "$memory\GeoChronicle" -ErrorAction SilentlyContinue).'(default)' -eq $app)
Remove-Item $memory -Recurse -Confirm:$false -ErrorAction SilentlyContinue
Test-That 'keeps all user data when uninstalling' (-not ($files | Where-Object { -not (Test-Path -LiteralPath $_) })) "$($files.Count) files"
Test-That 'did not touch the real data folder' ((Get-RealData) -eq $before)
"`n$failed failed"
exit [int]($failed -gt 0)
