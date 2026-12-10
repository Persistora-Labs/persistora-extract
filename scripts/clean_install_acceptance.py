"""Clean-install acceptance: build the wheel, install it in a new virtual environment, and run
the batch acceptance test against the installed app.

    python scripts/clean_install_acceptance.py            # build the UI, the wheel, install, test
    python scripts/clean_install_acceptance.py --skip-web-build --report out/acceptance.json
    python scripts/clean_install_acceptance.py --wheel dist/persistora_extract-0.1.0rc2-py3-none-any.whl

Steps:

1. Build the web UI (``npm ci`` if needed, ``npm run build``) and copy it into the package
   (scripts/bundle_web.py), so the wheel serves it.
2. ``uv build --wheel`` into a fresh directory.
3. Create a virtual environment in a temporary directory (no access to the source tree or the
   developer's environment) and install the wheel with its dependencies from the index.
4. Check the install: the console script runs, the package and its web UI are imported from
   the new environment, not from this checkout.
5. Run ``apps/web/acceptance`` with Playwright; the spec starts and restarts
   ``python -m persistora_extract.cli serve`` from the new environment with an empty data
   directory.

Uses uv when it is on PATH, else pip and venv from ``--python`` (``pip wheel`` builds in an
isolated environment, so the build backend comes from the index too). Needs Node.js and a Playwright browser (``npx playwright install chromium``, or
``PW_CHANNEL=msedge``/``chrome`` for an installed one). Writes a JSON report with --report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "apps" / "web"


def run(cmd: list[str], *, cwd: Path | None = None, env: dict | None = None) -> str:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    done = subprocess.run(
        [str(c) for c in cmd],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    if done.returncode != 0:
        sys.stdout.write(done.stdout[-4000:])
        sys.stderr.write(done.stderr[-4000:])
        raise SystemExit(f"failed ({done.returncode}): {' '.join(str(c) for c in cmd)}")
    return done.stdout


def tool(name: str, required: bool = True) -> str | None:
    found = shutil.which(name) or shutil.which(f"{name}.cmd") or shutil.which(f"{name}.exe")
    if not found and required:
        raise SystemExit(f"{name} not found on PATH")
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-web-build", action="store_true", help="use the existing apps/web/out")
    ap.add_argument("--keep", action="store_true", help="keep the temporary environment")
    ap.add_argument("--report", type=Path, default=None, help="write a JSON summary here")
    ap.add_argument("--python", default=sys.executable, help="interpreter for the new environment")
    ap.add_argument(
        "--wheel",
        type=Path,
        default=None,
        help="test this wheel (e.g. the release workflow's artifact) instead of building one",
    )
    args = ap.parse_args()

    started = time.monotonic()
    npm, npx, uv = tool("npm"), tool("npx"), tool("uv", required=False)
    report: dict = {
        "platform": platform.platform(),
        "python": None,
        "steps": {},
        "installer": uv and "uv" or "pip",
    }

    t = time.monotonic()
    if args.wheel:
        args.skip_web_build = True  # the wheel already carries its UI
    if not args.skip_web_build:
        if not (WEB / "node_modules").is_dir():
            run([npm, "ci", "--no-audit", "--no-fund"], cwd=WEB)
        run([npm, "run", "build"], cwd=WEB, env={**os.environ, "NEXT_TELEMETRY_DISABLED": "1"})
    bundle = ROOT / "src" / "persistora_extract" / "web"
    had_bundle = bundle.is_dir()
    if not args.wheel:
        run([sys.executable, ROOT / "scripts" / "bundle_web.py"])
    report["steps"]["web_s"] = round(time.monotonic() - t, 1)

    work = Path(tempfile.mkdtemp(prefix="persistora-clean-install-"))
    try:
        t = time.monotonic()
        dist = work / "dist"
        try:
            if args.wheel:
                dist.mkdir()
                shutil.copy2(args.wheel, dist / args.wheel.name)
            elif uv:
                run([uv, "build", "--wheel", "--out-dir", dist], cwd=ROOT)
            else:
                run([args.python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", dist, "."], cwd=ROOT)
        finally:
            # The copy is only for the wheel: left in the source tree, it would change what a
            # development server and the test suite serve at "/".
            if not had_bundle:
                shutil.rmtree(bundle, ignore_errors=True)
        [wheel] = sorted(dist.glob("persistora_extract-*.whl"))
        report["wheel"] = {
            "name": wheel.name,
            "bytes": wheel.stat().st_size,
            "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
            "given": bool(args.wheel),
        }
        report["steps"]["build_s"] = round(time.monotonic() - t, 1)

        t = time.monotonic()
        venv = work / "venv"
        if uv:
            run([uv, "venv", "--python", args.python, "--no-project", venv], cwd=work)
        else:
            run([args.python, "-m", "venv", venv], cwd=work)
        py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        cli = venv / ("Scripts/persistora-extract.exe" if os.name == "nt" else "bin/persistora-extract")
        clean_env = {
            k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV", "PYTHONHOME")
        }
        if uv:
            run([uv, "pip", "install", "--python", py, wheel], cwd=work, env=clean_env)
        else:
            run([py, "-m", "pip", "install", "--quiet", wheel], cwd=work, env=clean_env)
        report["steps"]["install_s"] = round(time.monotonic() - t, 1)

        version = run([cli, "version"], cwd=work, env=clean_env).strip()
        where = run(
            [
                py,
                "-c",
                "import pathlib, sys, persistora_extract as p; d = pathlib.Path(p.__file__).parent; "
                "print(sys.version.split()[0]); print(d); print((d / 'web' / 'index.html').is_file())",
            ],
            cwd=work,
            env=clean_env,
        ).split("\n")
        report["python"], package_dir, has_web = where[0], Path(where[1]), where[2] == "True"
        if venv.resolve() not in package_dir.resolve().parents:
            raise SystemExit(f"persistora_extract was imported from {package_dir}, not the new environment")
        if not has_web:
            raise SystemExit("the installed package has no web UI (scripts/bundle_web.py did not run?)")
        report["version"] = version
        print(f"installed persistora-extract {version} in {venv} (UI bundled)")

        t = time.monotonic()
        env = {**clean_env, "PERSISTORA_PYTHON": str(py)}
        proc = subprocess.run(
            [npx, "playwright", "test", "-c", "playwright.acceptance.config.ts"], cwd=WEB, env=env
        )
        report["steps"]["acceptance_s"] = round(time.monotonic() - t, 1)
        report["acceptance"] = "passed" if proc.returncode == 0 else "failed"
        report["total_s"] = round(time.monotonic() - started, 1)
        print(json.dumps(report, indent=2))
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return proc.returncode
    finally:
        if args.keep:
            print(f"kept {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
