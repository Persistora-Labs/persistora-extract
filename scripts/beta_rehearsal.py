"""Rehearse the hosted beta's operations on this machine, with fictional invoices only.

    python scripts/beta_rehearsal.py upgrade   # data made by the last release, opened by this version
    python scripts/beta_rehearsal.py restart   # the server killed mid-batch; jobs finish after a restart
    python scripts/beta_rehearsal.py restore   # backup -> encrypted off-host copy -> fresh instance
    python scripts/beta_rehearsal.py load      # one large batch of generated invoices, timed
    python scripts/beta_rehearsal.py all
    python scripts/beta_rehearsal.py upgrade --release 47c90dd   # from the Phase 2 build (staff)
    python scripts/beta_rehearsal.py all --results evidence.json  # measured times as JSON

Every step runs real server processes (``persistora-extract serve``) on temporary data
directories, with authentication on, as on a hosted server. Without Docker:
- upgrade: the release (default v0.1.0-beta.1, from ``git archive``) runs from its own source tree
  with this repository's virtual environment; then this version opens the same data. A release
  with staff accounts (Phase 2) also gets a signed-in approval and export before the upgrade:
  afterwards that account is an approver for every client and the export downloads unchanged.
- restart: the server process is killed (no clean shutdown) while jobs are queued and running.
- restore: the data directory is archived while the server is stopped (as backup.sh does),
  counted with opscheck.py verify, encrypted and copied with the real offsite.sh to a stand-in
  off-host directory, the local archive is deleted, and the copy is decrypted with a private key
  the server never had, checked and started as a new instance. A throwaway GnuPG key is used.
- load: ``--files`` generated one-page invoices (four layouts, ten suppliers; about 2% cut-off
  PDFs that must fail on their own) in one batch, with the default two worker threads. Measures
  upload, queue and processing time, status-page latency under load, server memory, approval of
  every invoice and one export of all of them.

Restart and restore print the measured recovery time; ``--results`` writes every measurement.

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
HEAD = "0007"  # this version's newest migration
FAILURES: list[str] = []
RESULTS: dict[str, Any] = {}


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

    def start(self, timeout: float = 240) -> float:
        """Start and wait for ``/ready``; the seconds that took."""
        t0 = time.monotonic()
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
                    return time.monotonic() - t0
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


def staff_session(server: Server, email: str, name: str, role: str = "approver") -> str:
    args = ["staff", "invite", "--tenant", "firm-a", "--email", email, "--name", name]
    if server.source is None:  # this version: every account has a role
        args += ["--role", role]
    link = server.cli(*args).strip()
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
    has_staff = (src / "src" / "persistora_extract" / "staff.py").exists()
    key = "pex_rehearsal_" + secrets.token_hex(16)
    data = work / "upgrade-data"
    old = Server(data, key, source=src / "src")
    old.start()
    lee: dict[str, Any] = {}
    with old.client() as api:
        version = api.get("/v1/settings").json().get("version")
        check("release server runs", version, version)
        bid = upload_batch(api, "Upgrade rehearsal", INVOICES[:4])
        items = wait_batch(api, bid)["items"]
        exts = [i["extraction_id"] for i in items]
        check("release extracted the batch", all(i["state"] != "failed" for i in items), len(items))
        r = approve(api, exts[0], "Dana (typed name)")
        check("release approved one invoice", r.status_code == 200, r.status_code)
        old_csv = api.get(f"/v1/batches/{bid}/export").content
    if has_staff:  # Phase 2: a signed-in account approves and exports before the upgrade
        token = staff_session(old, "lee@firm-a.example.test", "Lee Park")
        with old.client(token) as staff_api:
            r = approve(staff_api, exts[3])
            check("release: a staff account approved one invoice", r.status_code == 200, r.status_code)
            rec = staff_api.post(f"/v1/batches/{bid}/exports", json={"allow_repeat": True}).json()
            lee = {"export": rec["id"], "file": staff_api.get(rec["download_url"]).content}
            lee["history"] = len(staff_api.get(f"/v1/exports?batch_id={bid}").json()["data"])
            check("release: the staff account exported", rec.get("rows", 0) >= 1, rec.get("rows"))
        with old.client() as api:  # the file as it stands with both approvals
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
        check("database migrated to this version's schema", rev == HEAD, rev)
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
                # beta.1 recorded no actor; Phase 2 records the API key that approved
                and (approval["actor"] or {}).get("type") == ("api_key" if has_staff else None),
            )
            check(
                "its export is byte for byte the same",
                api.get(f"/v1/batches/{bid}/export").content == old_csv,
            )
            token = staff_session(new, "dana@firm-a.example.test", "Dana Reyes")
        if has_staff:
            r = sign_in(new, "lee@firm-a.example.test")
            check(
                "a pre-upgrade staff account signs in with its password", r.status_code == 200, r.status_code
            )
            with new.client(r.json()["token"]) as lee_api:
                me = lee_api.get("/v1/auth/me").json()
                check(
                    "existing staff become approvers for every client",
                    me["role"] == "approver" and me["all_clients"] is True,
                    f"{me['role']}, all clients {me['all_clients']}",
                )
                rec = lee_api.get(f"/v1/exports/{lee['export']}").json()
                check(
                    "a pre-upgrade export re-downloads byte for byte",
                    lee_api.get(rec["download_url"]).content == lee["file"],
                )
                check("its record now names the batch's client (none here)", "client_id" in rec)
                approval = lee_api.get(f"/v1/extractions/{exts[3]}/review").json()["approval"]
                check(
                    "a pre-upgrade signed-in approval stays attributed",
                    approval["reviewer"] == "Lee Park" and approval["reviewer_verified"],
                )
                check(
                    "nobody is an owner until the operator names one",
                    lee_api.get("/v1/staff").status_code == 403,
                )
            new.cli("staff", "set-role", "lee@firm-a.example.test", "owner")
            with new.client(sign_in(new, "lee@firm-a.example.test").json()["token"]) as lee_api:
                check(
                    "after staff set-role, the owner opens the team list",
                    lee_api.get("/v1/staff").status_code == 200,
                )
        with new.client(token) as staff_api:
            r = approve(staff_api, exts[1])
            check(
                "staff sign-in works on the upgraded data",
                r.status_code == 200 and r.json()["approval"]["reviewer_verified"],
            )
            r = staff_api.post(f"/v1/batches/{bid}/exports", json={"allow_repeat": True})
            hist = staff_api.get(f"/v1/exports?batch_id={bid}").json()["data"]
            names = [h["exported_by"]["name"] for h in hist]
            check(
                "export history continues after the upgrade",
                r.status_code == 201
                and names[:2] == ["Dana Reyes", "API key of firm-a"]
                and len(names) == 2 + lee.get("history", 0),
                names,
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
    ready = server.start()
    with server.client() as api:
        b = wait_batch(api, bid, timeout=900)
        done = time.monotonic() - t0
        states = [i["state"] for i in b["items"]]
        RESULTS["restart"] = {
            "files": len(files),
            "queued_or_running_at_kill": c["processing"],
            "worker_threads": 1,
            "seconds_to_ready": round(ready, 1),
            "seconds_to_batch_done": round(done, 1),
        }
        check("serving again after the kill", True, f"ready {ready:.1f}s after restart")
        check(
            "every job finished after the restart",
            b["counts"]["processing"] == 0 and b["counts"]["failed"] == 0,
            f"{len(states)} files, {b['counts']}, {done:.0f}s after restart",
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
    token = staff_session(live, email, "Dana Reyes", role="owner")
    with live.client(token) as api:
        client = api.post("/v1/clients", json={"name": "Juniper Street Bakery"}).json()["id"]
        r = api.post(
            "/v1/staff",
            json={
                "email": "pat@firm-a.example.test",
                "display_name": "Pat Preparer",
                "role": "preparer",
                "client_ids": [client],
            },
        )
        check("live: the owner invited a preparer for one client", r.status_code == 201, r.status_code)
        pat = httpx.post(
            live.url + "/v1/auth/accept-invite",
            json={"token": r.json()["invitation"]["token"], "password": PASSWORD},
        )
        check("live: the preparer set a password", pat.status_code == 200, pat.status_code)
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
        f"revision: {HEAD}\ninventory: {json.dumps(inventory)}\n", newline="\n"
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
        # Recovery time is timed from here: the copy is off-host and the server is gone.
        t0 = time.monotonic()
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
    recovered = time.monotonic() - t0
    RESULTS["restore"] = {
        "archive_bytes": enc.stat().st_size,
        "documents": inventory["counts"].get("documents"),
        "seconds_decrypt_to_ready": round(recovered, 1),
    }
    check("restored instance serving", True, f"{recovered:.1f}s from the off-host copy to ready")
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
        r = sign_in(restored, "pat@firm-a.example.test")
        with restored.client(r.json()["token"]) as pat_api:
            me = pat_api.get("/v1/auth/me").json()
            check(
                "roles and client access survived the restore",
                me["role"] == "preparer" and [c["name"] for c in me["clients"]] == ["Juniper Street Bakery"],
                me["role"],
            )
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


# --- load ------------------------------------------------------------------------------------


def generated_invoices(count: int) -> dict[str, bytes]:
    """``count`` distinct fictional one-page invoices; about one in fifty is a cut-off PDF."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import generate_acceptance_invoices as gen  # noqa: PLC0415 (a script, not a package)

    layouts = list(gen.LAYOUTS)
    rates = {"classic": (0.0825, "Sales Tax (8.25%)"), "band": (0.20, "VAT 20%")}
    rates |= {"client_first": (0.08, "Sales Tax (8%)"), "two_taxes": (0.0, "")}
    files: dict[str, bytes] = {}
    for k in range(count):
        s = gen.SUPPLIERS[k % len(gen.SUPPLIERS)]
        layout = layouts[(k // len(gen.SUPPLIERS)) % len(layouts)]
        number = f"{s.prefix}-{5000 + k}"
        rate, label = rates[layout]
        pdf, _, _ = gen.LAYOUTS[layout](s, number, 1 + k % 27, gen._items(k), rate, label)
        if k % 50 == 49:  # a damaged upload: must fail alone, without holding up the rest
            pdf = pdf[: len(pdf) // 3]
        files[f"{k + 1:03d}_{s.domain}_{number}.pdf"] = pdf
    return files


def pct(values: list[float], q: float) -> float:
    v = sorted(values)
    return round(v[min(len(v) - 1, int(round(q * (len(v) - 1))))], 2) if v else 0.0


def rehearse_load(work: Path, count: int) -> None:
    import psutil  # noqa: PLC0415 (only this step needs it)

    print(f"== load: one batch of {count} generated invoices, two worker threads", flush=True)
    files = generated_invoices(count)
    damaged = sum(1 for n in files if int(n[:3]) % 50 == 0)
    key = "pex_rehearsal_" + secrets.token_hex(16)
    server = Server(work / "load-data", key)
    server.start()
    proc = psutil.Process(server.proc.pid)

    def rss() -> int:
        return sum(p.memory_info().rss for p in [proc, *proc.children(recursive=True)] if p.is_running())

    try:
        with server.client() as api:
            bid = api.post("/v1/batches", json={"name": "Load rehearsal"}).json()["id"]
            uploads: list[float] = []
            t0 = time.monotonic()
            for name, data in files.items():
                u0 = time.monotonic()
                r = api.post(f"/v1/batches/{bid}/files", files={"file": (name, data, "application/pdf")})
                uploads.append(time.monotonic() - u0)
                if r.status_code != 201:
                    check(f"upload {name}", False, r.status_code)
            uploaded = time.monotonic() - t0
            polls: list[float] = []
            peak = rss()
            end = time.monotonic() + 3600
            while True:
                p0 = time.monotonic()
                b = api.get(f"/v1/batches/{bid}").json()
                polls.append(time.monotonic() - p0)
                peak = max(peak, rss())
                if b["counts"]["processing"] == 0 or time.monotonic() > end:
                    break
                time.sleep(1)
            wall = time.monotonic() - t0
            items = b["items"]
            exts = [api.get(f"/v1/extractions/{i['extraction_id']}").json() for i in items]

            def secs(a: str | None, z: str | None) -> float | None:
                if not a or not z:
                    return None
                from datetime import datetime  # noqa: PLC0415

                return (datetime.fromisoformat(z) - datetime.fromisoformat(a)).total_seconds()

            work_s = [x for e in exts if (x := secs(e.get("started_at"), e.get("finished_at"))) is not None]
            wait_s = [x for e in exts if (x := secs(e.get("created_at"), e.get("finished_at"))) is not None]
            failed = [i for i in items if i["state"] in ("failed", "rejected")]
            check("every file finished", b["counts"]["processing"] == 0, b["counts"])
            check(
                "only the damaged files failed",
                len(failed) == damaged,
                f"{len(failed)} failed, {damaged} damaged on purpose",
            )
            ok = [i for i in items if i["state"] not in ("failed", "rejected", "removed")]
            a0 = time.monotonic()
            approvals: list[float] = []
            for i in ok:
                q0 = time.monotonic()
                r = approve(api, i["extraction_id"], "Load Rehearsal")
                approvals.append(time.monotonic() - q0)
                if r.status_code != 200:
                    check(f"approve {i['extraction_id']}", False, r.status_code)
            approved = time.monotonic() - a0
            e0 = time.monotonic()
            r = api.post(f"/v1/batches/{bid}/exports", json={})
            rows = r.json().get("rows") if r.status_code == 201 else None
            body = api.get(r.json()["download_url"]).content if r.status_code == 201 else b""
            exported = time.monotonic() - e0
            check("one export of every approved invoice", rows == len(ok), f"{rows} rows of {len(ok)}")
            check("export file has a header and one line per bill", body.count(b"\n") == len(ok) + 1)
            RESULTS["load"] = {
                "files": count,
                "file_mix": "one-page digital PDFs: 4 layouts x 10 fictional suppliers; "
                f"{damaged} cut-off PDFs",
                "bytes": sum(len(d) for d in files.values()),
                "worker_threads": 2,
                "upload_seconds_total": round(uploaded, 1),
                "upload_seconds_p50_p95_max": [pct(uploads, 0.5), pct(uploads, 0.95), pct(uploads, 1)],
                "processing_seconds_per_file_p50_p95_max": [
                    pct(work_s, 0.5),
                    pct(work_s, 0.95),
                    pct(work_s, 1),
                ],
                "upload_to_result_seconds_p50_p95_max": [pct(wait_s, 0.5), pct(wait_s, 0.95), pct(wait_s, 1)],
                "batch_page_seconds_p50_p95_max_under_load": [
                    pct(polls, 0.5),
                    pct(polls, 0.95),
                    pct(polls, 1),
                ],
                "first_upload_to_all_done_seconds": round(wall, 1),
                "files_per_minute": round(count / wall * 60, 1),
                "failed": len(failed),
                "peak_server_memory_mb": round(peak / 2**20),
                "approve_all_seconds": round(approved, 1),
                "approve_seconds_p95": pct(approvals, 0.95),
                "export_seconds": round(exported, 2),
                "export_rows": rows,
            }
            print(json.dumps(RESULTS["load"], indent=2), flush=True)
            ready = api.get("/ready").json()
            check("server healthy after the load", ready["checks"]["worker"] is True)
    finally:
        server.stop()


def hardware() -> dict[str, Any]:
    import platform  # noqa: PLC0415

    import psutil  # noqa: PLC0415

    return {
        "os": platform.platform(),
        "cpu": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "memory_gb": round(psutil.virtual_memory().total / 2**30, 1),
        "python": platform.python_version(),
        "database": "SQLite (default)",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=["upgrade", "restart", "restore", "load", "all"])
    ap.add_argument("--release", default="v0.1.0-beta.1", help="the release to upgrade from")
    ap.add_argument("--files", type=int, default=200, help="files in the load batch")
    ap.add_argument("--results", type=Path, help="write the measurements here as JSON")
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
        if args.step in ("load", "all"):
            rehearse_load(work, args.files)
    finally:
        if args.results:
            RESULTS.update(hardware=hardware(), failures=FAILURES, step=args.step, release=args.release)
            args.results.write_text(json.dumps(RESULTS, indent=2) + "\n", newline="\n")
        if not args.keep and not FAILURES:
            shutil.rmtree(work, ignore_errors=True)
    print(f"{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}", flush=True)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
