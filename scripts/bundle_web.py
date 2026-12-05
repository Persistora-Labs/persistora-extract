"""Copy the built web UI into the Python package so release wheels serve it by default.

    cd apps/web && npm ci && npm run build && cd ../..
    python scripts/bundle_web.py
    uv build

The copy (src/persistora_extract/web) is git-ignored. Delete it to go back to API-only.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "apps" / "web" / "out"
DST = ROOT / "src" / "persistora_extract" / "web"


def main() -> None:
    if not (SRC / "index.html").is_file():
        sys.exit(f"{SRC} has no index.html: run 'npm run build' in apps/web first")
    if DST.exists():
        shutil.rmtree(DST)
    shutil.copytree(SRC, DST)
    files = sum(1 for p in DST.rglob("*") if p.is_file())
    print(f"copied {files} files to {DST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
