# Business Model

> **Status and assumptions (2026-12-05).** **Nothing is for sale.** No billing is implemented, no paid infrastructure is active, and Persistora Extract (v0.1.0-alpha.1, not yet public) has no users, customers or revenue. The price points below are the product owner's **hypotheses**. The page quotas and overage prices are **proposals** made in this document, and none of them has been tested with a customer. Competitor prices come from `docs/MARKET_RESEARCH.md` (accessed 2026-12-05) and are cited by section (§). Cost and margin figures come from `docs/UNIT_ECONOMICS.md`, which labels each input as measured, researched or assumed. This is not legal or financial advice.

## 1. Summary

- **The model.** The core is open source under Apache-2.0 and complete on its own. Optional paid services are for organisations that do not want to operate it themselves or that need guaranteed support.
- **The primary target segment does not want hosting.** It is engineering teams at regulated mid-market organisations, plus the ISVs and integrators who serve them, processing finance and back-office documents on-prem (MARKET_RESEARCH.md §5 Q6). For them, the likely first paid product is **support for self-hosted deployments** (Enterprise). The $19–$149 hosted tiers come later.
- **The hosted tiers serve a secondary audience:** developers and small teams who are willing to send documents to a hosted service. Proposed quotas:

  | Tier | Price/month | Pages/month | Effective price per 1,000 pages | Overage per 1,000 |
  |---|---|---|---|---|
  | Starter | $19 | 2,000 | $9.50 | $10 |
  | Professional | $49 | 7,500 | $6.53 | $7 |
  | Business | $149 | 30,000 | $4.97 | $5 |

  These effective prices sit between raw cloud OCR ($1.50 per 1,000 pages) and mainstream extraction APIs ($10–$20 per 1,000) (§6.1, §3.1).
- **Margins.** With deterministic and OCR processing, every tier models at a **74–87% gross margin** at 50% and 100% quota use. Business drops below 70% only at full use with a very high OCR share. Managed mid-tier LLM calls cannot be included in a flat price (UNIT_ECONOMICS.md §7).
- **The biggest unknowns** are whether self-hosters' organisations will pay for support, whether privacy-bound buyers will trust any hosted version, and whether accuracy on real-world documents is good enough. So far accuracy has been measured on synthetic data and on one public set of photographed receipts (CORD v2, overall F1 56%; `benchmarks/results/CORD_RECEIPTS.md`). Real invoices have not been measured.

## 2. Model: open-source core plus optional services

Persistora Extract is sold, if it is ever sold, as **operations, capacity and accountability**, not as locked features. The rule is: *if you run it yourself, you get everything the software does; you pay us to run it, to scale it for you, or to be on call when it breaks.*

This follows from the market gap in MARKET_RESEARCH.md §1 and §5 Q1. Every commercial parsing vendor reviewed puts on-prem or VPC deployment behind custom Enterprise contracts. The smallest listed Azure disconnected tier costs $8,640 a year and needs an access request (§3.10). A free, complete, self-hostable product is the differentiator. Locking core features would weaken it.

## 3. Community edition: free forever

Everything below is free under Apache-2.0, with no usage limits on self-hosted installs. "Exists" means it is in v0.1.0-alpha.1 (ROADMAP.md milestones 1–5; CHANGELOG.md). "Planned" means it is listed for the community edition in ROADMAP.md v0.2.

| Capability | State |
|---|---|
| Self-hosted extraction from PDF, scans, images and Office files; Docker and Compose; SQLite or PostgreSQL | Exists |
| Local OCR (RapidOCR by default, Tesseract optional) | Exists |
| Extraction modes: deterministic (no AI), `local_ai` (Ollama or an OpenAI-compatible local server), `cloud_ai` with bring-your-own-key (OpenAI, Anthropic, Gemini) | Exists |
| Custom JSON Schemas, schema builder, nine built-in templates | Exists |
| Per-field evidence (page, text, bounding box), validation, corrections, JSON/CSV export | Exists |
| Web UI, REST API, CLI, Python SDK | Exists |
| API keys with per-tenant isolation; local-only network guard for AI providers | Exists |
| Benchmark runner (synthetic dataset) | Exists |
| Review queue, webhooks, batch processing, S3-compatible storage, MCP/LangChain/LlamaIndex/n8n integrations | Planned (ROADMAP.md v0.2) |

Commitments that define the boundary:
1. No feature is removed from the community edition to create an upsell.
2. No usage caps, licence keys or "phone home" checks in self-hosted installs.
3. The hosted service, if built, runs the same extraction engine with the same configuration. It will never be more accurate than self-hosting with the same models. MARKET_RESEARCH.md §3.4 records Unstructured's README stating that its paid API is more accurate than its free library; that kind of open-core quality gap is exactly what we want to avoid.
4. Bring-your-own-key AI providers and local models stay free. Customers pay their AI provider directly.

## 4. Potential paid services (none built, none offered)

| Service | What the customer would get | Evidence that buyers pay for this (MARKET_RESEARCH.md) | Relation to the free edition |
|---|---|---|---|
| Managed hosting (single-tenant) | We run a dedicated instance, with upgrades, backups and monitoring | Dedicated, in-VPC or bare-metal deployments sit on paid tiers (Unstructured Business §3.4; Reducto Enterprise §3.1) | Same software, operated by us |
| Hosted extraction API (multi-tenant) | API key, pay per page, no infrastructure to run | Per-page APIs are a large, priced market (§6.1) | Same API as self-hosted, so customers can move either way |
| Team collaboration | Hosted organisations, seats, shared schemas, roles | Studio seats on Reducto Standard (§3.1); SSO on Enterprise tiers (§5 Q2) | Multi-user API keys are free; the hosted organisation admin is part of the service |
| Batch processing capacity | Large uploads processed on our scaled workers | Batch discounts and batch modes are sold (Reducto §3.1, Mistral §3.14) | The batch feature is free (planned); the paid part is capacity |
| Managed model inference | Local/open or cheap cloud models run by us, so no key or GPU is needed | Harder "deep" modes carry premiums (§5 Q2) | Ollama and bring-your-own-key stay free. Costs are unmeasured (UNIT_ECONOMICS.md §3.3) |
| Advanced review workflows | Assignment, multi-step approval, audit export | Approvals sit on Nanonets' paid workflow tiers (§3.13, §5 Q2) | A basic review queue is planned free (ROADMAP.md v0.2 item 5); see §5 |
| Managed webhooks and integrations | Hosted connectors, delivery logs, retries we operate | Nanonets Growth adds ERP integrations (§5 Q2) | Webhooks are planned free; the paid part is operation |
| Enterprise support | Response-time commitments, deployment and upgrade help, security questionnaires, long-term-support releases | DPA, BAA and SLA appear on mid and Enterprise tiers (§5 Q2); on-prem is Enterprise-gated everywhere (§1) | Software identical; the paid part is people and accountability |

## 5. Open-core boundary: the undecided cases

Some features matter mainly to larger organisations: SSO/SAML, SCIM provisioning, fine-grained roles, audit-log export and multi-step approvals. There are two options:

- **(a) Keep them free and charge only for services.** This builds the most community trust and keeps one codebase. The downside is that there is less to sell to self-hosters besides support.
- **(b) Put them in a separately licensed enterprise add-on.** This gives more to sell. The downsides are two codebases and the community friction of an "SSO tax".

**Recommendation: (a) until there is evidence otherwise.** Revisit with design partners (§10, H6), and decide before any sale, never after a feature ships free.

## 6. Pricing hypotheses: evaluation

### 6.1 Market anchors (dollars per 1,000 pages unless stated)

| Band | Examples |
|---|---|
| Raw OCR | AWS DetectDocumentText, Azure Read, Google Enterprise OCR: $1.50 (§6.1) |
| Low-cost parsing | Reducto r-1 mini Parse $1 (§3.1); LlamaParse Fast $1.50 (§3.9); Extend Parse Light $2 (§3.2) |
| Low-cost extraction | Datalab extraction balanced $3.75, or $5 list (§3.6); LlamaParse Cost-effective $4.50 (§3.9); Mistral OCR annotated $5 (§6.1) |
| Mainstream extraction | Azure prebuilt $10; Textract AnalyzeExpense $10 (§6.1); Unstructured $10 (§3.4); Reducto Extract $20 (§3.1) |
| Premium and custom | Azure custom $30; Google Form Parser $30 (§6.1); Reducto Deep Extract $40 (§3.1); Textract Forms $50 (§6.1) |
| Monthly plans | Firecrawl Hobby $19 for 5,000 credits (§3.3); Datalab Launch $25, Team $400 (§3.6); Nanonets $100 for 100 credits (§3.13); LlamaParse Pro $500 (§3.9) |
| On-prem anchor | Azure disconnected Prebuilt from $8,640 a year, plus approval (§3.10) |

### 6.2 Proposed tiers

| Tier | Price (owner hypothesis) | Proposed pages/month | Effective $/1,000 | Overage $/1,000 | Seats (hypothesis) | Differences between tiers |
|---|---|---|---|---|---|---|
| Free | $0, self-hosted | unlimited on your own hardware | n/a | n/a | unlimited | the full community edition |
| Starter | $19/month | 2,000 | $9.50 | $10 | 1 | hosted UI and API; community support |
| Professional | $49/month | 7,500 | $6.53 | $7 | 3 | email support |
| Business | $149/month | 30,000 | $4.97 | $5 | 10 | priority support; longer retention option |
| Enterprise | custom | custom | margin floor (below) | custom | custom | single-tenant or self-hosted support, response-time commitments, DPA, security review |

Pricing rules:
- **All hosted tiers include every software feature.** Tiers differ only in pages, seats, retention options, support and rate limits.
- **One page counts as one page,** whether it is a native PDF or an OCR scan. Simple pricing answers the "opaque, hard-to-forecast pricing" complaint (§5 Q1.5).
- **AI on hosted tiers.** Bring-your-own-key carries no surcharge. Managed cheap-model AI pages (`gpt-6-luna` or `claude-haiku-5-5` class) count as **2 pages**. Mid-tier models are bring-your-own-key only, or metered at provider list price plus a handling fee (the fee is a hypothesis; for example, +20%). Show a cost estimate before every AI run (§5 Q4.6).
- **Upgrade crossover.** Starter plus overage costs as much as Professional at 5,000 pages ($19 + 3,000 × $0.010). Professional plus overage costs as much as Business at about 21,800 pages ($49 + 14,286 × $0.007).

### 6.3 Evaluation of each hypothesis

- **Free: keep.** The positioning depends on it. Its cost to us is community support time, not compute (UNIT_ECONOMICS.md §5).
- **Starter at $19: plausible, but weak economics.** The sticker price matches Firecrawl Hobby (§3.3). $9.50 per 1,000 pages is level with Azure prebuilt and Textract AnalyzeExpense, and about half of Reducto Extract. It is also 1.9 to 2.5 times the low-cost extraction band: Datalab, Mistral annotated and LlamaParse Cost-effective (see the anchors in §6.1 of this document). Its gross margin is 84–87% (UNIT_ECONOMICS.md §6), but each account contributes only about $16.51 a month, so support load decides whether it is worth offering. Open risk: people who would pay $19 may simply self-host for free.
- **Professional at $49: the most defensible tier.** $6.53 per 1,000 pages is below the $10 mainstream band. The step from Starter is 2.6 times the price for 3.75 times the pages. Margin is 81–86%.
- **Business at $149: plausible.** $4.97 per 1,000 pages matches the low-cost extraction band ($3.75–$5). The monthly price is well below Datalab Team ($400) and LlamaParse Pro ($500). Margin is 74–81% at the base mix. It falls to 65.6–69.0% at full use with 80–100% OCR under the conservative compute assumption (UNIT_ECONOMICS.md §7). Measure CPU per OCR page before fixing this quota.
- **Enterprise: custom is right.** Anchor it to the Enterprise-only on-prem offers and the Azure $8,640+ a year commitment (§1, §3.10). The starting point to test is an annual support subscription for self-hosted deployments well below that anchor. One possibility is **$3,000–$6,000 a year** (a hypothesis with no evidence behind it). Price custom hosted deals so that the UNIT_ECONOMICS.md §6 formula gives at least a 70% gross margin.

## 7. Target customer segment

| Segment | What they need | What they might pay for | Offer |
|---|---|---|---|
| Regulated mid-market engineering teams in finance, insurance, healthcare administration, legal, and EU firms (§5 Q6) | On-prem processing, auditability, no third-party cloud | Support, response-time commitments, deployment help, security documentation | Enterprise support for self-hosted installs |
| ISVs and system integrators building for them (§5 Q6) | A permissively licensed engine to embed (§5 Q3) | Priority fixes, support, roadmap input | Enterprise or Business support |
| Developers and small teams who accept hosting | A quick API, no operations work | Pages and convenience | Hosted Starter, Professional and Business tiers |
| AI-native startups | Cheap, fast APIs | Little: vendors court them with credits (§5 Q6) | Not a first target |

First documents to target: invoices, receipts, purchase orders, bank statements and standard forms (§5 Q6). These match the existing templates. On synthetic data, the deterministic engine scores 100% field F1 on each known layout (99.2% overall), but only 46.2% F1 on unfamiliar label wording (the `invoice/holdout` layout) (`benchmarks/results/LATEST.md`).

MARKET_RESEARCH.md §5 Q5 advises against building a hosted multi-tenant SaaS with SOC 2 or HIPAA programmes at the start, because they are expensive. That supports a **support-first sequence** (§11). A hosted API would begin as a limited beta for non-regulated data, with no compliance claims.

## 8. Licensing considerations

- **The Apache-2.0 core lets anyone host it commercially,** including competitors. There is no copyleft protection, so the defence is operating quality, trust and release speed. Do not plan a later move to a source-available licence: it would break the trust this model depends on.
- **Contributions are inbound under Apache-2.0** (CONTRIBUTING.md). A services-only model needs no CLA, because Apache-2.0 already allows commercial hosting. A CLA would only matter for relicensing, which is not planned. Optionally, add a DCO sign-off to record where contributions come from.
- **Trademark.** The name is the main thing a reseller cannot copy. Before any hosted launch, publish a trademark policy so that forks and resellers cannot present themselves as the official service. The registration status of "Persistora" is unknown here, so get legal advice.
- **Dependencies stay permissive** (MARKET_RESEARCH.md §5 Q3; `docs/DEPENDENCIES.md`). Avoid PyMuPDF (AGPL-3.0), Marker, Surya and Chandra weights (OpenRAIL-M with $5M/$2M thresholds, §3.6), MinerU (thresholds plus attribution) and RD-TableBench data (CC-BY-NC-ND).
- **Managed inference adds obligations.** Every model we host for customers needs a weights licence that allows commercial hosted use by a company of our size. For cloud LLM pass-through, provider terms on proxying and reselling access need review (not verified). Use only paid or zero-retention endpoints: for example, the Gemini free tier is marked as used to improve Google's products (§5 Q4.4).
- **Hosting makes us a data processor.** A hosted service would need a DPA, a sub-processor list, retention controls and a breach process. **No compliance certification is held or claimed.**

## 9. Risks

| Risk | Why it matters | Mitigation |
|---|---|---|
| Self-hosters do not pay | They chose free software to avoid vendors | Sell support to organisations, not individuals; test demand (§10) before building paid features |
| A hosted offer contradicts "privacy-first" | Documents would leave the customer's network | Hosted stays optional and never the default; publish data handling and retention; offer immediate-deletion settings |
| Others host the Apache-2.0 code | They capture hosting revenue | Trademark policy; be the best operator; same engine everywhere, so trust stays with the project |
| Per-page price pressure | Reducto r-1 mini costs $1 per 1,000 pages (§3.1), Mistral batch $2 (§6.1), cheap LLMs about $0.35 (§6.3) | Compete on evidence, validation and self-hosting, not on price per page |
| Accuracy on real documents is unproven | Only synthetic data has been measured; holdout F1 is 46.2% | Real-world evaluation first (ROADMAP.md v0.2 item 1); publish the results whatever they show |
| LLM prices change | `gemini-3.8-flash` doubles after 2026-12-31 (§6.2) | Bring-your-own-key by default; meter managed AI; no long-term fixed AI prices |
| Buyers expect compliance | Competitors put a BAA, a DPA and zero data retention on mid tiers (§3.1, §3.2, §3.6) | Serve regulated buyers self-hosted first; claim nothing we do not hold |
| Support load from low tiers | Support is the largest cost per Starter account (UNIT_ECONOMICS.md §6) | Good documentation, community forum, explicit support levels |
| Focus split between open source and business | A small team, alpha software | Gate each commercial step on evidence (§11) |

## 10. What must be validated with customers

Run every test transparently. A waitlist or pricing page must say plainly that nothing is available yet. Take no payment before billing, terms and a DPA exist.

| ID | Hypothesis | How to test | What would change the plan |
|---|---|---|---|
| H1 | Regulated mid-market teams will pay for support of a self-hosted extraction tool | Discovery interviews (internal goal: 15–20) and 3–5 design partners | Nobody will commit to a paid pilot: stay adoption-only and revisit later |
| H2 | Enterprise support at $3,000–$6,000 a year is acceptable | Price conversations with design partners | Consistent pushback, or acceptance without hesitation |
| H3 | Hosted buyers accept $19, $49 and $149 | Waitlist that shows prices and says "not available yet"; interviews | Most sign-ups cluster in one tier, or reject all of them |
| H4 | 2,000, 7,500 and 30,000 pages match real monthly volumes | Ask for page volume and document types in interviews and waitlist | Volumes cluster between tiers |
| H5 | Counting one page as one page is sustainable | Measure OCR share and CPU per page in a beta | OCR above 80% with heavy Business use: change the Business quota or price |
| H6 | Which features buyers require (SSO, audit export, approval workflow, response-time commitments) | Interviews; requirement checklists from security reviews | A feature required by most buyers: decide the §5 boundary explicitly |
| H7 | Some buyers will send documents to a hosted service | Ask directly; note the document types | Almost no one will: drop hosted tiers and focus on support |
| H8 | Managed AI is wanted over bring-your-own-key | Interviews; beta usage | Low demand: do not build managed inference |
| H9 | Accuracy on real documents is good enough to pay for | Public-dataset benchmark plus design partners' own evaluation | Low accuracy: fix the product before selling anything |

## 11. Sequencing (each stage needs evidence from the previous one)

| Stage | What happens | Gate to move on |
|---|---|---|
| 0, now | Open-source launch (GROWTH_STRATEGY.md); nothing for sale | Real users, plus a published real-world benchmark |
| 1 | Discovery interviews; design partners on self-hosted deployments | At least one written commitment to a paid pilot (H1) |
| 2 | Paid support for self-hosted installs (Enterprise); contracts, invoicing and a DPA in place | Repeatable demand, with known support hours per customer |
| 3 | Hosted API beta for non-regulated data; billing implemented; measure H4, H5 and H8 | Unit costs measured; margins confirmed against UNIT_ECONOMICS.md |
| 4 | Self-serve Starter, Professional and Business tiers | Margin ≥ 70% on measured costs; support load sustainable |
