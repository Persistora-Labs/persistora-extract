"""Command-line interface: ``persistora-extract``.

Runs the same pipeline as the API, locally and in-process (no server needed).
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import typer

from . import __version__
from .config import Settings, get_settings
from .errors import PersistoraError

if TYPE_CHECKING:
    from sqlalchemy.orm import sessionmaker

app = typer.Typer(
    name="persistora-extract",
    help="Privacy-first document extraction: any document to validated structured data.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
)
templates_app = typer.Typer(help="List and inspect built-in templates.", no_args_is_help=True)
keys_app = typer.Typer(help="Manage API keys for server deployments.", no_args_is_help=True)
db_app = typer.Typer(help="Database maintenance.", no_args_is_help=True)
staff_app = typer.Typer(
    help="Invite and manage staff accounts (people who sign in with e-mail and password).",
    no_args_is_help=True,
)
app.add_typer(templates_app, name="templates")
app.add_typer(keys_app, name="keys")
app.add_typer(db_app, name="db")
app.add_typer(staff_app, name="staff")

EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_VALIDATION = 3


def _fail(exc: PersistoraError) -> None:
    typer.secho(f"error [{exc.code}]: {exc.message}", fg=typer.colors.RED, err=True)
    raise typer.Exit(
        EXIT_USAGE
        if exc.status_code in (400, 404, 415, 422) and exc.code != "corrupt_document"
        else EXIT_FAILED
    )


def _read(path: Path) -> bytes:
    if not path.is_file():
        typer.secho(f"error: file not found: {path}", fg=typer.colors.RED, err=True)
        raise typer.Exit(EXIT_USAGE)
    return path.read_bytes()


def _emit(payload: bytes | str, output: Path | None) -> None:
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    if output:
        output.write_bytes(payload)
        typer.secho(f"wrote {output}", fg=typer.colors.GREEN, err=True)
    else:
        sys.stdout.buffer.write(payload)
        if not payload.endswith(b"\n"):
            sys.stdout.buffer.write(b"\n")
        sys.stdout.flush()


def _settings(ocr_engine: str | None, max_pages: int | None, timeout: int | None) -> Settings:
    s = get_settings()
    updates = {}
    if ocr_engine:
        updates["ocr_engine"] = ocr_engine
    if max_pages:
        updates["max_pages"] = max_pages
    if timeout:
        updates["provider_timeout_seconds"] = float(timeout)
    return s.model_copy(update=updates) if updates else s


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


@app.command()
def parse(
    file: Path = typer.Argument(..., help="Document to parse"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Write to file instead of stdout"),
    fmt: str = typer.Option("json", "--format", "-f", help="json | text"),
    ocr: str = typer.Option("auto", help="auto | force | off"),
    ocr_engine: str | None = typer.Option(None, help="rapidocr | tesseract | none"),
    layout: bool = typer.Option(False, "--layout", help="Include line bounding boxes"),
    max_pages: int | None = typer.Option(None, help="Override the page limit"),
) -> None:
    """Parse a document: text per page, tables, key-value pairs, metadata, classification."""
    from .pipeline import run_parse

    data = _read(file)
    try:
        result = run_parse(
            data, file.name, _settings(ocr_engine, max_pages, None), ocr=ocr, include_layout=layout
        )  # type: ignore[arg-type]
    except PersistoraError as exc:
        _fail(exc)
    if fmt == "text":
        pages = result["document"]["pages"]
        _emit("\n\n".join(f"--- page {p['number']} ---\n{p['text']}" for p in pages), output)
    else:
        _emit(json.dumps(result, indent=2, ensure_ascii=False), output)


@app.command()
def extract(
    file: Path = typer.Argument(..., help="Document to extract from"),
    template: str | None = typer.Option(
        None, "--template", "-t", help="Built-in template (see 'templates list')"
    ),
    schema: Path | None = typer.Option(None, "--schema", "-s", help="JSON Schema file"),
    rules: Path | None = typer.Option(None, "--rules", help="JSON file with cross-field rules"),
    mode: str | None = typer.Option(
        None, help="deterministic | local_ai | cloud_ai (inferred from --provider)"
    ),
    provider: str | None = typer.Option(
        None, "--provider", "-p", help="ollama | openai_compatible | openai | anthropic | gemini"
    ),
    model: str | None = typer.Option(None, "--model", "-m", help="Provider model name"),
    ocr: str = typer.Option("auto", help="auto | force | off"),
    ocr_engine: str | None = typer.Option(None, help="rapidocr | tesseract | none"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Write to file instead of stdout"),
    fmt: str = typer.Option("json", "--format", "-f", help="json (full result) | data (values only) | csv"),
    max_pages: int | None = typer.Option(None, help="Override the page limit"),
    timeout: int | None = typer.Option(None, help="AI provider timeout in seconds"),
    strict: bool = typer.Option(False, help="Exit with code 3 if schema validation or a rule fails"),
) -> None:
    """Extract structured data using a template or a JSON Schema."""
    from .export import to_csv
    from .pipeline import ExtractionSpec, run_extraction

    if not template and not schema:
        typer.secho("error: provide --template or --schema", fg=typer.colors.RED, err=True)
        raise typer.Exit(EXIT_USAGE)
    data = _read(file)
    try:
        schema_obj = json.loads(_read(schema).decode("utf-8")) if schema else None
        rules_obj = json.loads(_read(rules).decode("utf-8")) if rules else None
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        typer.secho(f"error: invalid JSON: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(EXIT_USAGE) from exc
    settings = _settings(ocr_engine, max_pages, timeout)
    try:
        spec = ExtractionSpec.build(
            template=template,
            schema=schema_obj,
            rules=rules_obj,
            mode=mode,
            provider=provider,
            model=model,
            ocr=ocr,
        )
        result = run_extraction(data, file.name, spec, settings)
    except PersistoraError as exc:
        _fail(exc)
    if fmt == "csv":
        _emit(to_csv(result), output)
    elif fmt == "data":
        _emit(json.dumps(result["data"], indent=2, ensure_ascii=False), output)
    else:
        _emit(json.dumps(result, indent=2, ensure_ascii=False), output)
    v = result["validation"]
    s = v["summary"]
    typer.secho(
        f"{s['fields_extracted']}/{s['fields_total']} fields extracted · schema "
        f"{'valid' if v['schema_valid'] else 'INVALID'} · rules {s['rules_passed']} passed, "
        f"{s['rules_failed']} failed, {s['rules_skipped']} skipped · {result['timings_ms']['total']} ms",
        fg=typer.colors.CYAN,
        err=True,
    )
    for w in result["warnings"]:
        typer.secho(f"warning: {w}", fg=typer.colors.YELLOW, err=True)
    if strict and (not v["schema_valid"] or s["rules_failed"]):
        raise typer.Exit(EXIT_VALIDATION)


@templates_app.command("list")
def templates_list() -> None:
    """List built-in templates."""
    from .templates import list_templates

    for t in list_templates():
        typer.echo(f"{t['name']:<20} v{t['version']:<7} {t['priority'] or '':<3} {t['description']}")


@templates_app.command("show")
def templates_show(name: str) -> None:
    """Print a template (schema and rules) as JSON."""
    from .templates import get_template

    try:
        typer.echo(json.dumps(get_template(name), indent=2, ensure_ascii=False))
    except PersistoraError as exc:
        _fail(exc)


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="Bind address (use 0.0.0.0 only behind auth/firewall)"),
    port: int = typer.Option(8000),
    web_dir: Path | None = typer.Option(None, help="Serve a built web UI from this directory"),
    workers: int | None = typer.Option(None, help="Worker threads for extraction jobs"),
) -> None:
    """Start the REST API (and the background job worker)."""
    import uvicorn

    from .api.app import create_app

    settings = get_settings()
    updates = {}
    if web_dir:
        updates["web_dir"] = web_dir
    if workers:
        updates["worker_threads"] = workers
    if updates:
        settings = settings.model_copy(update=updates)
    for message in serve_warnings(settings, host):
        typer.secho(f"warning: {message}", fg=typer.colors.YELLOW, err=True)
    uvicorn.run(create_app(settings), host=host, port=port, log_level="info")


def serve_warnings(settings: Settings, host: str) -> list[str]:
    """Warnings about how the server is reachable. They never stop it from starting: the Docker
    image binds 0.0.0.0 inside the container while Compose publishes the port on loopback only."""
    from .security.http_guard import is_loopback_name

    out: list[str] = []
    if settings.auth_enabled:
        return out
    if host not in ("127.0.0.1", "localhost", "::1"):
        out.append(
            f"binding to {host}, a non-loopback address, with authentication disabled. "
            "Set PERSISTORA_API_KEYS (or create keys and set PERSISTORA_AUTH_ENABLED=true) for shared deployments."
        )
    exposed = [h for h in settings.allowed_host_list if h == "*" or not is_loopback_name(h)]
    if exposed:
        out.append(
            f"PERSISTORA_ALLOWED_HOSTS accepts {', '.join(exposed)} while authentication is disabled: "
            "anyone who reaches the server under that name can read and change every document. "
            "Set PERSISTORA_API_KEYS to require API keys."
        )
    return out


@contextmanager
def _key_store() -> Iterator[sessionmaker]:
    """A session factory on the migrated database; the engine is disposed afterwards."""
    from .db import make_engine, make_session_factory, migrate

    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    migrate(settings.resolved_database_url)
    engine = make_engine(settings.resolved_database_url)
    try:
        yield make_session_factory(engine)
    finally:
        engine.dispose()


@keys_app.command("create")
def keys_create(
    tenant: str = typer.Option(..., help="Tenant identifier"), name: str = typer.Option("", help="Label")
) -> None:
    """Create an API key (printed once; only its hash is stored)."""
    from .api.deps import create_api_key

    with _key_store() as Session:
        try:
            key, rec = create_api_key(Session, tenant, name)
        except PersistoraError as exc:
            _fail(exc)
    typer.echo(key)
    typer.secho(
        f"created key {rec.id} for tenant '{tenant}'. Store it now; it cannot be shown again.", err=True
    )


@keys_app.command("list")
def keys_list(tenant: str | None = typer.Option(None, help="Only keys of this tenant")) -> None:
    """List API keys (id, tenant, prefix, name, created, revoked). Keys themselves are never shown."""
    from sqlalchemy import select

    from .db import ApiKey

    with _key_store() as Session, Session() as s:
        query = select(ApiKey).order_by(ApiKey.created_at)
        if tenant:
            query = query.where(ApiKey.tenant_id == tenant)
        for k in s.scalars(query):
            revoked = k.revoked_at.isoformat() if k.revoked_at else "-"
            typer.echo(
                f"{k.id}	{k.tenant_id}	{k.prefix}…	{k.name or '-'}	{k.created_at.isoformat()}	{revoked}"
            )


@keys_app.command("revoke")
def keys_revoke(key_id: str = typer.Argument(..., help="Key id from 'keys list'")) -> None:
    """Revoke an API key. Requests with it are rejected immediately."""
    from .db import ApiKey, utcnow

    with _key_store() as Session, Session() as s:
        rec = s.get(ApiKey, key_id)
        if rec is None:
            typer.secho(f"error: no key with id {key_id}", fg=typer.colors.RED, err=True)
            raise typer.Exit(EXIT_USAGE)
        if rec.revoked_at is None:
            rec.revoked_at = utcnow()
            s.commit()
        typer.echo(f"revoked {key_id} (tenant '{rec.tenant_id}')")


def _invite_link(token: str, base_url: str | None) -> str:
    base = (base_url if base_url is not None else get_settings().public_url).strip().rstrip("/")
    # The token goes after '#': browsers never send that part to the server, so it stays out of
    # access logs. The page reads it and posts it to /v1/auth/invitation.
    return f"{base}/invite/#token={token}"


def _print_invitation(inv, base_url: str | None) -> None:
    typer.echo(_invite_link(inv.token, base_url))
    typer.secho(
        f"invitation for {inv.staff.email} ({inv.staff.display_name}, {inv.staff.role}, "
        f"tenant '{inv.staff.tenant_id}'), "
        f"valid until {inv.expires_at.isoformat(timespec='minutes')}. Send the link to that person "
        "only (a password manager share or a one-time link); anyone with it can set the password.",
        err=True,
    )


BASE_URL_OPTION = typer.Option(
    None, "--base-url", help="Workspace address for the link (default PERSISTORA_PUBLIC_URL)"
)


@staff_app.command("invite")
def staff_invite(
    email: str = typer.Option(..., "--email", help="The person's e-mail address (their sign-in name)"),
    name: str = typer.Option(..., "--name", help="Name shown on approvals and exports"),
    tenant: str = typer.Option(..., "--tenant", help="The firm's tenant (as for 'keys create')"),
    role: str = typer.Option(
        ..., "--role", help="owner (the firm's first person: invites the rest), approver or preparer"
    ),
    clients: list[str] = typer.Option(
        [], "--client", help="Limit the account to this client (id or exact name); repeat. Omit: every client"
    ),
    days: int = typer.Option(7, "--days", min=1, max=30, help="Days the invitation link works"),
    base_url: str | None = BASE_URL_OPTION,
) -> None:
    """Create a staff account and print its one-time invitation link (stdout). Invite the firm's
    owner here; the owner invites colleagues from the Team page."""
    from . import staff

    with _key_store() as Session:
        try:
            inv = staff.invite(Session, tenant, email, name, days, role=role, clients=clients)
        except PersistoraError as exc:
            _fail(exc)
    _print_invitation(inv, base_url)


@staff_app.command("reinvite")
def staff_reinvite(
    account: str = typer.Argument(..., help="Staff id or e-mail"),
    days: int = typer.Option(7, "--days", min=1, max=30),
    base_url: str | None = BASE_URL_OPTION,
) -> None:
    """Print a new invitation link (the previous link stops working). Use it for a forgotten
    password: the current password works until the person uses the new link."""
    from . import staff

    with _key_store() as Session:
        try:
            inv = staff.reinvite(Session, account, days)
        except PersistoraError as exc:
            _fail(exc)
    _print_invitation(inv, base_url)


@staff_app.command("list")
def staff_list(tenant: str | None = typer.Option(None, help="Only accounts of this tenant")) -> None:
    """List staff accounts: id, tenant, e-mail, name, role, clients, state, last sign-in.
    Never passwords."""
    from . import staff
    from .db import as_utc, utcnow

    with _key_store() as Session:
        rows = staff.list_staff(Session, tenant)
        with Session() as s:
            scopes = {a.id: staff.client_ids_of(s, a) for a in rows}
    now = utcnow()
    for a in rows:
        if a.disabled_at:
            st = "disabled"
        elif a.password_hash:
            st = "active"
        elif a.invite_expires_at and as_utc(a.invite_expires_at) > now:
            st = "invited"
        else:
            st = "invitation expired"
        last = a.last_sign_in_at.isoformat(timespec="minutes") if a.last_sign_in_at else "-"
        ids = scopes.get(a.id)
        where = "all clients" if ids is None else ",".join(sorted(ids)) or "no clients"
        typer.echo(
            f"{a.id}	{a.tenant_id}	{a.email}	{a.display_name}	{a.role}	{where}	{st}	{last}"
        )


@staff_app.command("set-role")
def staff_set_role(
    account: str = typer.Argument(..., help="Staff id or e-mail"),
    role: str = typer.Argument(..., help="owner, approver or preparer"),
) -> None:
    """Change an account's role (e.g. make the firm's owner after an upgrade). A firm keeps at
    least one enabled owner once it has one."""
    from . import staff

    with _key_store() as Session:
        try:
            acct = staff.update_access(Session, account, role=role)
        except PersistoraError as exc:
            _fail(exc)
    typer.echo(f"{acct.email} is now {acct.role} (tenant '{acct.tenant_id}')")


@staff_app.command("set-clients")
def staff_set_clients(
    account: str = typer.Argument(..., help="Staff id or e-mail"),
    clients: list[str] = typer.Option([], "--client", help="Client id or exact name; repeat"),
    all_clients: bool = typer.Option(False, "--all", help="Every client of the firm"),
) -> None:
    """Limit an account to some clients (--client ...), or give it every client (--all)."""
    from . import staff

    if all_clients == bool(clients):
        typer.secho("error: give --all or at least one --client", fg=typer.colors.RED, err=True)
        raise typer.Exit(EXIT_USAGE)
    with _key_store() as Session:
        try:
            acct = staff.update_access(Session, account, clients=clients, all_clients=all_clients)
        except PersistoraError as exc:
            _fail(exc)
    typer.echo(f"{acct.email}: {'every client' if acct.all_clients else f'{len(clients)} client(s)'}")


@staff_app.command("disable")
def staff_disable(account: str = typer.Argument(..., help="Staff id or e-mail")) -> None:
    """Disable an account: its sign-ins end now and it cannot sign in or use an invitation.
    Its approvals and exports stay in the history under its name."""
    from . import staff

    with _key_store() as Session:
        try:
            acct = staff.set_disabled(Session, account, True)
        except PersistoraError as exc:
            _fail(exc)
    typer.echo(f"disabled {acct.email} (tenant '{acct.tenant_id}')")


@staff_app.command("enable")
def staff_enable(account: str = typer.Argument(..., help="Staff id or e-mail")) -> None:
    """Enable a disabled account again (send a new invitation if it needs a password)."""
    from . import staff

    with _key_store() as Session:
        try:
            acct = staff.set_disabled(Session, account, False)
        except PersistoraError as exc:
            _fail(exc)
    typer.echo(f"enabled {acct.email} (tenant '{acct.tenant_id}')")


@db_app.command("upgrade")
def db_upgrade() -> None:
    """Apply database migrations."""
    from .db import migrate

    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    migrate(settings.resolved_database_url)
    typer.echo("database is up to date")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
