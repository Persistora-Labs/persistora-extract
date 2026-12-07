# Security policy

## Supported versions

Persistora Extract is in **alpha**. Security fixes go into the latest release only.

| Version | Supported |
|---|---|
| 0.1.x (alpha) | yes |
| older | no |

## Reporting a vulnerability

Please report vulnerabilities **privately** through GitHub's private vulnerability reporting:
[Report a vulnerability](https://github.com/Persistora-Labs/persistora-extract/security/advisories/new).

Include what you found, how to reproduce it (a synthetic document if one is needed; never a real
customer document), the affected version and the impact you expect. We aim to acknowledge
reports within 5 working days and to agree a disclosure date with you once a fix is ready. This is
a small open-source project: these are goals, not contractual service levels.

Please do not test against deployments you do not own, and do not access or keep data that is not
yours.

## Scope

In scope: the Python package (`persistora-extract`), the SDK (`persistora-extract-sdk`), the API
server, the web UI in `apps/web`, the Docker image and the CI workflows in this repository.

Examples of issues we want to hear about:

- A document that makes the server read or write files outside its data directory, run commands,
  or make network requests.
- A way around local-only mode (a document reaching a cloud provider when it is enabled).
- Access to another tenant's documents or results, or bypassing API-key authentication.
- Secrets (API keys) appearing in responses, logs, the web UI or error messages.
- Denial of service from a small input (decompression bombs, pathological PDFs) that the
  configured limits do not stop.
- Prompt injection that changes anything other than the extracted values (see below).

## Security model in brief

The full threat model is in [docs/security/THREAT_MODEL.md](docs/security/THREAT_MODEL.md). Key
points:

- **Documents are untrusted input.** File type is detected from content (magic bytes), not the
  name or the declared type. Size, page, pixel, text and ZIP-expansion limits apply before
  parsing. Parsing runs in a separate worker process with a timeout by default.
- **Instructions inside documents are data.** AI providers receive the document text inside a
  delimited block with an instruction to treat it as data. The model can only return JSON; it
  has no tools, cannot call the network and cannot run commands. Returned values are checked
  against the schema and against the document text (grounding); values not found in the
  document are flagged.
- **Local-only by default.** Unless `PERSISTORA_LOCAL_ONLY=false`, every provider request must
  go to a loopback or private address; the check runs on each request, redirects are not
  followed, and proxy settings (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, the Windows system
  proxy) are ignored so a proxy cannot carry document text off the machine. With
  `PERSISTORA_LOCAL_ONLY=false` proxy settings apply again, for networks that need one.
- **Secrets stay on the server.** Provider keys are read from the environment, never returned by
  the API, never sent to the browser and redacted from errors and logs.
- **Authentication is off by default** for local use, and turns on as soon as
  `PERSISTORA_API_KEYS` is set (unless `PERSISTORA_AUTH_ENABLED=false` is set explicitly, which
  logs a warning). Turn it on before exposing the server on a network, and put a TLS reverse
  proxy in front. With authentication on, `/metrics` needs a key too; `/health` and `/ready` stay
  public. Wrong keys are rate-limited per client IP (`PERSISTORA_AUTH_FAILURES_PER_MINUTE`).
- **Other websites cannot use your local server.** The API answers only to the host names in
  `PERSISTORA_ALLOWED_HOSTS` (default `localhost`, `127.0.0.1`, `[::1]`), which stops DNS
  rebinding, and refuses `POST`/`PUT`/`PATCH`/`DELETE` requests whose `Origin` is a foreign site
  (or `null`), which stops cross-site uploads and deletions. Upload bodies are counted as they
  arrive and cut off at the size limit, chunked or not.

## Known limitations

- **No per-job memory cap on Windows.** `PERSISTORA_JOB_MEMORY_LIMIT_MB` uses `RLIMIT_AS`, which
  exists only on Linux and macOS. On a native Windows install a hostile document within the size,
  page, pixel, ZIP (50 MB) and text limits can still make a job use a lot of memory until the job
  timeout kills it. Use the Docker image for shared deployments, or keep the limits low.
- Custom JSON Schema `pattern` values are evaluated in the API process without a time limit; a
  pathological pattern sent by an authenticated client can slow the server down.
- The failed-key limit is per client IP. Behind a reverse proxy on another host, configure
  uvicorn's forwarded-IP trust (`FORWARDED_ALLOW_IPS`) so clients are told apart; otherwise one
  client sending wrong keys can briefly block keyed requests from everyone behind that proxy.

- Prompt injection can still change the values a model returns. Grounding and validation
  reduce the impact but cannot prove a value is correct. Review flagged fields.
- The built-in rate limiter is in-memory and per process; use a reverse proxy or gateway for
  internet-facing deployments.
- Stored documents are not encrypted by the application; use disk or volume encryption.
- No independent security audit has been performed. No compliance certification (SOC 2, ISO
  27001, HIPAA, GDPR or other) is claimed.
