<#
Addendum V3: update the Moodfish engine that every app uses.

  update_engine.ps1                    make a new version from the branch head, test it, switch current.txt if it passes
  update_engine.ps1 -List              show the versions and which one is in use
  update_engine.ps1 -Use <name>        roll back (or forward): point current.txt at a version, or at "frozen-35"
  update_engine.ps1 -InstallShortcut   put the "Update Moodfish" shortcut on the desktop

The work is in tools\update_engine.py. It waits only while Full power is loaded, another update or a test, report or review
run is going, or memory is short (an idle engine that an app keeps open never blocks it), keeps Windows awake while it works,
keeps the three newest versions and never deletes one in use.
Versions: X:\Moodfish\engine\<date>-<commit>. The apps read X:\Moodfish\engine\current.txt when they start.
#>
param(
    [switch]$InstallShortcut,
    [switch]$List,
    [string]$Use = "",
    [string]$Commit = "",
    [double]$WaitMinutes = 120,
    [switch]$NoPause
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$script = Join-Path $PSScriptRoot "update_engine.ps1"

function Wait-ForEnter {
    if ($NoPause) { return }
    try { [void](Read-Host "Press Enter to close") } catch { }
}

if ($InstallShortcut) {
    $desktop = [Environment]::GetFolderPath("Desktop")
    $lnk = Join-Path $desktop "Update Moodfish.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $s = $shell.CreateShortcut($lnk)
    $s.TargetPath = (Get-Command powershell.exe).Source
    $s.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$script`""
    $s.WorkingDirectory = $repo
    $s.Description = "Make a new Moodfish engine version from the branch head, test it, and switch the apps to it if it passes"
    $ico = "X:\Moodfish\online\moodfish.ico"
    if (Test-Path $ico) { $s.IconLocation = $ico }
    $s.Save()
    Write-Host "Shortcut made: $lnk"
    exit 0
}

$py = Join-Path $repo ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "The project's Python environment is missing: $py"
    Wait-ForEnter
    exit 3
}

$argList = @((Join-Path $PSScriptRoot "update_engine.py"), "--repo", $repo, "--wait-minutes", $WaitMinutes)
if ($List) { $argList += "--list" }
if ($Use) { $argList += @("--use", $Use) }
if ($Commit) { $argList += @("--commit", $Commit) }

& $py @argList
$code = $LASTEXITCODE
if ($code -eq 0) { Write-Host "`nUpdate finished." } else { Write-Host "`nThe update did not finish (code $code). Nothing was switched unless it says so above." }
Wait-ForEnter
exit $code
