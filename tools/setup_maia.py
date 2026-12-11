"""Set up the Maia sidecar's own Python environment from the downloaded files (no internet).

    python tools\\setup_maia.py [--downloads X:\\Moodfish\\downloads]

Creates .venv-maia next to the engine, installs PyTorch (CPU) and Maia-3 from the download
folder, and copies the 5M and 23M models into models\\ (both git-ignored).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import venv
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_downloads as fd  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PACKAGES = ["torch==2.15.0+cpu", "huggingface-hub", "numpy", "python-chess", "chess"]
MODELS = ("maia3-5m.pt", "maia3-23m.pt")


def run(cmd: list[str]) -> None:
    print(">", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, timeout=3600)   # PyTorch from local wheels takes minutes, not an hour (R13)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Install the Maia sidecar from the downloaded files.")
    ap.add_argument("--downloads", type=Path, default=fd.default_dest())
    args = ap.parse_args(argv)
    if sys.version_info[:2] != (3, 13):
        ap.error("run this with Python 3.13 (the downloaded packages are for 3.13)")
    wheels = args.downloads / "wheels" / "py313"
    sources = sorted((args.downloads / "maia3").glob("maia3-*.zip"))
    if not wheels.is_dir() or not sources:
        ap.error(f"downloads not found in {args.downloads}; run tools/fetch_downloads.py first")

    env = REPO / ".venv-maia"
    python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not python.exists():
        print(f"creating {env}")
        venv.create(env, with_pip=True)
    install = [str(python), "-m", "pip", "install", "--no-index", "--find-links", str(wheels), "--quiet",
               "--disable-pip-version-check"]
    run(install + PACKAGES)
    run(install + ["--no-deps", str(sources[-1])])

    (REPO / "models").mkdir(exist_ok=True)
    published = {i.path.rsplit("/", 1)[1]: i for i in fd.static_items() if i.path.startswith("maia3/models/")}
    for name in MODELS:
        source, target = args.downloads / "maia3" / "models" / name, REPO / "models" / name
        problem = fd.problem_with(source, published[name]) if source.exists() else "missing"
        if problem:
            ap.error(f"{source}: {problem}")
        if not target.exists() or fd.problem_with(target, published[name]):
            shutil.copyfile(source, target)
        print(f"model ready: models/{name}")
    run([str(python), "-I", "-c", "import torch, maia3, chess; print('torch', torch.__version__, '| python-chess', chess.__version__)"])
    print("Maia is set up.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
