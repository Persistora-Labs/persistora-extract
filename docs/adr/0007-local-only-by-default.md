# ADR 0007: Local-only network mode by default

- Status: accepted
- Date: 2026-12-05

## Context

The main reason to self-host is that documents must not leave the operator's infrastructure.
A misconfigured provider URL, a redirect, or a document that tries to trigger a network action
must not leak data.

## Decision

`PERSISTORA_LOCAL_ONLY=true` is the default. All provider HTTP traffic goes through one client
factory (`security/network.py: make_http_client`) whose request hook resolves the target host
and rejects anything that is not loopback, private or link-local. Redirects are not followed.
Cloud providers are refused at request time with `local_only_violation` unless local-only is
turned off and a key is configured. Documents never trigger tools, shell commands or network
requests: the pipeline has no tool calling.

## Consequences

- A fresh install cannot send a document to the internet, even if someone sets a cloud
  provider in a request.
- Ollama on another machine in the same private network works without disabling the guard.
- DNS rebinding between the check and the connection is a residual risk (documented in the
  threat model); operators who need a hard guarantee should also restrict egress at the
  network level.
