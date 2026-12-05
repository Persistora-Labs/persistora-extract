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
  go to a loopback or private address; the check runs on each request, and redirects are not
  followed.
- **Secrets stay on the server.** Provider keys are read from the environment, never returned by
  the API, never sent to the browser and redacted from errors and logs.
- **Authentication is off by default** for local use. Turn it on (`PERSISTORA_AUTH_ENABLED=true`
  with API keys) before exposing the server on a network, and put a TLS reverse proxy in front.

## Known limitations

- Prompt injection can still change the values a model returns. Grounding and validation
  reduce the impact but cannot prove a value is correct. Review flagged fields.
- The built-in rate limiter is in-memory and per process; use a reverse proxy or gateway for
  internet-facing deployments.
- Stored documents are not encrypted by the application; use disk or volume encryption.
- No independent security audit has been performed. No compliance certification (SOC 2, ISO
  27001, HIPAA, GDPR or other) is claimed.
