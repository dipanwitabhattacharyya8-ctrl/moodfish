<#
Addendum V3: update the Moodfish engine that every app uses.

  update_engine.ps1                    make a new version from the branch head, test it, switch current.txt if it passes
  update_engine.ps1 -List              show the versions and which one is in use
  update_engine.ps1 -Use <name>        roll back (or forward): point current.txt at a version, or at "frozen-35"
  update_engine.ps1 -InstallShortcut   put the "Update Moodfish" shortcut on the desktop

The work is in tools\update_engine.py. It waits only while Full power is loaded, another update or test run is going, or
memory is short (an idle engine that an app keeps open does not block it), keeps Windows awake while it works, keeps
the three newest versions and never deletes the one in use.
Versions: X:\moodfish-engine\<date>-<commit>. The apps read X:\moodfish-engine\current.txt when they start.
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
    $ico = "X:\moodfish-online\moodfish.ico"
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

$pyBootstrap = @'
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

ue_path = Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("update_engine", ue_path)
ue = importlib.util.module_from_spec(spec)
sys.modules["update_engine"] = ue
spec.loader.exec_module(ue)

FULL_POWER_BYTES = 700 * 1024 * 1024  # Full power allocates >= 1 GB hash (64/256 MB graders sit well below)
TEST_CMD_RE = re.compile(
    r"(?:^|\s|[/\\])(?:pytest|unittest)\b|[\\/]documentsmoodfish[\\/](?:tools|tests)[\\/]|"
    r"moodfish\.report|moodfish\.review|run_app_games\.py|test_next_move\.py|"
    r"test_results\.py|test_moodfish_clock\.py|update_engine\.(?:py|ps1)",
    re.I,
)


def list_processes_with_mem():
    ps = (
        "Get-CimInstance Win32_Process | Select-Object "
        "@{n='pid';e={[int]$_.ProcessId}},"
        "@{n='ppid';e={[int]$_.ParentProcessId}},"
        "@{n='name';e={$_.Name}},"
        "@{n='path';e={$_.ExecutablePath}},"
        "@{n='cmd';e={$_.CommandLine}},"
        "@{n='priv';e={[int64]$_.PrivatePageCount}} | ConvertTo-Json -Compress"
    )
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, timeout=60)
    if r.returncode != 0 or not r.stdout.strip():
        raise ue.UpdateError("could not list the running processes: " + r.stderr.decode("utf-8", "replace").strip()[:200])
    data = json.loads(r.stdout.decode("utf-8", "replace"))
    return data if isinstance(data, list) else [data]


def find_busy_only_heavy(procs, own_pid):
    skip = ue.own_tree(procs, own_pid)
    reasons = []
    for p in procs:
        if p["pid"] in skip:
            continue
        name = p.get("name") or ""
        lname = name.lower()
        path = (p.get("path") or "").lower()
        cmd = p.get("cmd") or ""
        priv = int(p.get("priv") or 0)
        if (re.match(r"^stockfish-19.*\.exe$", name, re.I)
                or (("moodfish-play" in path or "moodfish-online" in path) and lname.startswith("stockfish"))
                or (lname.startswith("stockfish") and priv >= FULL_POWER_BYTES)):
            reasons.append(f"Full power is loaded ({name}, process {p['pid']})")
        elif re.search(r"update_engine\.(?:py|ps1)", cmd, re.I):
            reasons.append(f"another update is running ({name}, process {p['pid']})")
        elif lname in ("pytest.exe", "moodfish-report.exe", "moodfish-review.exe") or (
                lname in ("python.exe", "pythonw.exe") and TEST_CMD_RE.search(cmd)):
            reasons.append(f"a test or engine job is running ({name}, process {p['pid']}: {cmd[:90]})")
    return reasons


def blockers_only_heavy(own_pid, procs_fn=list_processes_with_mem, mem_fn=ue.free_memory_gb,
                        min_commit=ue.MIN_FREE_COMMIT_GB, min_ram=ue.MIN_FREE_RAM_GB):
    reasons = ue.find_busy(procs_fn(), own_pid)
    ram, commit = mem_fn()
    if commit < min_commit:
        reasons.append(f"only {commit:.1f} GB of commit memory is free (need {min_commit:.0f})")
    if ram < min_ram:
        reasons.append(f"only {ram:.1f} GB of RAM is free (need {min_ram:.0f})")
    return reasons


ue.list_processes = list_processes_with_mem
ue.find_busy = find_busy_only_heavy
ue.blockers = blockers_only_heavy
sys.exit(ue.main(sys.argv[3:]))
'@

$pyEncoded = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($pyBootstrap))
& $py -c "import base64, sys; exec(base64.b64decode(sys.argv[1]).decode('utf-8'))" $pyEncoded @argList
$code = $LASTEXITCODE
if ($code -eq 0) { Write-Host "`nUpdate finished." } else { Write-Host "`nThe update did not finish (code $code). Nothing was switched unless it says so above." }
Wait-ForEnter
exit $code
