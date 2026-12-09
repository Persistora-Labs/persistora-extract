"""Rehearse the hosted beta's operations on this machine, with fictional invoices only.

    python scripts/beta_rehearsal.py upgrade   # data made by the last release, opened by this version
    python scripts/beta_rehearsal.py restart   # the server killed mid-batch; jobs finish after a restart
    python scripts/beta_rehearsal.py restore   # backup -> encrypted off-host copy -> fresh instance
    python scripts/beta_rehearsal.py all

Every step runs real server processes (``persistora-extract serve``) on temporary data
directories, with authentication on, as on a hosted server. Without Docker:
- upgrade: the release (default v0.1.0-beta.1, from ``git archive``) runs from its own source tree
  with this repository's virtual environment; then this version opens the same data.
- restart: the server process is killed (no clean shutdown) while jobs are queued and running.
- restore: the data directory is archived while the server is stopped (as backup.sh does),
  counted with opscheck.py verify, encrypted and copied with the real offsite.sh to a stand-in
  off-host directory, the local archive is deleted, and the copy is decrypted with a private key
  the server never had, checked and started as a new instance. A throwaway GnuPG key is used.

Prints PASS/FAIL lines with counts and states, never invoice values or keys. Exit 1 on a failure.
Needs bash (Git Bash on Windows), gpg, tar and sha256sum for the restore step.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
SERVER_SCRIPTS = ROOT / "deploy" / "aws-lightsail" / "server"
ACCEPTANCE = ROOT / "tests" / "fixtures" / "acceptance"
INVOICES = sorted(p.name for p in ACCEPTANCE.glob("*.pdf"))
PASSWORD = "fictional rehearsal passphrase"
FAILURES: list[str] = []


def check(name: str, ok: Any, detail: Any = "") -> bool:
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f": {detail}" if detail != "" else ""), flush=True)
    if not ok:
        FAILURES.append(name)
    return bool(ok)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """``persistora-extract serve`` on ``data_dir`` with authentication on (key ``self.key``)."""

    def __init__(self, data_dir: Path, key: str, source: Path | None = None, **env: str):
        self.data_dir, self.key, self.source, self.extra = data_dir, key, source, env
        self.proc: subprocess.Popen[bytes] | None = None
        self.url = ""
        self.starts = 0
        data_dir.mkdir(parents=True, exist_ok=True)

    def env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PERSISTORA_")}
        env.update(
            PERSISTORA_DATA_DIR=str(self.data_dir),
            PERSISTORA_API_KEYS=f"firm-a:{self.key}",
            PERSISTORA_RATE_LIMIT_PER_MINUTE="100000",
            PYTHONIOENCODING="utf-8",
            **self.extra,
        )
        if self.source is not None:  # another version's source tree first on the path
            env["PYTHONPATH"] = str(self.source)
        return env

    def start(self, timeout: float = 240) -> None:
        self.starts += 1
        port = free_port()
        log = self.data_dir.parent / f"{self.data_dir.name}-server-{self.starts}.log"
        with log.open("ab") as out:
            self.proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "persistora_extract.cli",
                    "serve",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=self.data_dir.parent,
                env=self.env(),
                stdout=out,
                stderr=subprocess.STDOUT,
            )
        self.url = f"http://127.0.0.1:{port}"
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                raise SystemExit(f"server exited ({self.proc.returncode}); log {log}")
            try:
                if httpx.get(self.url + "/ready", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        raise SystemExit(f"server not ready after {timeout:.0f}s; log {log}")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(30)

    def kill(self) -> None:
        """No clean shutdown: as a crash or a power loss."""
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(30)

    def client(self, token: str | None = None) -> httpx.Client:
        return httpx.Client(
            base_url=self.url, headers={"Authorization": f"Bearer {token or self.key}"}, timeout=60
        )

    def cli(self, *args: str) -> str:
        r = subprocess.run(
            [sys.executable, "-m", "persistora_extract.cli", *args],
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
            [sys.executable, str(SERVER_SCRIPTS / "opscheck.py"), command],
            env=self.env(),
            capture_output=True,
            text=True,
            timeout=300,
        )
        return json.loads(r.stdout.strip().splitlines()[-1])


def wait_batch(api: httpx.Client, batch_id: str, timeout: float = 600) -> dict[str, Any]:
    end = time.monotonic() + timeout
    while True:
        b = api.get(f"/v1/batches/{batch_id}").json()
        if b["counts"]["processing"] == 0:
            return b
        if time.monotonic() > end:
            raise SystemExit(f"batch still processing after {timeout:.0f}s: {b['counts']}")
        time.sleep(1)


def upload_batch(api: httpx.Client, name: str, files: list[str]) -> str:
    bid = api.post("/v1/batches", json={"name": name}).json()["id"]
    for f in files:
        r = api.post(f"/v1/batches/{bid}/files", files={"file": (f, (ACCEPTANCE / f).read_bytes())})
        assert r.status_code == 201, r.text
    return bid


def approve(api: httpx.Client, extraction_id: str, reviewer: str | None = None) -> httpx.Response:
    body: dict[str, Any] = {"acknowledge_issues": True}
    if reviewer:
        body["reviewer"] = reviewer
    return api.post(f"/v1/extractions/{extraction_id}/review/approve", json=body)


def staff_session(server: Server, email: str, name: str) -> str:
    link = server.cli("staff", "invite", "--tenant", "firm-a", "--email", email, "--name", name).strip()
    token = link.split("#token=", 1)[1]
    r = httpx.post(server.url + "/v1/auth/accept-invite", json={"token": token, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def sign_in(server: Server, email: str) -> httpx.Response:
    return httpx.post(server.url + "/v1/auth/sign-in", json={"email": email, "password": PASSWORD})


# --- upgrade ---------------------------------------------------------------------------------


def rehearse_upgrade(work: Path, release: str) -> None:
    print(f"== upgrade: data made by {release}, opened by this version", flush=True)
    src = work / "release"
    src.mkdir()
    archive = subprocess.run(
        ["git", "archive", "--format=tar", release, "src"], cwd=ROOT, capture_output=True, check=True
    )
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(src, filter="data")
    key = "pex_rehearsal_" + secrets.token_hex(16)
    data = work / "upgrade-data"
    old = Server(data, key, source=src / "src")
    old.start()
    with old.client() as api:
        version = api.get("/v1/settings").json().get("version")
        check("release server runs", version, version)
        bid = upload_batch(api, "Upgrade rehearsal", INVOICES[:3])
        items = wait_batch(api, bid)["items"]
        exts = [i["extraction_id"] for i in items]
        check("release extracted the batch", all(i["state"] != "failed" for i in items), len(items))
        r = approve(api, exts[0], "Dana (typed name)")
        check("release approved one invoice", r.status_code == 200, r.status_code)
        old_csv = api.get(f"/v1/batches/{bid}/export").content
    old.stop()
    before = old.opscheck("verify")["counts"]

    new = Server(data, key)
    new.start()
    try:
        rev = subprocess.run(
            [sys.executable, str(SERVER_SCRIPTS / "opscheck.py"), "revision"],
            env=new.env(),
            capture_output=True,
            text=True,
        ).stdout.strip()
        check("database migrated to this version's schema", rev == "0006", rev)
        after = new.opscheck("verify")
        same = {
            k: (before.get(k), after["counts"].get(k))
            for k in ("documents", "approvals", "review_events", "batches")
        }
        check("verify passes after the upgrade", after["ok"], after["counts"].get("exports"))
        check(
            "documents, approvals, events and batches unchanged", all(a == b for a, b in same.values()), same
        )
        with new.client() as api:
            review = api.get(f"/v1/extractions/{exts[0]}/review").json()
            approval = review["approval"]
            check(
                "an approval made before the upgrade stays readable, as a typed name",
                approval["reviewer"] == "Dana (typed name)"
                and approval["reviewer_verified"] is False
                and approval["actor"] is None,
            )
            check(
                "its export is byte for byte the same",
                api.get(f"/v1/batches/{bid}/export").content == old_csv,
            )
            token = staff_session(new, "dana@firm-a.example.test", "Dana Reyes")
        with new.client(token) as staff_api:
            r = approve(staff_api, exts[1])
            check(
                "staff sign-in works on the upgraded data",
                r.status_code == 200 and r.json()["approval"]["reviewer_verified"],
            )
            r = staff_api.post(f"/v1/batches/{bid}/exports", json={"allow_repeat": True})
            hist = staff_api.get(f"/v1/exports?batch_id={bid}").json()["data"]
            check(
                "export history starts after the upgrade",
                r.status_code == 201
                and [h["exported_by"]["name"] for h in hist] == ["Dana Reyes", "API key of firm-a"],
                [h["exported_by"]["name"] for h in hist],
            )
    finally:
        new.stop()


# --- restart ---------------------------------------------------------------------------------


def rehearse_restart(work: Path) -> None:
    print("== restart: the server is killed while jobs are queued and running", flush=True)
    key = "pex_rehearsal_" + secrets.token_hex(16)
    server = Server(work / "restart-data", key, PERSISTORA_WORKER_THREADS="1")
    server.start()
    files = INVOICES[:8]
    with server.client() as api:
        bid = upload_batch(api, "Restart rehearsal", files)
        end = time.monotonic() + 120
        while time.monotonic() < end:
            c = api.get(f"/v1/batches/{bid}").json()["counts"]
            if c["processing"] and c["processing"] < len(files):  # some done, some still to do
                break
            time.sleep(0.2)
        check("killed mid-batch", 0 < c["processing"] < len(files), c)
    server.kill()
    t0 = time.monotonic()
    server.start()
    with server.client() as api:
        b = wait_batch(api, bid, timeout=900)
        states = [i["state"] for i in b["items"]]
        check(
            "every job finished after the restart",
            b["counts"]["processing"] == 0 and b["counts"]["failed"] == 0,
            f"{len(states)} files, {b['counts']}, {time.monotonic() - t0:.0f}s after restart",
        )
        attempts = [api.get(f"/v1/extractions/{i['extraction_id']}").json()["attempts"] for i in b["items"]]
        check("the interrupted job was retried, not lost", max(attempts) >= 1, f"attempts {sorted(attempts)}")
        ready = api.get("/ready").json()
        check("worker healthy after the restart", ready["checks"]["worker"] is True)
    server.stop()


# --- restore ---------------------------------------------------------------------------------


def find_bash() -> str:
    candidates = [shutil.which("bash"), r"C:\Program Files\Git\bin\bash.exe"]
    for c in candidates:
        if c and Path(c).exists() and "System32" not in c:
            return c
    raise SystemExit("needs bash (Git Bash on Windows)")


def posix(p: Path) -> str:
    s = p.as_posix()
    return f"/{s[0].lower()}{s[2:]}" if sys.platform == "win32" and len(s) > 1 and s[1] == ":" else s


def rehearse_restore(work: Path) -> None:
    print("== restore: backup, encrypted off-host copy, fresh instance", flush=True)
    bash = find_bash()
    key = "pex_rehearsal_" + secrets.token_hex(16)
    live = Server(work / "live-data", key)
    live.start()
    email = "dana@firm-a.example.test"
    token = staff_session(live, email, "Dana Reyes")
    with live.client(token) as api:
        bid = upload_batch(api, "Restore rehearsal", INVOICES[:4])
        exts = [i["extraction_id"] for i in wait_batch(api, bid)["items"]]
        approved = sum(approve(api, e).status_code == 200 for e in exts[:3])
        rec = api.post(f"/v1/batches/{bid}/exports", json={}).json()
        first = api.get(rec["download_url"]).content
        check(
            "live: 3 approvals and one export by a signed-in account",
            approved == 3 and rec["rows"] == 3,
            rec["rows"],
        )
    live.stop()  # a consistent copy: the app is stopped, as backup.sh does

    # backup.sh's archive, checksum and inventory.
    opt = work / "opt"
    backups = opt / "backups"
    backups.mkdir(parents=True)
    name = f"persistora-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-rehearsal.tar.gz"
    archive = backups / name
    with tarfile.open(archive, "w:gz") as tar:
        for p in sorted(live.data_dir.iterdir()):
            tar.add(p, arcname=f"./{p.name}")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (backups / f"{name}.sha256").write_text(f"{digest}  {name}\n", newline="\n")
    inventory = live.opscheck("verify")
    (backups / f"{name}.inventory").write_text(
        f"revision: 0006\ninventory: {json.dumps(inventory)}\n", newline="\n"
    )
    check("backup counted", inventory["ok"], inventory["counts"])

    # The operator's key pair: the server only ever has the public half.
    gnupg = Path(tempfile.mkdtemp(prefix="pg"))
    genv = {**os.environ, "GNUPGHOME": posix(gnupg)}
    try:
        subprocess.run(
            [
                "gpg",
                "--batch",
                "--passphrase",
                "",
                "--quick-gen-key",
                "Rehearsal <backup@example.invalid>",
                "default",
                "default",
                "never",
            ],
            env=genv,
            capture_output=True,
            check=True,
        )
        pub = opt / "backup-recipient.asc"
        pub.write_text(
            subprocess.run(
                ["gpg", "--batch", "--armor", "--export"],
                env=genv,
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )
        offhost = work / "offhost"
        r = subprocess.run(
            [bash, posix(SERVER_SCRIPTS / "offsite.sh"), posix(archive)],
            env={
                **os.environ,
                "PERSISTORA_ROOT": posix(opt),
                "OFFSITE_DEST": posix(offhost),
                "OFFSITE_RECIPIENT_FILE": posix(pub),
            },
            capture_output=True,
            text=True,
        )
        check(
            "offsite.sh encrypted and copied the backup",
            r.returncode == 0,
            (r.stderr or r.stdout).strip().splitlines()[-1:],
        )
        enc = next(offhost.glob("*.gpg"))
        check("the off-host copy is not readable as an archive", not tarfile.is_tarfile(enc))
        archive.unlink()  # the server and its local backups are gone

        # A fresh instance: decrypt with the private key (as restore.sh does), check, extract, start.
        fresh = work / "fresh"
        fresh.mkdir()
        plain = fresh / name
        subprocess.run(
            ["gpg", "--batch", "--quiet", "--output", posix(plain), "--decrypt", posix(enc)],
            env=genv,
            check=True,
            capture_output=True,
        )
    finally:
        subprocess.run(["gpgconf", "--kill", "gpg-agent"], env=genv, capture_output=True)
        shutil.rmtree(gnupg, ignore_errors=True)
    inner = (offhost / f"{name}.sha256").read_text().split()[0]
    check(
        "decrypted archive matches the checksum taken at backup time",
        hashlib.sha256(plain.read_bytes()).hexdigest() == inner,
    )
    restored = Server(fresh / "data", key)
    with tarfile.open(plain) as tar:
        tar.extractall(restored.data_dir, filter="data")
    plain.unlink()
    restored.start()
    try:
        got = restored.opscheck("verify")
        keys = (
            "documents",
            "approvals",
            "review_events",
            "batches",
            "staff_accounts",
            "exports",
            "export_files",
        )
        diff = {
            k: (inventory["counts"].get(k), got["counts"].get(k))
            for k in keys
            if inventory["counts"].get(k) != got["counts"].get(k)
        }
        check(
            "restored instance verifies: files, results, approvals, export files",
            got["ok"],
            got["counts"].get("export_files"),
        )
        check("counts equal the backup's", not diff, diff or {k: got["counts"].get(k) for k in keys})
        r = sign_in(restored, email)
        check("the staff account signs in with the same password", r.status_code == 200, r.status_code)
        with restored.client(r.json()["token"]) as api:
            approvals = [api.get(f"/v1/extractions/{e}/review").json()["approval"] for e in exts[:3]]
            check(
                "approvals survived, attributed to the signed-in account",
                all(a and a["reviewer"] == "Dana Reyes" and a["reviewer_verified"] for a in approvals),
            )
            hist = api.get(f"/v1/exports?batch_id={bid}").json()["data"]
            check(
                "export history survived (who, when, which invoices)",
                len(hist) == 1
                and hist[0]["exported_by"]["name"] == "Dana Reyes"
                and len(hist[0]["items"]) == 3,
            )
            check(
                "the export file downloads byte for byte", api.get(hist[0]["download_url"]).content == first
            )
            # Within minutes of her own export, Dana's repeat is treated as a retry: same record, no new row.
            r = api.post(f"/v1/batches/{bid}/exports", json={})
            check(
                "the same account exporting again within minutes gets the same export back",
                r.status_code == 200 and r.json()["id"] == hist[0]["id"],
                r.status_code,
            )
        with restored.client() as api:
            r = api.post(f"/v1/batches/{bid}/exports", json={})
            check(
                "anyone else exporting the same bills is still warned",
                r.status_code == 409 and r.json()["error"]["code"] == "already_exported",
                r.status_code,
            )
            check(
                "no extra export was recorded",
                len(api.get(f"/v1/exports?batch_id={bid}").json()["data"]) == 1,
            )
    finally:
        restored.stop()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=["upgrade", "restart", "restore", "all"])
    ap.add_argument("--release", default="v0.1.0-beta.1", help="the release to upgrade from")
    ap.add_argument("--keep", action="store_true", help="keep the temporary directory")
    args = ap.parse_args(argv)
    work = Path(tempfile.mkdtemp(prefix="persistora-rehearsal-"))
    print(f"work directory: {work}", flush=True)
    try:
        if args.step in ("upgrade", "all"):
            rehearse_upgrade(work, args.release)
        if args.step in ("restart", "all"):
            rehearse_restart(work)
        if args.step in ("restore", "all"):
            rehearse_restore(work)
    finally:
        if not args.keep and not FAILURES:
            shutil.rmtree(work, ignore_errors=True)
    print(f"{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}", flush=True)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
