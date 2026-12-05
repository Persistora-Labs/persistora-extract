# Roadmap

This roadmap states intent, not commitments or dates. Priorities change with feedback: open an
issue or a discussion if something here matters to you, or if something important is missing.

## Where we are: v0.1.0-alpha.1

The five foundation milestones are done (details in [CHANGELOG.md](CHANGELOG.md)):

| Milestone | Scope | Status |
|---|---|---|
| 1. Foundation | market research, repository, architecture and ADRs, CI, core document processing | done |
| 2. Working extraction | PDF and image parsing, local OCR, invoice schema, deterministic extraction, model adapters, validation, JSON/CSV export | done |
| 3. Product experience | REST API, job execution, web playground, document preview, CLI, Python SDK | done |
| 4. Production-oriented quality | security controls, automated tests, benchmarks, Docker, documentation, dependency and licence review | done |
| 5. Public alpha | end-to-end validation, bug fixes, README and screenshots, release notes, v0.1.0-alpha.1 | done |

## Next: v0.2 (community edition)

Accuracy and evidence first, then integrations.

1. **Real-world evaluation.** Benchmark on public datasets whose licences allow it and publish
   the results, good or bad. Done for photographed receipts: CORD v2 (CC BY 4.0), see
   [benchmarks/results/CORD_RECEIPTS.md](benchmarks/results/CORD_RECEIPTS.md). Still open:
   a real invoice set with clear terms. DocILE needs an access request for research use, and
   SROIE's terms could not be confirmed at the source. FUNSD (forms) also remains.
2. **Live local-model benchmark.** Measure `local_ai` with Ollama models on the synthetic and
   public sets, including latency and memory on CPU-only machines.
3. **Better deterministic coverage** of unfamiliar label wording (the `invoice/holdout` gap),
   learned from user corrections (opt-in, stored locally).
4. **Confidence calibration.** Fit quality scores on labelled data so they can be read as
   probabilities, and keep labelling them heuristic until then.
5. **Review queue** in the web UI: fields below a threshold or failing rules go to a review list;
   corrections become an audit trail.
6. **Webhooks** for job completion (signed payloads, retries).
7. **Batch processing**: upload many documents, one schema, CSV/JSONL output.
8. **S3-compatible storage** backend (MinIO, AWS S3, Cloudflare R2) next to the local file system.
9. **Integrations**: MCP server (extraction as a tool for AI assistants), LangChain and
   LlamaIndex document loaders, an n8n node.
10. **More formats**: TIFF (multi-page), WebP, PPTX, EML/MSG with attachments.

## Later

- Handwriting and low-quality scan improvements (evaluate PaddleOCR and VLM-based OCR models
  with compatible licences).
- Table structure recognition for complex tables (merged cells, multi-page tables).
- Multi-document workflows (match purchase order, invoice and delivery note).
- JavaScript/TypeScript SDK.
- Helm chart for Kubernetes users (the default stays a single container).

## Managed services (exploratory)

The open-source core stays fully usable on its own. We are exploring optional paid services
for teams that do not want to run it themselves: managed hosting, a hosted extraction API,
team collaboration and review workflows, managed model inference and support. Nothing is
offered for sale yet; see [docs/BUSINESS_MODEL.md](docs/BUSINESS_MODEL.md) for the reasoning
and open questions.

## Not planned

- Training proprietary models for the community edition.
- Features that require sending documents to a third party without explicit configuration.
- Making any Persistora database product a required dependency.
