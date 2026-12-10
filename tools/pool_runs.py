"""Thin CLI wrapper for moodfish.report.pool (Addendum W2)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from moodfish.report.pool import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
