# Growth Strategy

> **Status and assumptions (2026-12-05).** Persistora Extract is at v0.1.0-alpha.1 and **not yet public**. It has no users, no revenue and no customers, and this document contains **no forecasts**. Product facts come from `ROADMAP.md` and `CHANGELOG.md`. Performance figures come from `benchmarks/results/LATEST.md`: one laptop, CPU only, a synthetic dataset, with local and cloud AI modes not benchmarked. Market facts come from `docs/MARKET_RESEARCH.md` (sources accessed 2026-12-05). Anything else is labelled a plan, an internal goal or an assumption. Community posting rules are **not** restated as fact here: Reddit could not be read during the market research (MARKET_RESEARCH.md, header), and every community's rules change. Read the current rules before each post.

## 1. Summary

- **Distribution must be earned.** A developer tool spreads when it works within minutes and its claims survive scrutiny. The two launch blockers today are the README, which is still a stub, and the packages and container image, which are not published.
- **Launch order:** GitHub → Show HN → a few targeted communities → Product Hunt. An honest, reproducible benchmark is the centrepiece, including the layout where we fail.
- **Lead message:** documents to validated JSON on your own machine, with evidence for every field. It answers two documented market gaps: on-prem deployment is gated behind Enterprise contracts at commercial vendors (MARKET_RESEARCH.md §1, §5 Q1), and VLM output hallucinates (§5 Q1.2).
- **Integrations are the long-term channel.** MCP, LangChain, LlamaIndex, n8n, S3 and webhooks put the tool where developers already work. **None of them is built yet.**
- **Measuring use is hard by design.** The product does not report usage back to us, so activation in self-hosted installs can only be estimated from proxies. We will not add silent telemetry to fix that.

## 2. Ground rules (non-negotiable)

1. **No manufactured signals.** That means no bought or exchanged stars, fake accounts, fake testimonials or reviews, fabricated download or usage numbers, vote rings or asking for upvotes, and no undisclosed paid promotion.
2. **No spam.** No mass DMs, no identical cross-posts to many communities on the same day, no deleting and reposting, and no drive-by links in unrelated threads.
3. **Disclose affiliation every time.** "I am one of the maintainers" goes in every post and comment about the project.
4. **Every accuracy or performance claim links to reproducible output** in `benchmarks/` (CONTRIBUTING.md, "Claims need evidence"). Publish bad results as readily as good ones.
5. **Compare competitors only on public facts** (price, deployment model, licence), cited to MARKET_RESEARCH.md. Claim "better than X" only after running the same published benchmark on the same data.
6. **Label experimental and planned features** as such in every post.
7. **No compliance claims** (SOC 2, HIPAA, GDPR certification or similar). None are held.

## 3. Positioning and proof points

**Who it is for.** The adoption audience is Python developers, self-hosters and teams building document pipelines. The commercial target is engineering teams at regulated mid-market organisations, plus the ISVs and integrators who serve them, processing finance and back-office documents on-prem (MARKET_RESEARCH.md §5 Q6).

| Claim we can make today | Evidence |
|---|---|
| Runs fully locally by default; cloud AI only with explicit configuration and your own key | CHANGELOG.md: local-only network guard, `cloud_ai` with bring-your-own-key; Compose default is "local-only mode" |
| Every field carries evidence: page, source text, bounding box | CHANGELOG.md: per-field results; playground evidence highlighting |
| A deterministic mode with no AI: rules and layout, same input, same output | CHANGELOG.md; benchmark API cost $0.00 |
| Native PDFs: 1,531.5 pages/min sequential, 0.027 s p50, 77.6 MB peak, on one laptop CPU | LATEST.md (synthetic, single-page documents) |
| Local OCR: 12.4 pages/min single process, 4.42 s p50, 560.5 MB peak | LATEST.md |
| Deterministic run on synthetic native PDFs: 100% field F1 on each known layout and 99.2% overall, but **46.2% F1 with 70% missing fields on an unseen layout** (`invoice/holdout`); 0.0% hallucination rate on this set | LATEST.md |
| Apache-2.0, with a reviewed permissive dependency set | LICENSE; ROADMAP.md milestone 4; `docs/DEPENDENCIES.md` |

**What we do not claim:** accuracy on real-world documents, speed or accuracy of the AI modes, production readiness (it is an alpha), or superiority over any named product.

## 4. Launch foundations (in priority order)

| # | Foundation | State today | Gap to close before launch |
|---|---|---|---|
| 1 | One-command deployment | `docker compose up -d` starts SQLite and local-only mode on `localhost:8000`, with optional `postgres` and `ollama` profiles | Publish a versioned image to a registry (the release workflow builds but deliberately does not publish yet; owner approval needed). Test from a clean machine on Linux, macOS and Windows |
| 2 | High-quality docs | `README.md` is a stub ("work in progress") | README: pitch, screenshot (`docs/screenshots/`), three-command quickstart, modes table, known limits, benchmark summary. Docs pages: quickstart, schemas, templates, API, CLI, SDK, deployment, security, benchmarks, FAQ |
| 3 | Free playground | The web UI ships a playground with a live demo on bundled samples, evidence highlighting, a schema builder and corrections. It is self-hosted only | Decide on a public hosted demo. Recommended: bundled samples only (no uploads) at first; cost in UNIT_ECONOMICS.md §4. Uploads only with size limits, auto-deletion and abuse handling |
| 4 | Local-first processing | Default local-only mode; network guard on AI providers | Docs page "What leaves your machine", with a test readers can run themselves |
| 5 | Python SDK | `persistora-extract-sdk` (synchronous client) | Publish to PyPI with trusted publishing; examples |
| 6 | REST API | FastAPI with OpenAPI at `/docs` | Published API reference; curl examples |
| 7 | CLI | `persistora-extract parse / extract / serve / templates / keys / db` | `pip`/`uv tool install` quickstart once on PyPI |
| 8 | Reusable templates | Nine templates (invoice, receipt, purchase order, bank statement, resume, contract, utility bill, shipping, insurance) | Template gallery page; promote the existing "Adding a template" guide (CONTRIBUTING.md) as the first community contribution path |
| 9 | Public reproducible benchmarks | `python -m benchmarks.run` on synthetic data | Benchmark page with machine details and limitations. Then real-world public datasets (ROADMAP.md v0.2 item 1) and a live local-AI benchmark (item 2). The harnesses suggested in MARKET_RESEARCH.md §4 come later |
| 10 | Integration examples | None | `examples/`: curl, SDK batch script, CLI in a shell pipeline, local AI via Ollama (labelled "not benchmarked") |
| 11 | Clear contribution guidelines | CONTRIBUTING.md, CODE_OF_CONDUCT.md, SECURITY.md, issue and PR templates exist | Enable Discussions; label 10–20 `good first issue` items; state the maintainer response-time goal |

## 5. Channels

### 5.1 GitHub (the home base; everything else links here)

- **Repository basics.** A clear one-line description; topics such as `document-extraction`, `ocr`, `pdf`, `json-schema`, `self-hosted`, `ollama`, `python`, `fastapi`; a social preview image from the existing screenshots.
- **Releases.** Every release has notes (`docs/releases/`), a CHANGELOG entry and re-run benchmark numbers, including regressions.
- **Discussions.** Q&A, "Show your schema/template", Ideas, and a pinned "Help us find failure cases" thread that asks only for documents the poster may redistribute, never private ones.
- **Triage.** Label issues within the response-time goal (§9), and say clearly when something will not be fixed.
- **Curated lists** (for example, awesome-selfhosted or lists of MCP servers or Ollama integrations). Submit once, only when the project meets the list's stated inclusion criteria, and accept the list maintainers' decision.

### 5.2 Hacker News (Show HN)

- **When.** Only after foundations 1–9 are done and at least one maintainer can answer comments for most of the day. There is no evidence-based "best time"; pick a time when someone can stay present.
- **Title.** Factual, for example "Show HN: Persistora Extract – open-source document-to-JSON extraction that runs locally".
- **First comment, from the maintainer.** What it is and why it exists (Enterprise-gated self-hosting, hallucination concerns). What works. What does not (accuracy measured only on synthetic documents and one receipt set, the holdout layout, unbenchmarked AI modes). Links to the benchmark and its reproduce command. Nothing is for sale.
- **Prepare answers to the recurring questions** from competitor launch threads (MARKET_RESEARCH.md §3): how it compares on public benchmarks (asked of Reducto, Extend and Mistral), pricing and DPA, hallucinations, licence. Answer each honestly, including "we have not measured that yet".
- **Don'ts.** No vote solicitation, which HN's guidelines discourage (check the current guidelines); no friends-and-family voting; no quick repost. The next HN post should wait for a material release, such as the first real-world benchmark.

### 5.3 Reddit

Before posting anywhere: read the sidebar and wiki, use the required flair or designated self-promotion thread, take part in the community before posting, and post at most once per community per milestone, with a different angle each time. Space posts out over days, and reply to comments.

| Community (verify it exists and its rules) | Why it fits | Angle | Post when |
|---|---|---|---|
| r/selfhosted | Docker Compose, local-only by default | "What leaves your machine (nothing, unless you configure it)" | Launch week |
| r/Python | Library, CLI, SDK, JSON Schema | How the deterministic engine and evidence model work | Launch week, a few days after r/selfhosted |
| r/LocalLLaMA, r/ollama | `local_ai` mode via Ollama | Grounding local-LLM output with per-field evidence | **Only after** the local-AI benchmark (ROADMAP.md v0.2 item 2) |
| r/dataengineering | Pipelines, CSV/JSON export | Batch extraction into tables | After batch processing ships |
| r/opensource | Licensing | Building on a permissive dependency stack (MARKET_RESEARCH.md §5 Q3) | Any time, as a write-up |
| r/n8n, r/LangChain | Integrations | The integration itself | Only after that integration ships |
| r/MachineLearning | Benchmark methodology | Only with a substantive real-world evaluation write-up; strict rules | After the real-world benchmark |

MARKET_RESEARCH.md could not read Reddit, so we have no evidence about how these communities view this product category. Listen before posting.

### 5.4 Developer communities

| Community | Where | What we contribute | When |
|---|---|---|---|
| Python | PyPI page quality; Python newsletters that accept link submissions; local meetups and conference CFPs | Tutorials and talks on deterministic extraction and validation | After the PyPI release |
| Self-hosting | r/selfhosted, curated self-hosted lists, the container registry page | One-command deployment, data-handling docs | Launch |
| Document AI | Hugging Face discussions; public benchmark projects (olmOCR-bench, ParseBench, Omni JSON benchmark; MARKET_RESEARCH.md §4) | Reproducible results on their benchmarks, published good or bad | After the harness adapters exist |
| n8n | Community forum, community nodes | An n8n node | After webhooks plus the node ship |
| LangChain / LlamaIndex | Their integration listings and community channels, following each project's process | Document loader / reader packages | After those packages ship |
| MCP | MCP server directories and registries | An MCP server exposing extraction as a tool | After the server ships |
| Ollama | Community integration lists, following each list's criteria | A local-AI recipe with measured numbers | After the local-AI benchmark |

### 5.5 Product Hunt

This is a secondary channel. Its audience is less likely to run Docker, so launch there **after** a hosted sample-only demo exists or after v0.2 features ship. Use the existing screenshots, disclose that we are the makers, and follow Product Hunt's current rules (do not ask for upvotes).

## 6. Integrations (planned, not built)

| Integration | What it would do | Depends on | Distribution route | ROADMAP.md v0.2 |
|---|---|---|---|---|
| Webhooks | Signed job-completion callbacks with retries | Existing job worker | Prerequisite for every automation platform | item 6 |
| MCP server | Extraction as a tool for AI assistants | Python SDK | MCP directories | item 9 |
| LangChain loader | Documents → validated JSON plus evidence inside chains | Python SDK | LangChain integration listings | item 9 |
| LlamaIndex reader | The same, for LlamaIndex pipelines | Python SDK | LlamaIndex integration listings | item 9 |
| n8n node | Extraction step in n8n workflows | Webhooks, async jobs | n8n community nodes | item 9 |
| S3-compatible storage | Read inputs and write results to MinIO, AWS S3 or Cloudflare R2 | Storage backend abstraction | Ops and data-engineering users | item 8 |
| Other automation platforms (candidates, not evaluated: Activepieces, Make, Zapier, Node-RED, Windmill) | Use the REST API and webhooks first; native connectors only on demand | Webhooks | Each platform's marketplace process | not listed |

Suggested order: webhooks → MCP, LangChain and LlamaIndex (thin wrappers over the SDK) → n8n → S3 → others when users ask. Each integration ships with an example, tests against recorded responses (no live paid APIs in CI, per CONTRIBUTING.md), a docs page and an "experimental" label until people outside the team use it.

## 7. Content plan (grounded in what exists)

| # | Piece | Grounded in | Format |
|---|---|---|---|
| 1 | "Evidence boxes for every field" | Playground evidence highlighting; `docs/screenshots/result-scanned-invoice.png` | Short GIF and post |
| 2 | "Local-only mode blocks cloud calls" | Network guard; providers must go through `make_http_client` (CONTRIBUTING.md) | Post with a demo readers can verify |
| 3 | "Our benchmark, including where we fail" | 100% F1 on each known synthetic layout (99.2% overall) against 46.2% F1 and 70% missing on `invoice/holdout`; why synthetic results are an upper bound | Benchmark page and post |
| 4 | "1,500 pages a minute on a laptop CPU, and why OCR is about 120 times slower" | 1,531.5 against 12.4 pages/min; 77.6 MB against 560.5 MB | Post with the reproduce command |
| 5 | "Deterministic first, AI second" | The three modes; benchmark API cost $0.00 | Architecture post |
| 6 | "What 1,000 pages cost to extract" | UNIT_ECONOMICS.md and MARKET_RESEARCH.md §6, with assumptions labelled | Post |
| 7 | "A permissive dependency tree for document AI" | MARKET_RESEARCH.md §1, §5 Q3; `docs/DEPENDENCIES.md` | Post |
| 8 | "Abstain, don't guess" | AI results grounded against document text; unfindable values flagged (CHANGELOG.md) | Post |
| 9 | "Write a JSON Schema for your own documents" | Schema builder, custom schemas | Tutorial |
| 10 | Quickstarts: Docker, Python SDK batch, CLI pipeline, Ollama (labelled not benchmarked) | Existing features | Docs and examples |
| 11 | Release notes with benchmark changes | Each release | GitHub release |

Internal goal: one substantive piece every two weeks after launch.

## 8. Launch checklist

**A. Before going public**
- [ ] README rewritten; quickstart verified on clean Linux, macOS and Windows machines.
- [ ] Docs pages for quickstart, schemas, templates, API, CLI, SDK, deployment, security, benchmarks and FAQ.
- [ ] `persistora-extract` and `persistora-extract-sdk` on PyPI via trusted publishing (owner approval).
- [ ] Versioned container image on a registry; Compose file can use it without a local build.
- [ ] Benchmark page: machine, dataset, method, reproduce command, known weaknesses (holdout layout, AI modes not run).
- [ ] "What leaves your machine" page.
- [ ] `examples/` folder (curl, SDK, CLI, Ollama).
- [ ] Repository hygiene: description, topics, social image, Discussions, labels, 10+ good first issues.
- [ ] Hosted-demo decision recorded (sample-only or none).
- [ ] Launch posts and FAQ drafted, including "Is it for sale? No", benchmarks, licence and privacy.
- [ ] Metrics log created, with day-zero values (§9).
- [ ] Launch-week rota: who answers issues and comments, and when.

**B. Launch week**
- [ ] Publish the release; post Show HN; maintainer present for the day.
- [ ] Days 2–5: r/selfhosted, then r/Python, with different angles; the benchmark post.
- [ ] Fix the top install and quickstart problems and ship a patch release quickly.

**C. Following 4–8 weeks**
- [ ] Weekly triage; respond within the goal (§9).
- [ ] Real-world benchmark (ROADMAP.md v0.2 item 1), published whatever the result.
- [ ] Each integration announced in its own community when it ships.
- [ ] Product Hunt after the sample-only hosted demo or v0.2.
- [ ] Retrospective: which channel brought issues, contributors and activation proxies.

## 9. Metrics

| Metric | Definition | Source | Caveat |
|---|---|---|---|
| GitHub stars | Count, weekly | GitHub API | Attention, not use |
| Repository traffic | Unique visitors and cloners | GitHub traffic API | Only 14 days are kept; log weekly |
| Issues | Opened, closed, median time to first maintainer response | GitHub | Quality matters more than count |
| PyPI downloads | Per package, weekly | pypistats.org or the public PyPI BigQuery dataset | Includes CI and mirrors; read trends only |
| Container pulls | Per image, weekly | Registry statistics | CI and repeat pulls inflate it |
| Contributors | People outside the maintainers with a merged PR | GitHub | — |
| **Activation** | **First successful extraction**: a job that completes with at least one extracted field | Not observable in self-hosted installs (no telemetry). Proxies: completed runs in a hosted sample demo (server-side count, no documents stored), an opt-in feedback form, "it works" reports in Discussions | Any future telemetry must be opt-in, documented and off by default |
| Time to first extraction | Clean machine to first result, measured by us each release | Stopwatch or CI job | Our measurement, not users' |
| Failure reports | Reproducible bad extractions with redistributable samples | Issues | The most valuable input |
| Commercial signals | Interviews held, design-partner conversations | BUSINESS_MODEL.md §10 | Separate from community metrics |

**Internal goals.** These are things we control. They are not forecasts.
- First maintainer response on new issues within 2 business days.
- Quickstart to first extraction in under 10 minutes on a clean machine, checked every release.
- Benchmarks re-run and published with every release, regressions included.
- At least 10 open `good first issue` items at any time.
- Metrics reviewed monthly; decisions based on trends, not one-day spikes.

We set **no targets for stars, downloads or pulls**. We cannot predict them, and a number would be read as a forecast.

## 10. Risks

| Risk | Mitigation |
|---|---|
| Launching with a stub README or unpublished packages wastes one-time attention | Do not launch until checklist A is complete |
| "Synthetic-only benchmark" criticism | Point to the CORD v2 receipt benchmark and its limits; a real invoice set is next |
| Users with unfamiliar layouts hit the holdout weakness | Explain it up front; point to AI fallback modes (labelled unbenchmarked); ask for redistributable samples |
| A hosted demo with uploads undermines the privacy message | Sample-only demo first |
| Maintainer bandwidth during launch | Rota, a response-time goal, and saying "not now" clearly |
