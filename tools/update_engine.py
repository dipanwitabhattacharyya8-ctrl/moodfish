"""Addendum V3: make a new engine version from the branch head, test it, and switch the apps to it only if it passes.

    python tools\\update_engine.py                 # the normal update (what the "Update Moodfish" shortcut runs)
    python tools\\update_engine.py --list          # the versions, and which one is in use
    python tools\\update_engine.py --use <name>    # roll back (or forward): point current.txt at a version, or "frozen-35"

Versions live in X:\\Moodfish\\engine\\<date>-<commit>. Each is a frozen copy made the way frozen-35 was: the code from one git
commit, the data it needs (blended book, style, think-time fit, opening names), its own .venv, its own config.toml and a
FROZEN.txt. X:\\Moodfish\\engine\\current.txt holds the folder the apps use. Only the standard library is used here.
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ENGINE_ROOT = Path(r"X:\Moodfish\engine")
FALLBACK = Path(r"X:\Moodfish\frozen-35")            # may be named by current.txt; never deleted, never made here
WHEELS = Path(r"X:\Moodfish\downloads\wheels") / f"py{sys.version_info.major}{sys.version_info.minor}"
KEEP_VERSIONS = 3
DATA_FILES = ("blend_book.json", "style.toml", "think_time.json", "openings.json")   # git-ignored, so copied from the repo
VERSION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-[0-9a-f]{7,40}$")
STATUS_FILE = "BUILD-STATUS.json"
KNOWN_FAILURES_SOURCE = Path("tools") / "engine_known_failures.txt"
MIN_FREE_COMMIT_GB = 10.0                                # free commit (page file included): see the report-run notes
MIN_FREE_RAM_GB = 4.0


def say(msg: str) -> None:
    print(msg, flush=True)


class UpdateError(Exception):
    """Something the update can't go on past; the message is for the user."""


# ---------------------------------------------------------------------------------------------------- git
def find_git() -> str:
    found = shutil.which("git")
    if found:
        return found
    for p in (r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files (x86)\Git\cmd\git.exe"):
        if Path(p).exists():
            return p
    raise UpdateError("git was not found (it is not on PATH and not in C:\\Program Files\\Git).")


GIT_TIMEOUT = 120   # seconds (R13)


def git(repo: Path, *args: str, binary: bool = False):
    try:
        r = subprocess.run([find_git(), "-C", str(repo), *args], capture_output=True, timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise UpdateError(f"git {' '.join(args)} did not finish within {GIT_TIMEOUT} s") from None
    if r.returncode != 0:
        raise UpdateError(f"git {' '.join(args)} failed: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout if binary else r.stdout.decode("utf-8", "replace").strip()


def head_info(repo: Path, rev: str = "HEAD") -> dict:
    full = git(repo, "rev-parse", rev)
    short = git(repo, "rev-parse", "--short=7", rev)
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    subject = git(repo, "log", "-1", "--format=%s", rev)
    dirty = bool(git(repo, "status", "--porcelain", "--untracked-files=no"))
    return {"commit": full, "short": short, "branch": branch, "subject": subject, "dirty": dirty}


def version_name(date: dt.date, short: str) -> str:
    return f"{date.isoformat()}-{short}"


# ---------------------------------------------------------------------------------------------------- busy and memory
FULL_POWER_BYTES = 700 * 1024 * 1024  # Full power allocates >= 1 GB hash; Moodfish's 64/256 MB graders sit well below
TEST_CMD_RE = re.compile(
    r"(?:^|\s|[/\\])(?:pytest|unittest)\b|[\\/]moodfish[\\/]project[\\/](?:tools|tests)[\\/]|"
    r"moodfish[./\\](?:report|review)\b|"
    r"(?:^|\s|[/\\])(?:run_app_games|test_next_move|test_results|test_moodfish_clock|test_online|test_phone_browser)\.py\b",
    re.I,
)
UPDATE_CMD_RE = re.compile(r"update_engine\.(?:py|ps1)", re.I)


def own_tree(procs: list[dict], pid: int) -> set[int]:
    """This process, the processes above it (the shell that started it) and everything below it."""
    by_pid = {p["pid"]: p for p in procs}
    keep = {pid}
    cur = pid
    while cur in by_pid and by_pid[cur].get("ppid") in by_pid and by_pid[cur]["ppid"] not in keep:
        cur = by_pid[cur]["ppid"]
        keep.add(cur)
    changed = True
    while changed:
        changed = False
        for p in procs:
            if p.get("ppid") in keep and p["pid"] not in keep:
                keep.add(p["pid"])
                changed = True
    return keep


def _is_full_power(name: str, path: str, cmd: str, priv: int) -> bool:
    lname = name.lower()
    if re.match(r"^stockfish-19.*\.exe$", name, re.I):
        return True
    if not lname.startswith("stockfish"):
        return False
    path_norm = path.replace("/", "\\").lower()
    cmd_norm = cmd.replace("/", "\\").lower()
    if any(tag in path_norm or tag in cmd_norm for tag in ("\\moodfish\\play\\", "\\moodfish\\online\\")):
        return True
    return priv >= FULL_POWER_BYTES


def find_busy(procs: list[dict], own_pid: int) -> list[str]:
    """Plain-English reasons to wait before starting an update.

    `procs` are dicts with pid, ppid, name, path, cmd and priv (private memory bytes). Waits only while Full power is
    loaded (stockfish-19*.exe, any Stockfish under X:\\Moodfish\\play or X:\\Moodfish\\online, or any Stockfish using 700 MB
    or more), or while another update or a test, report or review run is going. Idle engines kept open by apps never block."""
    skip = own_tree(procs, own_pid)
    reasons = []
    for p in procs:
        if p["pid"] in skip:
            continue
        name = p.get("name") or ""
        lname = name.lower()
        path = p.get("path") or ""
        cmd = p.get("cmd") or ""
        priv = int(p.get("priv") or p.get("PrivatePageCount") or 0)
        if _is_full_power(name, path, cmd, priv):
            reasons.append(f"Full power is loaded ({name}, process {p['pid']})")
        elif UPDATE_CMD_RE.search(cmd):
            reasons.append(f"another update is running ({name}, process {p['pid']})")
        elif lname in ("pytest.exe", "moodfish-report.exe", "moodfish-review.exe") or (
            lname in ("python.exe", "pythonw.exe") and TEST_CMD_RE.search(cmd)
        ):
            reasons.append(f"a test, report or review run is going ({name}, process {p['pid']}: {cmd[:90]})")
    return reasons


def list_processes() -> list[dict]:
    ps = ("Get-CimInstance Win32_Process | Select-Object @{n='pid';e={[int]$_.ProcessId}},@{n='ppid';e={[int]$_.ParentProcessId}},"
          "@{n='name';e={$_.Name}},@{n='path';e={$_.ExecutablePath}},@{n='cmd';e={$_.CommandLine}},"
          "@{n='priv';e={[int64]$_.PrivatePageCount}} | ConvertTo-Json -Compress")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, timeout=60)
    if r.returncode != 0 or not r.stdout.strip():
        raise UpdateError("could not list the running processes: " + r.stderr.decode("utf-8", "replace").strip()[:200])
    data = json.loads(r.stdout.decode("utf-8", "replace"))
    return data if isinstance(data, list) else [data]


class _MemStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]


def free_memory_gb() -> tuple[float, float]:
    """(free RAM, free commit) in GB. Commit (RAM plus page file) is what runs out first on this PC."""
    st = _MemStatus()
    st.dwLength = ctypes.sizeof(_MemStatus)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
        raise UpdateError("could not read the free memory")
    gb = 1024 ** 3
    return st.ullAvailPhys / gb, st.ullAvailPageFile / gb


def blockers(own_pid: int, procs_fn=list_processes, mem_fn=free_memory_gb,
             min_commit=MIN_FREE_COMMIT_GB, min_ram=MIN_FREE_RAM_GB) -> list[str]:
    reasons = find_busy(procs_fn(), own_pid)
    ram, commit = mem_fn()
    if commit < min_commit:
        reasons.append(f"only {commit:.1f} GB of commit memory is free (need {min_commit:.0f})")
    if ram < min_ram:
        reasons.append(f"only {ram:.1f} GB of RAM is free (need {min_ram:.0f})")
    return reasons


def wait_until_clear(wait_minutes: float, own_pid: int, check=None, sleep=time.sleep, now=time.monotonic,
                     poll_s: float = 15.0, tell_every_s: float = 60.0) -> None:
    """Returns when nothing blocks; raises UpdateError when `wait_minutes` pass first (0 = don't wait)."""
    check = check or (lambda: blockers(own_pid))
    start = now()
    last_told = None
    while True:
        reasons = check()
        if not reasons:
            return
        waited = now() - start
        if waited >= wait_minutes * 60:
            raise UpdateError("not started, because " + "; ".join(reasons)
                              + (f". Waited {waited / 60:.0f} min." if wait_minutes else ".") + " Run the update again when it is done.")
        if last_told is None or now() - last_told >= tell_every_s:
            say("Waiting: " + "; ".join(reasons) + f" ({waited / 60:.0f} of {wait_minutes:.0f} min)")
            last_told = now()
        sleep(poll_s)


# ---------------------------------------------------------------------------------------------------- versions and current.txt
def read_status(folder: Path) -> dict | None:
    try:
        return json.loads((folder / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def current_folder(root: Path) -> Path | None:
    try:
        text = (root / "current.txt").read_text(encoding="utf-8-sig").strip()
    except OSError:
        return None
    return Path(text) if text else None


def write_current(root: Path, folder: Path) -> None:
    """Atomic: an app starting in the middle sees the old line or the new one, never half of one."""
    tmp = root / "current.txt.tmp"
    tmp.write_text(str(folder), encoding="utf-8")
    os.replace(tmp, root / "current.txt")


def versions(root: Path) -> list[Path]:
    """Finished, tested versions, oldest first (by the time they were built)."""
    found = []
    if root.is_dir():
        for d in root.iterdir():
            st = read_status(d) if d.is_dir() and VERSION_RE.match(d.name) else None
            if st and st.get("status") == "passed":
                found.append((st.get("built_at", ""), d.name, d))
    return [d for _, _, d in sorted(found)]


def _folder_patterns(folder: Path) -> list[re.Pattern[str]]:
    candidates = []
    for raw in (os.path.abspath(str(folder)), str(folder.resolve())):
        norm = os.path.normcase(raw).replace("/", "\\").rstrip("\\")
        if norm and norm not in candidates:
            candidates.append(norm)
    return [re.compile(r"(?:^|[\s\"'=,(;])" + re.escape(c) + r"(?:[\\\"'\s,);]|$)") for c in candidates]


def version_in_use_by_process(folder: Path, procs: list[dict]) -> dict | None:
    """Return the first running process whose program path or command line sits inside `folder`."""
    patterns = _folder_patterns(folder)
    for p in procs:
        path = os.path.normcase(p.get("path") or "").replace("/", "\\")
        cmd = os.path.normcase(p.get("cmd") or "").replace("/", "\\")
        if any(pat.search(path) or pat.search(cmd) for pat in patterns):
            return p
    return None


def to_prune(root: Path, keep: int = KEEP_VERSIONS, protect: tuple[Path, ...] = (),
             procs: list[dict] | None = None) -> list[Path]:
    """Versions beyond the newest `keep`, except the one in use, `protect`, and any used by a running program."""
    inuse = current_folder(root)
    safe = {Path(os.path.normcase(os.path.abspath(p))) for p in ([inuse] if inuse else []) + list(protect) + [FALLBACK]}
    vs = versions(root)
    old = vs[:-keep] if keep > 0 else vs
    prune = []
    for d in old:
        if Path(os.path.normcase(os.path.abspath(d))) in safe:
            continue
        if procs and version_in_use_by_process(d, procs) is not None:
            continue
        prune.append(d)
    return prune


def _count_entries(path: Path) -> int:
    total = 0
    for _, dirs, files in os.walk(path):
        total += len(dirs) + len(files)
    return total


def _rmtree_onerror(func, p, _exc):
    os.chmod(p, stat.S_IWRITE)
    func(p)


def leftover_removals(root: Path) -> list[Path]:
    """Leftover .removing-* staging folders under `root` from an earlier failed or interrupted deletion."""
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith(".removing-"))


def cleanup_leftover_removals(root: Path, procs: list[dict] | None = None) -> list[dict] | None:
    """Delete leftover .removing-* folders under `root` that no running process uses, logging what happened."""
    leftovers = leftover_removals(root)
    if not leftovers:
        return procs
    if procs is None:
        procs = list_processes()
    root_res = root.resolve()
    for d in leftovers:
        if d.resolve().parent != root_res:
            continue
        user = version_in_use_by_process(d, procs)
        if user is not None:
            say(f"  kept leftover {d.name} for now (process {user.get('pid')} is using it; will try again at the next update)")
            continue
        before = _count_entries(d)
        try:
            shutil.rmtree(d, onerror=_rmtree_onerror)
            say(f"  removed leftover {d.name} from an earlier update")
        except (OSError, UpdateError) as exc:
            remaining = _count_entries(d) if d.exists() else 0
            state = "partially deleted" if remaining < before else "still staged"
            say(f"  could not finish removing leftover {d.name} ({exc}); {state} ({remaining} of {before} entries left; will try again at the next update)")
    return procs


def remove_tree(path: Path, root: Path) -> None:
    """Delete a folder directly under the engine root, leaving it whole if nothing was deleted before failure."""
    path, root = path.resolve(), root.resolve()
    if path.parent != root or path.name == "" or path == root:
        raise UpdateError(f"refusing to delete {path}: it is not a folder directly under {root}")
    # Stage by renaming first: on Windows this fails before unlinking anything if any handle or cwd is open inside `path`.
    staging = root / f".removing-{path.name}-{os.getpid()}"
    if staging.exists():
        staging = root / f".removing-{path.name}-{os.getpid()}-{time.time_ns()}"
    path.rename(staging)
    before = _count_entries(staging)

    try:
        shutil.rmtree(staging, onerror=_rmtree_onerror)
    except BaseException:
        if staging.exists() and not path.exists() and _count_entries(staging) == before:
            try:
                staging.rename(path)
            except OSError:
                pass
        raise


def prune_old_versions(root: Path, protect: tuple[Path, ...] = (), procs: list[dict] | None = None) -> None:
    """Remove old versions beyond KEEP_VERSIONS, keeping any in use or impossible to delete completely."""
    candidates = to_prune(root, KEEP_VERSIONS, protect=protect)
    if not candidates:
        return
    if procs is None:
        procs = list_processes()
    for old in candidates:
        user = version_in_use_by_process(old, procs)
        if user is not None:
            say(f"  kept {old.name} for now (process {user.get('pid')} is using it; will try again at the next update)")
            continue
        try:
            remove_tree(old, root)
            say(f"  removed the oldest version {old.name} (the {KEEP_VERSIONS} newest are kept)")
        except (OSError, UpdateError) as exc:
            if old.exists():
                say(f"  could not remove {old.name} completely ({exc}); left it whole and will try again at the next update")
            else:
                staged = [p for p in leftover_removals(root) if p.name.startswith(f".removing-{old.name}-")]
                if staged:
                    s = staged[-1]
                    say(f"  could not finish removing {old.name} ({exc}); partially removed and left staged as {s.name} (will clean up at the next update)")
                else:
                    say(f"  could not finish removing {old.name} ({exc}); folder is no longer whole")


# ---------------------------------------------------------------------------------------------------- building a version
def toml_path(p: Path | str) -> str:
    return str(p).replace("\\", "/")


def version_config(text: str, folder: Path, maia_python: Path, maia_checkpoint: Path) -> str:
    """The commit's config.toml with a frozen copy's settings, the way frozen-35's was made: absolute Maia paths (read from the main
    project), the blended book, its own style and think-time files and its own session file."""
    def sub(old: str, new: str, s: str) -> str:
        if s.count(old) != 1:
            raise UpdateError(f"config.toml has changed shape: expected exactly one {old!r}")
        return s.replace(old, new)

    text = text.replace("\r\n", "\n")
    text = sub("python = '.venv-maia/Scripts/python.exe'",
               f"python = '{toml_path(maia_python)}'   # frozen copy: the main project's Maia environment (read only)", text)
    text = sub("checkpoint = ''           # empty = models/<model>.pt",
               f"checkpoint = '{toml_path(maia_checkpoint)}'   # frozen copy: the main project's model file (read only)", text)
    text = sub("path = 'data/sample_book.json'   # placeholder until the blended book (milestone 3)",
               "path = 'data/blend_book.json'   # frozen copy: its own copy of the blended book (the repertoires are drawn from it)", text)
    text = sub("state_file = ''                    # empty = %APPDATA%\\moodfish\\session.json (the UCI option SessionFile overrides)",
               f"state_file = '{toml_path(folder / 'session.json')}'   # frozen copy: its own session file", text)
    text = text.rstrip("\n") + (
        "\n\n[style]\nfile = 'data/style.toml'   # frozen copy: its own copy of the measured style weights\n"
        "\n[timing]\nfile = 'data/think_time.json'   # frozen copy: its own copy of the fitted think times\n")
    return text


def parse_known_failures(text: str) -> list[str]:
    """Test ids from a KNOWN-FAILURES block: lines under the header, `tests/x.py::name  # why`, until a blank line."""
    out, inside = [], False
    for line in text.splitlines():
        s = line.strip()
        if s.upper().startswith("KNOWN-FAILURES"):
            inside = True
            continue
        if inside:
            if not s:
                if out:
                    break
                continue
            if s.startswith("#"):
                continue
            out.append(s.split("#", 1)[0].strip().replace("\\", "/"))
    return [o for o in out if o]


def evaluate_junit(xml_text: str, known: list[str]) -> dict:
    """Passed only if every test that failed or errored is on the known list. Also needs at least one test to have run."""
    root = ET.fromstring(xml_text)
    total = failed = skipped = 0
    bad: list[str] = []
    for case in root.iter("testcase"):
        total += 1
        classname, name = case.get("classname", ""), case.get("name", "")
        node = "/".join(classname.split(".")[:-1] + [classname.split(".")[-1] + ".py"]) + "::" + name if classname else name
        if case.find("skipped") is not None:
            skipped += 1
        elif case.find("failure") is not None or case.find("error") is not None:
            failed += 1
            bad.append(node)
    unexpected = [b for b in bad if not any(b == k or b.endswith(k) or k.endswith(b) for k in known)]
    return {"total": total, "failed": failed, "skipped": skipped, "failed_tests": bad, "unexpected": unexpected,
            "passed": total > 0 and not unexpected}


def frozen_txt(info: dict, name: str, folder: Path, built_at: str, known_text: str, maia_python: Path, maia_checkpoint: Path,
               previous: str | None) -> str:
    return (
        f"FROZEN COPY of Moodfish, engine version {name}: git commit {info['commit'][:12]} on {info['branch']} "
        f"({info['subject']}), built {built_at} by tools\\update_engine.py (Addendum V).\n"
        f"Do not edit. The main project is X:\\Moodfish\\project and keeps changing; the next update makes a new folder beside this one.\n"
        f"X:\\Moodfish\\engine\\current.txt names the version the apps use. This one is in use only while it names {folder}.\n"
        f"Rollback: python tools\\update_engine.py --use <name>   (or write the folder into current.txt).\n\n"
        f"What it is: the code of that commit (git archive), its own .venv (Python {sys.version.split()[0]}, chess and pytest from "
        f"X:\\Moodfish\\downloads\\wheels), and its own copies of data\\blend_book.json, style.toml, think_time.json and openings.json.\n"
        f"Only config.toml differs from the commit: absolute Maia paths ({toml_path(maia_python)} and {toml_path(maia_checkpoint)}, "
        f"read only, shared with the main project), the blended book, style and think-time files, and its own session file "
        f"(carried over from {previous or 'nothing: a fresh session file'}).\n"
        f"Presets: config.toml is the default (base 1600); config-blended-beginner.toml and config-blended-strong.toml are the others "
        f"(UCI option ConfigFile).\n"
        f"Engine (UCI): {folder}\\.venv\\Scripts\\moodfish.exe   Review: {folder}\\.venv\\Scripts\\moodfish-review.exe\n\n"
        f"{known_text.rstrip()}\n")


def read_known_failures_source(repo: Path, commit: str) -> str:
    """The commit's own tools/engine_known_failures.txt, so the list is versioned with the code it excuses."""
    try:
        r = subprocess.run([find_git(), "-C", str(repo), "show", f"{commit}:{KNOWN_FAILURES_SOURCE.as_posix()}"],
                           capture_output=True, timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise UpdateError(f"git show did not finish within {GIT_TIMEOUT} s") from None
    if r.returncode != 0:
        return "KNOWN-FAILURES (none)\n"
    return r.stdout.decode("utf-8", "replace").replace("\r\n", "\n")


def extract_commit(repo: Path, commit: str, dest: Path) -> int:
    data = git(repo, "archive", "--format=tar", commit, binary=True)
    n = 0
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        for m in tf.getmembers():
            if m.name.startswith(("/", "..")) or ".." in Path(m.name).parts:
                raise UpdateError(f"unsafe path in the archive: {m.name}")
        tf.extractall(dest, filter="data")
        n = len(tf.getmembers())
    return n


def run(cmd: list[str], cwd: Path | None = None, log: Path | None = None, timeout: float = 1800.0) -> int:
    """Run a command, tee its output into `log`, return the exit code."""
    with open(log, "ab") if log else open(os.devnull, "wb") as fh:
        fh.write(("\n$ " + " ".join(map(str, cmd)) + "\n").encode())
        p = subprocess.run([str(c) for c in cmd], cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return p.returncode


def make_venv(folder: Path, repo: Path, log: Path) -> Path:
    py = folder / ".venv" / "Scripts" / "python.exe"
    base_python = Path(sys.base_prefix) / "python.exe"
    if not WHEELS.is_dir():
        raise UpdateError(f"the wheel folder {WHEELS} is missing (chess and pytest are installed from there, offline)")
    if run([base_python, "-m", "venv", folder / ".venv"], log=log) != 0:
        raise UpdateError(f"could not make the virtual environment (see {log})")
    pip = [py, "-m", "pip", "install", "--no-index", "--find-links", WHEELS, "--disable-pip-version-check", "-q"]
    if run([*pip, "setuptools", "wheel"], log=log) != 0 or run([*pip, "chess==1.11.2", "pytest"], log=log) != 0:
        raise UpdateError(f"could not install chess and pytest from {WHEELS} (see {log})")
    if run([*pip, "--no-build-isolation", "-e", folder], log=log) != 0:
        raise UpdateError(f"could not install moodfish into its environment (see {log})")
    return py


def smoke_test(py: Path, folder: Path, timeout: float = 120.0) -> str:
    """The new engine answers over UCI: handshake, ready, and one move after 1.e4 e5."""
    import queue
    import threading
    exe = folder / ".venv" / "Scripts" / "moodfish.exe"
    p = subprocess.Popen([str(exe)], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    q: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [q.put(line.strip()) for line in p.stdout], daemon=True).start()
    lines: list[str] = []

    def wait_for(prefix: str) -> str:
        end = time.monotonic() + timeout
        while True:
            try:
                line = q.get(timeout=max(0.01, end - time.monotonic()))
            except queue.Empty:
                raise UpdateError(f"the new engine did not answer {prefix!r} over UCI within {timeout:.0f} s:\n" + "\n".join(lines[-8:]))
            lines.append(line)
            if line.startswith(prefix):
                return line

    try:
        for cmd, expect in (("uci", "uciok"), ("isready", "readyok")):
            p.stdin.write(cmd + "\n")
            p.stdin.flush()
            wait_for(expect)
        p.stdin.write("ucinewgame\nposition startpos moves e2e4 e7e5\ngo movetime 300\n")
        p.stdin.flush()
        best = wait_for("bestmove")
        if len(best.split()) < 2 or best.split()[1] == "0000":
            raise UpdateError(f"the new engine answered {best!r} instead of a move")
        p.stdin.write("quit\n")
        p.stdin.flush()
        p.wait(30)
        return best
    finally:
        if p.poll() is None:
            p.kill()


def run_tests(py: Path, folder: Path, log: Path, known: list[str], timeout: float = 1800.0) -> dict:
    xml_path = folder / "test-results.xml"
    code = run([py, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml_path}"], cwd=folder, log=log, timeout=timeout)
    if code not in (0, 1) or not xml_path.exists():
        return {"total": 0, "failed": 0, "skipped": 0, "failed_tests": [], "unexpected": [f"pytest exited with code {code}"],
                "passed": False}
    return evaluate_junit(xml_path.read_text(encoding="utf-8"), known)


def build_version(repo: Path, root: Path, info: dict, today: dt.date, *, maia_python: Path, maia_checkpoint: Path,
                  venv_fn=None, tests_fn=None, smoke_fn=None) -> tuple[Path, dict]:
    """Make the folder, test it, and mark it passed or failed. Returns (folder, test result). Never touches current.txt."""
    venv_fn, tests_fn, smoke_fn = venv_fn or make_venv, tests_fn or run_tests, smoke_fn or smoke_test
    name = version_name(today, info["short"])
    folder = root / name
    if folder.exists():
        raise UpdateError(f"{folder} already exists but is not a finished version; delete it and run the update again")
    root.mkdir(parents=True, exist_ok=True)
    log = root / "logs" / f"{name}.log"
    log.parent.mkdir(exist_ok=True)
    built_at = dt.datetime.now().isoformat(timespec="seconds")
    previous = current_folder(root)
    try:
        folder.mkdir()
        (folder / STATUS_FILE).write_text(json.dumps({"status": "building", "commit": info["commit"], "built_at": built_at}), encoding="utf-8")
        say(f"Making {name} from {info['branch']} {info['short']} ({info['subject']})")
        n = extract_commit(repo, info["commit"], folder)
        say(f"  code: {n} files from the commit")
        for f in DATA_FILES:
            src = repo / "data" / f
            if not src.exists():
                raise UpdateError(f"{src} is missing; the engine needs it (tools\\build_corpus.py, tools\\fit_think_time.py and "
                                  f"tools\\make_openings.py make these)")
            (folder / "data").mkdir(exist_ok=True)
            shutil.copy2(src, folder / "data" / f)
        say(f"  data: {', '.join(DATA_FILES)}")
        cfg_path = folder / "config.toml"
        cfg_path.write_text(version_config(cfg_path.read_text(encoding="utf-8"), folder, maia_python, maia_checkpoint),
                            encoding="utf-8", newline="\n")
        known_text = read_known_failures_source(repo, info["commit"])
        known = parse_known_failures(known_text)
        (folder / "FROZEN.txt").write_text(
            frozen_txt(info, name, folder, built_at, known_text, maia_python, maia_checkpoint,
                       str(previous / "session.json") if previous and (previous / "session.json").exists() else None),
            encoding="utf-8")
        say("  environment: making the .venv (offline, from the wheel folder)")
        py = venv_fn(folder, repo, log)
        say("  tests: running the suite (a few minutes)")
        result = tests_fn(py, folder, log, known)
        say(f"  tests: {result['total'] - result['failed'] - result['skipped']} passed, {result['failed']} failed "
            f"({len(result['failed_tests']) - len(result['unexpected'])} known), {result['skipped']} skipped")
        if result["passed"]:
            say("  smoke test: the engine over UCI")
            result["smoke"] = smoke_fn(py, folder)
    except Exception as exc:
        _mark(folder, info, built_at, "failed", {"error": str(exc)})
        _keep_failed(root, folder)
        raise
    # The tests may have written to the copy's own session file; start it from the one in use (or from nothing).
    session = folder / "session.json"
    if session.exists():
        session.unlink()
    if previous and (previous / "session.json").exists():
        shutil.copy2(previous / "session.json", session)
    status = "passed" if result["passed"] else "failed"
    _mark(folder, info, built_at, status, result)
    if status == "failed":
        _keep_failed(root, folder)
    return folder, result


def _mark(folder: Path, info: dict, built_at: str, status: str, detail: dict) -> None:
    if folder.exists():
        (folder / STATUS_FILE).write_text(json.dumps({"status": status, "commit": info["commit"], "built_at": built_at,
                                                      "detail": detail}, indent=1), encoding="utf-8")


def _keep_failed(root: Path, folder: Path, procs: list[dict] | None = None) -> None:
    """A failed build is kept for a look (as <name>-FAILED), but only the newest one.

    R10: an older failed build is removed only when no running program uses it (as pruning does), and one that
    cannot be removed is left for the next update instead of hiding why this build failed."""
    if not folder.exists():
        return
    olds = sorted(p for p in root.glob("*-FAILED") if p.is_dir())
    if olds and procs is None:
        try:
            procs = list_processes()
        except (OSError, subprocess.SubprocessError, UpdateError) as exc:
            say(f"  kept the older failed builds for now: could not check which programs are running ({exc})")
            olds = []
    for old in olds:
        user = version_in_use_by_process(old, procs or [])
        if user is not None:
            say(f"  kept the older failed build {old.name} for now (process {user.get('pid')} is using it)")
            continue
        try:
            remove_tree(old, root)
        except (OSError, UpdateError) as exc:
            say(f"  could not remove the older failed build {old.name} ({exc}); will try again at the next failed build")
    folder.rename(root / (folder.name + "-FAILED"))


# ---------------------------------------------------------------------------------------------------- lock and logging
class Lock:
    def __init__(self, root: Path):
        self.path = root / "update.lock"

    def __enter__(self):
        """R11: the lock file is created atomically (O_EXCL), so two updates started together cannot both take it."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(3):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                self._check_existing()
                continue
            with os.fdopen(fd, "w") as f:
                f.write(str(os.getpid()))
            return self
        raise UpdateError(f"could not take the update lock {self.path}")

    def _check_existing(self) -> None:
        """Raise if a running update holds the lock; otherwise remove the stale lock so it can be taken."""
        try:
            text = self.path.read_text().strip()
            age = time.time() - self.path.stat().st_mtime
        except FileNotFoundError:
            return   # released meanwhile
        try:
            pid = int(text)
        except ValueError:
            pid = 0
        if pid == os.getpid():
            pass   # our own lock, left by an earlier step of this process
        elif pid and _alive(pid):
            raise UpdateError(f"another update is already running (process {pid}); if it is not, delete {self.path}")
        elif not pid and age < 60:
            raise UpdateError(f"another update is already running (it is just starting); if it is not, delete {self.path}")
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass

    def __exit__(self, *exc):
        try:
            self.path.unlink()
        except OSError:
            pass


def _alive(pid: int) -> bool:
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return code.value == 259   # STILL_ACTIVE


def keep_awake(on: bool) -> None:
    """SetThreadExecutionState: no sleep while this (the main) thread is working; cleared at the end."""
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)


class Tee:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(path, "a", encoding="utf-8")
        self.out = sys.stdout

    def write(self, s):
        self.out.write(s)
        self.f.write(s)
        self.f.flush()

    def flush(self):
        self.out.flush()


# ---------------------------------------------------------------------------------------------------- commands
def cmd_list(root: Path) -> int:
    inuse = current_folder(root)
    say(f"In use (current.txt): {inuse or 'nothing yet'}")
    for d in versions(root):
        st = read_status(d) or {}
        mark = "  <- in use" if inuse and d.resolve() == inuse.resolve() else ""
        say(f"  {d.name}   built {st.get('built_at', '?')}   commit {str(st.get('commit', '?'))[:7]}{mark}")
    if FALLBACK.exists():
        say(f"  {FALLBACK}   (the fallback){'  <- in use' if inuse and inuse.resolve() == FALLBACK.resolve() else ''}")
    return 0


def cmd_use(root: Path, target: str) -> int:
    t = target.strip()
    folder = FALLBACK if t.lower() in ("frozen-35", "fallback") else (Path(t) if (":" in t or "\\" in t) else root / t)
    st = read_status(folder)
    if folder.resolve() != FALLBACK.resolve() and not (st and st.get("status") == "passed"):
        raise UpdateError(f"{folder} is not a finished, tested version (try --list)")
    if not (folder / ".venv" / "Scripts" / "moodfish.exe").exists():
        raise UpdateError(f"{folder} has no engine in it")
    write_current(root, folder)
    say(f"current.txt now names {folder}. Apps pick it up the next time they start.")
    return 0


def cmd_update(args) -> int:
    root, repo = Path(args.root), Path(args.repo)
    info = head_info(repo, args.commit or "HEAD")
    if info["dirty"]:
        say("Note: the working tree has uncommitted changes; they are not in the new version (it is made from the commit).")
    today = dt.date.today()
    name = version_name(today, info["short"])
    existing = root / name
    st = read_status(existing)
    if st and st.get("status") == "passed":
        write_current(root, existing)
        if to_prune(root, KEEP_VERSIONS, protect=(existing,)) or leftover_removals(root):
            say(f"{name} is already built and tested; current.txt names it.")
            with Lock(root):
                procs = cleanup_leftover_removals(root)
                prune_old_versions(root, protect=(existing,), procs=procs)
        else:
            say(f"{name} is already built and tested; current.txt names it. Nothing else to do.")
        return 0
    say(f"Update: {info['branch']} {info['short']} -> {root}")
    wait_until_clear(args.wait_minutes, os.getpid())
    with Lock(root):
        wait_until_clear(0, os.getpid())     # asked again right before the heavy part
        cleanup_leftover_removals(root)
        folder, result = build_version(repo, root, info, today, maia_python=repo / ".venv-maia" / "Scripts" / "python.exe",
                                       maia_checkpoint=repo / "models" / "maia3-23m.pt")
        if not result["passed"]:
            say(f"NOT SWITCHED: {len(result['unexpected'])} test(s) failed that are not on the known list:")
            for t in result["unexpected"][:15]:
                say(f"  {t}")
            say(f"The copy is kept as {folder.name}-FAILED (log: {root / 'logs' / (folder.name + '.log')}). current.txt is unchanged.")
            return 2
        write_current(root, folder)
        say(f"Switched: current.txt now names {folder}")
        say(f"  smoke test: {result.get('smoke')}")
        prune_old_versions(root, protect=(folder,))
    say("Done. Apps pick up the new version the next time they start.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ENGINE_ROOT), help="the engine versions folder")
    ap.add_argument("--repo", default=str(REPO), help="the project checkout to make the version from")
    ap.add_argument("--commit", default="", help="a commit instead of the branch head")
    ap.add_argument("--wait-minutes", type=float, default=120.0, help="how long to wait for Full power or other engine jobs (0 = don't)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--use", metavar="NAME", help="point current.txt at a finished version, or at frozen-35")
    args = ap.parse_args(argv)
    root = Path(args.root)
    sys.stdout = Tee(root / "update.log")
    say(f"--- {dt.datetime.now():%Y-%m-%d %H:%M:%S} ---")
    keep_awake(True)
    try:
        if args.list:
            return cmd_list(root)
        if args.use:
            return cmd_use(root, args.use)
        return cmd_update(args)
    except UpdateError as exc:
        say(f"Update stopped: {exc}")
        return 3
    finally:
        keep_awake(False)


if __name__ == "__main__":
    sys.exit(main())
