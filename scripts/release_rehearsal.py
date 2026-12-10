"""Rehearse a release with the real artifacts: install, upgrade from the supported release, roll back.

    python scripts/release_rehearsal.py --wheel dist/persistora_extract-0.1.0rc1-py3-none-any.whl \
        --python C:/Path/To/python3.12.exe --results release-rehearsal.json

Fictional invoices only, on temporary data directories, with authentication on. Each version runs
from its **own installed wheel** in its own virtual environment, as an operator would run it:

1. The supported release (default ``v0.1.0-beta.1``) is built into a wheel from its tag
   (``git archive`` + ``pip wheel``) unless ``--old-wheel`` gives one, and installed in a new venv.
   The candidate wheel (``--wheel``, e.g. the release workflow's artifact) goes into another.
2. The release makes the data an existing firm has: a client, a batch of invoices, approvals by
   typed name, and an exported CSV, through its API key.
3. Stop; the pre-deploy backup (the data directory archived while stopped, as ``update.sh`` does).
4. The candidate opens the same data: the schema migrates; documents, approvals and the old CSV
   are unchanged; the firm's owner is named with ``staff set-role``, signs in, invites a reviewer,
   and work goes on (an approval and a recorded export).
5. Rollback after the migration, as ``update.sh`` prints it (``restore.sh --live --image
   previous``): stop the candidate, replace the data with the pre-deploy backup, start the
   release again. Timed from the stop to ``/ready``. The release's data is back exactly; work done
   after the upgrade is gone, as the runbook warns.
6. What happens if the release is started on the migrated database without a restore (why
   update.sh does not roll back automatically after a migration).
7. Roll forward again: the candidate migrates the restored data a second time.

Prints PASS/FAIL lines with counts and times, never invoice values or keys. Exit 1 on a failure.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import beta_rehearsal as br  # noqa: E402 (the rehearsal helpers: Server, uploads, checks)
from beta_rehearsal import FAILURES, INVOICES, PASSWORD, check  # noqa: E402

ROOT = br.ROOT
RESULTS: dict[str, Any] = {}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def install(base_python: str, wheel: Path, venv: Path) -> tuple[Path, float]:
    t0 = time.monotonic()
    subprocess.run([base_python, "-m", "venv", str(venv)], check=True, capture_output=True)
    py = venv_python(venv)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV", "PYTHONHOME")}
    r = subprocess.run(
        [str(py), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", str(wheel)],
        capture_output=True,
        text=True,
        env=env,
    )
    if r.returncode != 0:
        raise SystemExit(f"pip install {wheel.name} failed: {r.stderr[-800:]}")
    return py, time.monotonic() - t0


def build_release_wheel(base_python: str, ref: str, work: Path) -> Path:
    src = work / f"src-{ref}"
    src.mkdir()
    archive = subprocess.run(
        ["git", "archive", "--format=tar", ref], cwd=ROOT, capture_output=True, check=True
    )
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(src, filter="data")
    out = work / "old-dist"
    subprocess.run(
        [base_python, "-m", "pip", "wheel", "--no-deps", "--quiet", "--wheel-dir", str(out), str(src)],
        check=True,
        capture_output=True,
    )
    [wheel] = sorted(out.glob("persistora_extract-*.whl"))
    return wheel


class InstalledServer(br.Server):
    """A server, CLI and opscheck run by an installed wheel's interpreter, not this checkout."""

    def __init__(self, data_dir: Path, key: str, python: Path):
        super().__init__(data_dir, key)
        self.python = str(python)

    def env(self) -> dict[str, str]:
        env = super().env()
        env.pop("PYTHONPATH", None)
        env.pop("VIRTUAL_ENV", None)
        return env

    def start(self, timeout: float = 240) -> float:
        real = sys.executable
        sys.executable = self.python  # br.Server.start launches sys.executable -m persistora_extract.cli
        try:
            return super().start(timeout)
        finally:
            sys.executable = real

    def cli(self, *args: str) -> str:
        r = subprocess.run(
            [self.python, "-m", "persistora_extract.cli", *args],
            env=self.env(),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if r.returncode != 0:
            raise SystemExit(f"cli {args[:2]} failed: {r.stderr[-400:]}")
        return r.stdout

    def opscheck(self, command: str) -> dict[str, Any]:
        r = subprocess.run(
            [self.python, str(br.SERVER_SCRIPTS / "opscheck.py"), command],
            env=self.env(),
            capture_output=True,
            text=True,
            timeout=300,
        )
        lines = r.stdout.strip().splitlines()
        return json.loads(lines[-1]) if lines else {"ok": False, "error": r.stderr[-300:]}

    def revision(self) -> str:
        r = subprocess.run(
            [self.python, str(br.SERVER_SCRIPTS / "opscheck.py"), "revision"],
            env=self.env(),
            capture_output=True,
            text=True,
            timeout=120,
        )
        return r.stdout.strip()


def backup(data: Path, dest: Path) -> Path:
    """The pre-deploy backup: the data directory archived while the app is stopped."""
    archive = dest / "persistora-pre-deploy.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for p in sorted(data.iterdir()):
            tar.add(p, arcname=f"./{p.name}")
    return archive


def restore(archive: Path, data: Path) -> None:
    """restore.sh --live: the live data replaced by the backup's."""
    shutil.rmtree(data)
    data.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(data, filter="data")


def rehearse(work: Path, wheel: Path, old_wheel: Path | None, base_python: str, release: str) -> None:
    RESULTS["candidate_wheel"] = {"name": wheel.name, "sha256": sha256(wheel), "bytes": wheel.stat().st_size}
    if old_wheel is None:
        old_wheel = build_release_wheel(base_python, release, work)
    RESULTS["release_wheel"] = {"ref": release, "name": old_wheel.name, "sha256": sha256(old_wheel)}
    print(f"== candidate {wheel.name} sha256 {RESULTS['candidate_wheel']['sha256'][:16]}…", flush=True)
    print(f"== release {release}: {old_wheel.name}", flush=True)

    old_py, t_old = install(base_python, old_wheel, work / "venv-release")
    new_py, t_new = install(base_python, wheel, work / "venv-candidate")
    RESULTS["install_seconds"] = {"release": round(t_old, 1), "candidate": round(t_new, 1)}
    versions = {
        "release": subprocess.run(
            [str(old_py), "-c", "import persistora_extract as p; print(p.__version__)"],
            capture_output=True,
            text=True,
        ).stdout.strip(),
        "candidate": subprocess.run(
            [str(new_py), "-c", "import persistora_extract as p; print(p.__version__)"],
            capture_output=True,
            text=True,
        ).stdout.strip(),
    }
    RESULTS["versions"] = versions
    check("both wheels installed in their own environments", all(versions.values()), versions)

    key = "pex_rehearsal_" + secrets.token_hex(16)
    data = work / "data"
    old = InstalledServer(data, key, old_py)
    new = InstalledServer(data, key, new_py)

    # 2. The firm's data on the supported release.
    old.start()
    with old.client() as api:
        check("release serves", api.get("/v1/settings").json().get("version") == versions["release"])
        client = api.post("/v1/clients", json={"name": "Juniper Street Bakery"}).json()["id"]
        bid = api.post("/v1/batches", json={"name": "November bills", "client_id": client}).json()["id"]
        for f in INVOICES[:5]:
            r = api.post(f"/v1/batches/{bid}/files", files={"file": (f, (br.ACCEPTANCE / f).read_bytes())})
            assert r.status_code == 201, r.text
        items = br.wait_batch(api, bid)["items"]
        exts = [i["extraction_id"] for i in items]
        approved = sum(br.approve(api, e, "Dana (typed name)").status_code == 200 for e in exts[:3])
        old_csv = api.get(f"/v1/batches/{bid}/export").content
        check("release: 5 invoices, 3 approved, a CSV exported", approved == 3, old_csv.count(b"\n"))
    old.stop()
    rev_release = old.revision()
    inventory = old.opscheck("verify")
    check("release data verifies", inventory.get("ok"), inventory.get("counts", {}).get("documents"))

    # 3. Pre-deploy backup.
    backups = work / "backups"
    backups.mkdir()
    archive = backup(data, backups)

    # 4. Upgrade: the candidate on the same data.
    t0 = time.monotonic()
    new.start()
    RESULTS["upgrade_start_to_ready_seconds"] = round(time.monotonic() - t0, 1)
    rev_candidate = new.revision()
    check("migrated to the candidate's schema", rev_candidate == br.HEAD, f"{rev_release} -> {rev_candidate}")
    after = new.opscheck("verify")
    keys = ("documents", "approvals", "review_events", "batches", "clients")
    same = {k: (inventory["counts"].get(k), after["counts"].get(k)) for k in keys}
    check(
        "documents, approvals, events, batches, clients unchanged",
        all(a == b for a, b in same.values()),
        same,
    )
    with new.client() as api:
        check(
            "the release's CSV export is byte for byte the same",
            api.get(f"/v1/batches/{bid}/export").content == old_csv,
        )
        a = api.get(f"/v1/extractions/{exts[0]}/review").json()["approval"]
        check(
            "a pre-upgrade approval reads as a typed name",
            a["reviewer"] == "Dana (typed name)" and not a["reviewer_verified"],
        )
    link = new.cli(
        "staff",
        "invite",
        "--tenant",
        "firm-a",
        "--email",
        "olivia@firm-a.example.test",
        "--name",
        "Olivia Owner",
        "--role",
        "owner",
    ).strip()
    r = httpx.post(
        new.url + "/v1/auth/accept-invite", json={"token": link.split("#token=", 1)[1], "password": PASSWORD}
    )
    check("the firm's owner signs up on the upgraded data", r.status_code == 200, r.status_code)
    with new.client(r.json()["token"]) as owner:
        r = owner.post(
            "/v1/staff",
            json={"email": "ari@firm-a.example.test", "display_name": "Ari Approver", "role": "approver"},
        )
        check("the owner invites a reviewer", r.status_code == 201, r.status_code)
        r = br.approve(owner, exts[3])
        check(
            "work continues: a signed-in approval",
            r.status_code == 200 and r.json()["approval"]["reviewer_verified"],
        )
        r = owner.post(f"/v1/batches/{bid}/exports", json={"allow_repeat": True})
        check("work continues: a recorded export", r.status_code == 201, r.status_code)
        hist = owner.get(f"/v1/exports?batch_id={bid}").json()["data"]
        check("export history has the old and new exports", len(hist) >= 2, len(hist))

    # 5. Rollback after a migration: restore the pre-deploy backup and start the release again.
    t0 = time.monotonic()
    new.stop()
    restore(archive, data)
    ready = old.start()
    rolled = time.monotonic() - t0
    RESULTS["rollback_stop_to_ready_seconds"] = round(rolled, 1)
    RESULTS["rollback_release_start_seconds"] = round(ready, 1)
    check(
        "rolled back to the release", True, f"{rolled:.1f}s from stopping the candidate to the release ready"
    )
    check("database back at the release's revision", old.revision() == rev_release, old.revision())
    with old.client() as api:
        check(
            "the release's CSV is back, byte for byte",
            api.get(f"/v1/batches/{bid}/export").content == old_csv,
        )
        a = api.get(f"/v1/extractions/{exts[3]}/review").json().get("approval")
        check("work done after the upgrade is gone, as the runbook warns", a is None)
    old.stop()
    back = old.opscheck("verify")
    diff = {
        k: (inventory["counts"].get(k), back["counts"].get(k))
        for k in keys
        if inventory["counts"].get(k) != back["counts"].get(k)
    }
    check("counts equal the pre-deploy inventory", back.get("ok") and not diff, diff or "equal")

    # 6. The release on a migrated database, without the restore.
    new.start()
    new.stop()
    try:
        old.start(timeout=60)
        with old.client() as api:
            r = api.get(f"/v1/batches/{bid}/export")
        outcome = f"started; batch export answered {r.status_code}"
        old.stop()
    except SystemExit as e:
        outcome = f"did not start ({str(e).split(';')[0]})"
    RESULTS["release_on_migrated_database"] = outcome
    print(f"INFO the release on the migrated database without a restore: {outcome}", flush=True)

    # 7. Roll forward again from the restored backup.
    restore(archive, data)
    new.start()
    try:
        check("roll forward again: migrates the restored data", new.revision() == br.HEAD, new.revision())
        with new.client() as api:
            check("and serves the same CSV", api.get(f"/v1/batches/{bid}/export").content == old_csv)
    finally:
        new.stop()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--wheel", type=Path, required=True, help="the candidate wheel (the release artifact)")
    ap.add_argument(
        "--old-wheel", type=Path, help="the supported release's wheel (default: built from --release)"
    )
    ap.add_argument("--release", default="v0.1.0-beta.1", help="the supported release's tag")
    ap.add_argument(
        "--python", default=sys.executable, help="a Python with pip and venv, for the new environments"
    )
    ap.add_argument("--results", type=Path, help="write the measurements here as JSON")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)
    work = Path(tempfile.mkdtemp(prefix="persistora-release-"))
    print(f"work directory: {work}", flush=True)
    t0 = time.monotonic()
    try:
        rehearse(
            work, args.wheel.resolve(), args.old_wheel and args.old_wheel.resolve(), args.python, args.release
        )
    finally:
        RESULTS.update(
            total_seconds=round(time.monotonic() - t0, 1),
            failures=FAILURES,
            environment={"os": platform.platform(), "python": args.python, "machine": platform.processor()},
        )
        if args.results:
            args.results.write_text(json.dumps(RESULTS, indent=2) + "\n", newline="\n")
        if not args.keep and not FAILURES:
            shutil.rmtree(work, ignore_errors=True)
    print(f"{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}", flush=True)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
