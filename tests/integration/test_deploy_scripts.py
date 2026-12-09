"""deploy/aws-lightsail/server/{update,backup,restore}.sh against a scripted stand-in for docker.

No Docker or server is needed: a fake ``docker`` command keeps the state a deploy changes (which
image ``persistora-extract:deployed`` and ``:previous`` point to, what runs, the database's
migration revision) and fails where a test says so (build, /ready, the sample extraction, a
migration). The scripts' own logic (preflight, previous image, backup before the switch, bounded
checks, rollback only when the database revision is unchanged, recovery message otherwise) runs
for real, with real git and real archives. What the fake cannot show (Docker, Caddy, the app in a
container) is covered by tests/integration/test_opscheck.py and by a deploy on a disposable server.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "deploy" / "aws-lightsail" / "server"
BASH = shutil.which("bash")

# The scripts run on Ubuntu; elsewhere they need GNU tools (Git Bash on Windows has them; macOS
# lacks timeout and sha256sum).
pytestmark = pytest.mark.skipif(
    BASH is None
    or sys.platform == "win32"
    and "System32" in (BASH or "")
    or any(shutil.which(t) is None for t in ("git", "tar", "timeout", "sha256sum")),
    reason="needs bash (not the WSL stub), git, tar, timeout and sha256sum",
)


def bpath(p: Path) -> str:
    """A path as bash sees it: Git Bash's tar takes 'C:/...' for a remote host, so /c/... there."""
    posix = p.as_posix()
    if sys.platform == "win32" and len(posix) > 1 and posix[1] == ":":
        return f"/{posix[0].lower()}{posix[2:]}"
    return posix


FAKE_DOCKER = r"""#!/usr/bin/env bash
# Stand-in for docker: state in $FAKE, every call logged to $FAKE/calls.log.
set -u
S="$FAKE"
echo "$*" >> "$S/calls.log"
get() { cat "$S/$1" 2>/dev/null || true; }
put() { printf '%s' "$2" > "$S/$1"; }
cfg() { [ "$(get "cfg_$1")" = 1 ]; }
tagfile() { echo "tag_$(printf '%s' "$1" | tr ':/' '__')"; }
volume_of() { for a in "$@"; do case "$a" in *:/backup*) echo "${a%%:/backup*}";; esac; done; }
up() {
  put running "$(get "$(tagfile persistora-extract:deployed)")"
  if [ "$(get running)" = img-new ] && cfg new_migrates; then put db_rev 0006_next; fi
}
new_running() { [ "$(get running)" = img-new ]; }

if [ "$1" = compose ]; then
  shift
  sub="$1"; shift
  args="$*"
  case "$sub" in
    ps) [ -n "$(get running)" ] && echo cid-persistora; exit 0 ;;
    build) cfg build_fails && { echo "build error" >&2; exit 1; }
           put "$(tagfile persistora-extract:deployed)" img-new; exit 0 ;;
    stop) put running ""; exit 0 ;;
    start) put running "$(get "$(tagfile persistora-extract:deployed)")"; exit 0 ;;
    up) up; exit 0 ;;
    logs) echo "app log line"; exit 0 ;;
    run)
      cat > /dev/null
      case "$args" in
        *revision*) get db_rev; echo; exit 0 ;;
        *verify*) echo '{"ok": true, "check": "verify", "counts": {"documents": 3, "approvals": 2, "review_events": 5, "clients": 1, "batches": 1, "extractions": {"succeeded": 3}}}'; exit 0 ;;
      esac ;;
    exec)
      case "$args" in
        *" - smoke"*)
          cat > /dev/null
          if new_running && ! cfg new_smoke; then echo '{"ok": false, "failed": "job"}'; exit 1; fi
          echo '{"ok": true, "check": "smoke"}'; exit 0 ;;
        *" - verify"*)
          cat > /dev/null
          echo '{"ok": true, "check": "verify", "counts": {"documents": 3, "approvals": 2, "review_events": 5, "clients": 1, "batches": 1, "extractions": {"succeeded": 3}}}'; exit 0 ;;
        *" - status"*)
          cat > /dev/null
          if cfg queue_stalled; then
            echo '{"ok": false, "check": "status", "queued": 4, "running": 0, "oldest_queued_seconds": 2000, "running_without_heartbeat": 0, "data_free_mb": 9000, "data_free_percent": 50.0, "problems": ["oldest queued job waits 2000s (> 900s): the worker may be stalled"]}'; exit 1
          fi
          echo '{"ok": true, "check": "status", "queued": 0, "running": 0, "oldest_queued_seconds": 0, "running_without_heartbeat": 0, "data_free_mb": 9000, "data_free_percent": 50.0, "problems": []}'; exit 0 ;;
        *)
          [ -z "$(get running)" ] && exit 1
          if new_running && ! cfg new_ready; then echo '{"status": "not_ready"}'; exit 1; fi
          echo '{"status": "ready"}'; exit 0 ;;
      esac ;;
  esac
  echo "fake docker: unhandled compose $sub $args" >&2; exit 99
fi

case "$1" in
  image)
    if [ "$2" = inspect ]; then
      img="${*: -1}"; id="$(get "$(tagfile "$img")")"
      [ -n "$id" ] || exit 1
      [ "$3" = -f ] && echo "$id"; exit 0
    fi
    [ "$2" = prune ] && exit 0 ;;
  tag) put "$(tagfile "$3")" "$(get "$(tagfile "$2")")"; exit 0 ;;
  run)
    case "$*" in
      *"tar -czf"*)
        dir="$(volume_of "$@")"; all="$*"; name="${all##*/backup/}"; name="${name%% *}"
        mkdir -p "$S/volume" && echo data > "$S/volume/persistora.db"
        tar -czf "$dir/$name" -C "$S/volume" . ; exit 0 ;;
      *"-d --name"*) put test_running 1; exit 0 ;;
      *"tar -xzf"*) exit 0 ;;
    esac ;;
  exec) [ "$(get test_running)" = 1 ] || exit 1
        case "$*" in *" - verify"*) cat > /dev/null; echo '{"ok": true, "check": "verify", "counts": {"documents": 3, "approvals": 2, "review_events": 5, "clients": 1, "batches": 1, "extractions": {"succeeded": 3}}}';; esac
        exit 0 ;;
  volume) exit 0 ;;
  rm) put test_running 0; exit 0 ;;
  logs) echo "test log"; exit 0 ;;
esac
echo "fake docker: unhandled $*" >&2; exit 99
"""


def sh(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=120)


@pytest.fixture
def server(tmp_path):
    """A /opt/persistora look-alike running v1, with v2 tagged in its origin repository."""
    origin = tmp_path / "origin"
    origin.mkdir()
    git = ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-c", "commit.gpgsign=false"]
    sh(["git", "init", "-q", "-b", "main"], origin)
    for tag in ("v1", "v2"):
        dest = origin / "deploy" / "aws-lightsail" / "server"
        dest.mkdir(parents=True, exist_ok=True)
        for f in (
            "update.sh",
            "backup.sh",
            "restore.sh",
            "opscheck.py",
            "offsite.sh",
            "healthcheck.sh",
            "daily-backup.sh",
        ):
            shutil.copy(SERVER / f, dest / f)
        (origin / "VERSION").write_text(tag)
        sh(["git", "add", "-A"], origin)
        sh([*git, "commit", "-q", "-m", tag], origin)
        sh(["git", "tag", tag], origin)
    root = tmp_path / "opt"
    root.mkdir()
    (root / "repo-url").write_text(origin.as_posix())
    sh(["git", "clone", "-q", origin.as_posix(), "src"], root)
    sh(["git", "-C", "src", "checkout", "-q", "v1"], root)
    shutil.copy(SERVER / "update.sh", root / "update.sh")

    fake = tmp_path / "fake"
    fake.mkdir()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "docker").write_text(FAKE_DOCKER, newline="\n")
    (bindir / "docker").chmod(0o755)
    (bindir / "python3").write_text(
        f'#!/usr/bin/env bash\nexec "{Path(sys.executable).as_posix()}" "$@"\n', newline="\n"
    )
    (bindir / "python3").chmod(0o755)
    state = {
        "tag_persistora-extract_deployed": "img-old",
        "running": "img-old",
        "db_rev": "0005_review_event_kind",
    }
    for k, v in state.items():
        (fake / k).write_text(v)
    env = {
        **os.environ,
        "PATH": f"{bindir.as_posix()}{os.pathsep}{os.environ['PATH']}",
        "FAKE": bpath(fake),
        "PERSISTORA_ROOT": bpath(root),
        "DOCKER": "docker",
        "READY_TIMEOUT": "2",
        "READY_POLL": "0.2",
        "MIN_FREE_MB": "1",
    }

    def configure(**flags: bool) -> None:
        for k, v in flags.items():
            (fake / f"cfg_{k}").write_text("1" if v else "0")

    def run(ref: str = "v2") -> subprocess.CompletedProcess:
        return sh([BASH, bpath(root / "update.sh"), ref], root, env)

    def state_of(name: str) -> str:
        p = fake / name
        return p.read_text() if p.exists() else ""

    return {"root": root, "fake": fake, "env": env, "run": run, "configure": configure, "state": state_of}


def head(root: Path) -> str:
    return sh(["git", "-C", "src", "show", "HEAD:VERSION"], root).stdout


def test_success_needs_ready_and_the_sample_extraction(server):
    server["configure"](new_ready=True, new_smoke=True)
    r = server["run"]()
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Deployed v2" in r.stdout and "the sample extraction passed" in r.stdout
    assert server["state"]("running") == "img-new"
    assert server["state"]("tag_persistora-extract_previous") == "img-old"  # kept for a rollback
    backups = list((server["root"] / "backups").glob("persistora-*-pre-v2.tar.gz"))
    assert len(backups) == 1 and Path(f"{backups[0]}.sha256").exists()
    inventory = Path(f"{backups[0]}.inventory").read_text()
    assert "revision: 0005_review_event_kind" in inventory and '"documents": 3' in inventory
    calls = (server["fake"] / "calls.log").read_text()
    # The backup is taken with the app stopped, before the new version starts.
    assert (
        calls.index("compose stop persistora")
        < calls.index("tar -czf")
        < calls.index("compose up -d --remove-orphans")
    )
    assert head(server["root"]) == "v2"
    assert (server["root"] / "deploy-history").read_text().strip().endswith("ok")


def test_failed_readiness_without_a_migration_rolls_back(server):
    server["configure"](new_ready=False, new_smoke=True, new_migrates=False)
    r = server["run"]()
    out = r.stdout + r.stderr
    assert r.returncode == 1, out
    assert "/ready did not answer 200 within 2s" in out
    assert "database revision unchanged (0005_review_event_kind): rolling back" in out
    assert "Rolled back to" in out and "answers /ready" in out
    assert server["state"]("running") == "img-old"
    assert server["state"]("tag_persistora-extract_deployed") == "img-old"
    assert head(server["root"]) == "v1"  # the source matches what runs
    assert "app log line" in out  # the app's last log lines, for the cause


def test_failed_sample_extraction_after_a_migration_stops_with_a_recovery_message(server):
    server["configure"](new_ready=True, new_smoke=False, new_migrates=True)
    r = server["run"]()
    out = r.stdout + r.stderr
    assert r.returncode == 2, out
    assert "the sample extraction failed" in out
    assert "NOT ROLLED BACK" in out and "0005_review_event_kind -> 0006_next" in out
    assert "restore.sh" in out and "--live --yes-replace-live-data --image persistora-extract:previous" in out
    assert server["state"]("running") == ""  # stopped: nothing more is written to the migrated data
    assert server["state"]("tag_persistora-extract_deployed") == "img-new"  # not swapped back blindly
    backup = next((server["root"] / "backups").glob("*.tar.gz"))
    assert str(backup.name) in out or bpath(backup) in out


def test_a_failed_build_changes_nothing(server):
    server["configure"](build_fails=True)
    r = server["run"]()
    assert r.returncode == 1 and "image build failed. The running version is unchanged." in r.stdout
    assert server["state"]("running") == "img-old"
    assert not (server["root"] / "backups").exists()
    assert head(server["root"]) == "v1"


def test_preflight_refuses_low_disk_and_unknown_refs(server):
    env = {**server["env"], "MIN_FREE_MB": str(10**12)}
    r = sh([BASH, bpath(server["root"] / "update.sh"), "v2"], server["root"], env)
    assert r.returncode == 1 and "MB free" in r.stdout and "Nothing was changed" in r.stdout
    r = server["run"]("v9")
    assert r.returncode == 1 and "unknown ref 'v9'" in r.stdout
    assert server["state"]("running") == "img-old"


def test_restore_into_a_test_instance_checks_the_counts(server):
    server["configure"](new_ready=True, new_smoke=True)
    assert server["run"]().returncode == 0
    backup = next((server["root"] / "backups").glob("*.tar.gz"))
    restore = server["root"] / "src" / "deploy" / "aws-lightsail" / "server" / "restore.sh"
    r = sh([BASH, bpath(restore), bpath(backup)], server["root"], server["env"])
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert "checksum ok" in out and "counts equal the backup's" in out and "restore test passed" in out
    calls = (server["fake"] / "calls.log").read_text()
    assert "--network none" in calls and "rm -f persistora-restore-test-" in calls  # disposable, isolated
    # Live restore needs the explicit confirmation, and changes nothing without it.
    r = sh([BASH, bpath(restore), bpath(backup), "--live"], server["root"], server["env"])
    assert r.returncode != 0 and "--yes-replace-live-data" in r.stdout
    assert server["state"]("running") == "img-new"
    # A damaged archive is refused before anything starts.
    backup.write_bytes(backup.read_bytes() + b"x")
    r = sh([BASH, bpath(restore), bpath(backup)], server["root"], server["env"])
    assert r.returncode != 0 and "checksum does not match" in (r.stdout + r.stderr)


def test_scripts_never_read_the_api_key():
    """Backups and logs carry counts only (opscheck.py, checked on real data in test_opscheck.py);
    the scripts themselves never read .env, where the API key is."""
    for f in (
        "update.sh",
        "backup.sh",
        "restore.sh",
        "offsite.sh",
        "healthcheck.sh",
        "daily-backup.sh",
        "install-ops.sh",
    ):
        text = (SERVER / f).read_text()
        assert "/.env" not in text and "PERSISTORA_API_KEYS" not in text


GPG = shutil.which("gpg")


@pytest.fixture
def keypair(tmp_path):
    """A throwaway GnuPG key (the operator's): its keyring, and its public key as a file. The
    keyring lives in a short path: gpg-agent's socket path must stay under 108 characters."""
    import tempfile

    home = Path(tempfile.mkdtemp(prefix="pg"))
    home.chmod(0o700)
    env = {**os.environ, "GNUPGHOME": bpath(home)}
    gen = [
        "gpg",
        "--batch",
        "--passphrase",
        "",
        "--quick-gen-key",
        "Backup test <backup@example.invalid>",
        "default",
        "default",
        "never",
    ]
    r = sh(gen, tmp_path, env)
    assert r.returncode == 0, r.stderr
    pub = tmp_path / "backup-recipient.asc"
    pub.write_text(
        sh(["gpg", "--batch", "--armor", "--export", "backup@example.invalid"], tmp_path, env).stdout
    )
    yield home, pub
    sh(["gpgconf", "--kill", "gpg-agent"], tmp_path, env)
    shutil.rmtree(home, ignore_errors=True)


@pytest.mark.skipif(GPG is None, reason="needs gpg")
def test_encrypted_off_host_copy_restores_only_with_the_private_key(server, tmp_path, keypair):
    server["configure"](new_ready=True, new_smoke=True)
    assert server["run"]().returncode == 0
    home, pub = keypair
    offhost = tmp_path / "offhost"
    scripts = server["root"] / "src" / "deploy" / "aws-lightsail" / "server"
    env = {**server["env"], "OFFSITE_DEST": bpath(offhost), "OFFSITE_RECIPIENT_FILE": bpath(pub)}
    r = sh([BASH, bpath(scripts / "offsite.sh"), "--latest"], server["root"], env)
    assert r.returncode == 0, r.stdout + r.stderr
    enc = next(offhost.glob("*.tar.gz.gpg"))
    names = sorted(p.name for p in offhost.iterdir())
    plain = enc.name.removesuffix(".gpg")
    assert names == sorted([enc.name, f"{enc.name}.sha256", f"{plain}.sha256", f"{plain}.inventory"])
    assert b"persistora.db" not in enc.read_bytes()  # encrypted, not just copied
    assert (server["root"] / "backups" / "last-offsite").read_text().split()[1] == enc.name

    # Restoring needs the private key: without it, nothing starts.
    import tempfile

    empty = Path(tempfile.mkdtemp(prefix="pe"))
    r = sh(
        [BASH, bpath(scripts / "restore.sh"), bpath(enc)],
        server["root"],
        {**server["env"], "GNUPGHOME": bpath(empty)},
    )
    assert r.returncode != 0 and "cannot decrypt" in r.stdout
    sh(["gpgconf", "--kill", "gpg-agent"], tmp_path, {**os.environ, "GNUPGHOME": bpath(empty)})
    shutil.rmtree(empty, ignore_errors=True)
    # With it: decrypted, the inner checksum checked, restored into a test instance and verified.
    r = sh(
        [BASH, bpath(scripts / "restore.sh"), bpath(enc)],
        server["root"],
        {**server["env"], "GNUPGHOME": bpath(home)},
    )
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert "decrypted" in out and "checksum ok" in out and "restore test passed" in out
    # A damaged copy is refused before decryption.
    enc.write_bytes(enc.read_bytes()[:-1] + b"x")
    r = sh(
        [BASH, bpath(scripts / "restore.sh"), bpath(enc)],
        server["root"],
        {**server["env"], "GNUPGHOME": bpath(home)},
    )
    assert r.returncode != 0 and "encrypted copy is damaged" in r.stdout


def _health(server, **env) -> tuple[int, dict]:
    import json

    scripts = server["root"] / "src" / "deploy" / "aws-lightsail" / "server"
    r = sh([BASH, bpath(scripts / "healthcheck.sh")], server["root"], {**server["env"], **env})
    return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])


def test_healthcheck_reports_worker_queue_disk_and_backup_age(server, tmp_path):
    server["configure"](new_ready=True, new_smoke=True)
    assert server["run"]().returncode == 0  # makes a pre-deploy backup
    code, out = _health(server, OFFSITE_REQUIRED="0")
    assert code == 0 and out["ok"] and out["ready"] == "ready" and out["backup_age_hours"] < 1, out
    assert out["queued"] == 0 and out["data_free_mb"] == 9000

    # The off-host copy is required unless switched off.
    code, out = _health(server)
    assert code == 1 and "no encrypted off-host copy yet (offsite.sh)" in out["problems"]
    (server["root"] / "backups" / "last-offsite").write_text("2020-01-01T00:00:00Z old.gpg\n")
    code, out = _health(server)
    assert code == 1 and any("last off-host copy is" in p for p in out["problems"])

    # An old backup, a stalled queue and a stopped app are each reported.
    for f in (server["root"] / "backups").glob("persistora-*.tar.gz"):
        os.utime(f, (0, 0))
    server["configure"](queue_stalled=True)
    code, out = _health(server, OFFSITE_REQUIRED="0")
    assert code == 1
    assert any(p.startswith("newest backup is") for p in out["problems"])
    assert any("worker may be stalled" in p for p in out["problems"])
    (server["fake"] / "running").write_text("")
    code, out = _health(server, OFFSITE_REQUIRED="0")
    assert "the app did not answer /ready" in out["problems"]


def test_install_ops_writes_the_timers(server, tmp_path):
    units = tmp_path / "systemd"
    units.mkdir()
    scripts = server["root"] / "src" / "deploy" / "aws-lightsail" / "server"
    r = sh(
        [BASH, bpath(SERVER / "install-ops.sh")],
        server["root"],
        {**server["env"], "SYSTEMD_DIR": bpath(units)},
    )
    assert r.returncode == 0, r.stdout + r.stderr
    names = sorted(p.name for p in units.iterdir())
    assert names == [
        "persistora-backup.service",
        "persistora-backup.timer",
        "persistora-health.service",
        "persistora-health.timer",
    ]
    assert "daily-backup.sh" in (units / "persistora-backup.service").read_text()
    assert "OnUnitActiveSec=5min" in (units / "persistora-health.timer").read_text()
    assert (server["root"] / "ops.env").exists() and scripts.exists()
