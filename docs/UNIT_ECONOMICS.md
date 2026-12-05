# Unit Economics of a Hosted Persistora Extract

> **Status and assumptions (2026-12-05).** This is a planning model, not a financial result. Persistora Extract is at v0.1.0-alpha.1. Nothing is for sale, no billing is implemented, no paid infrastructure is active, and there are no users, customers or revenue. Every number in this file is one of three kinds: **[M]** measured, from `benchmarks/results/LATEST.md` (one laptop, CPU only, synthetic documents); **[R]** from `docs/MARKET_RESEARCH.md`, with its section number (prices accessed 2026-12-05); **[A]** an assumption introduced here, with an ID (A1, A2, ...). Derived numbers show their formula. No assumption is a measurement. Local AI and cloud AI modes were **not** benchmarked, so path (c) is an unmeasured estimate.

## 1. Key results

- **Compute is cheap for the paths we measured.** At the conservative planning values, compute costs about **$0.007 per 1,000 native-PDF pages** and **$0.86 per 1,000 OCR pages**. With storage and bandwidth, the totals are about **$0.20** and **$1.05 per 1,000 pages**. For comparison, cloud OCR lists at $1.50 per 1,000 pages [R §6.1].
- **The biggest cost uncertainty is CPU per page.** The benchmark measured throughput per process, not the CPU cores that process used. The OCR cost is therefore a range: $0.11 to $0.86 per 1,000 pages at 50% utilisation, a factor of 8.
- **The proposed quotas are 2,000, 7,500 and 30,000 pages per month** for the $19, $49 and $149 tiers. With deterministic and OCR processing at the base mix, every tier has a gross margin of **74–87%**, at both 50% and 100% quota use.
- **Business is the tier that breaks first.** It falls below the 70% target only at full quota use with a high OCR share (69.0% at 80% OCR, 65.6% at 100% OCR), or when a managed LLM runs on every page.
- **Mid-tier LLMs cannot be included in a flat tier.** Paying for them ourselves on every page drops margins to between 50% and −67%. They have to be bring-your-own-key or metered.
- **Break-even is small at a small cost base.** With $1,000 a month of fixed costs, about **30 paying accounts** cover them at the assumed tier mix. With $10,000 a month, about **291** are needed. Neither number is a forecast.

## 2. Inputs

### 2.1 Measured [M] (`benchmarks/results/LATEST.md`, run 2026-12-05)

Benchmark machine: Intel CPU with 8 logical CPUs, 15.8 GB RAM, Windows 11, Python 3.12, no GPU. Each benchmark document had one page (90 documents / 90 pages deterministic; 36 / 36 OCR).

| Path | Throughput (sequential, 1 process) | Latency p50 / p95 per document | Peak RSS | API cost |
|---|---|---|---|---|
| Deterministic, native PDF | 1,531.5 pages/min | 0.027 s / 0.071 s | 77.6 MB | $0.00 |
| Deterministic + OCR, scanned PNG | 12.4 pages/min | 4.42 s / 8.853 s | 560.5 MB | $0.00 |
| Local AI (Ollama) | not run | not run | not run | n/a |
| Cloud AI | not run | not run | not run | n/a |

Cost is derived from throughput, not from p50 latency. Throughput reflects the mean, including slow documents such as `invoice/classic` (0.318 s p50).

### 2.2 From market research [R]

| Item | Value | Source |
|---|---|---|
| Cloud OCR list price | $1.50 per 1,000 pages (AWS DetectDocumentText, Azure Read, Google Enterprise OCR) | §6.1 |
| Structured extraction list prices | $10 per 1,000 (Azure prebuilt, Textract AnalyzeExpense); $20 (Reducto Extract) | §6.1, §3.1 |
| LLM token prices | `gpt-6-luna` and `claude-haiku-5-5` $0.10 in / $0.50 out per 1M tokens; `gemini-3.5-flash-lite` $0.30 / $2.50; `gpt-6.2-sol` and `claude-sonnet-5-5` $2.00 / $10.00 | §6.2 |
| Token assumption per page (theirs, not measured) | 1,500 input + 400 output tokens | §6.3 |
| Illustrative LLM cost per 1,000 pages | $0.35 (luna, haiku); $1.45 (flash-lite); $2.63 (gemini-3.8-flash, 2026 price); $5.25 (gemini-4-hydrogen); $7.00 (sol, sonnet) | §6.3 |
| Batch discounts | OpenAI Batch/Flex and Anthropic Batch are 50% of standard; Gemini Flash-Lite 3.5 batch is $0.15 in / $1.25 out | §6.2 |

MARKET_RESEARCH.md contains **no VM, storage or bandwidth prices**, so those are assumptions below.

### 2.3 Assumptions [A] (verify each against current provider pricing before relying on it)

| ID | Assumption | Value |
|---|---|---|
| A1 | General-purpose VM price per vCPU-hour, about 4 GB RAM per vCPU included | $0.04 |
| A2 | Average utilisation of provisioned worker capacity | 50% |
| A3 | vCPUs a benchmark process kept busy (not measured). Bounds: 1 (single-threaded) to 8 (the whole benchmark machine). **Planning value: 8**, the conservative bound | 1–8 |
| A4 | One cloud vCPU performs like one logical CPU of the benchmark laptop | 1:1 |
| A5 | Stored footprint per page (original, previews, results), kept for one month (30-day retention) | 1 MB |
| A6 | Storage price including backups and replication (1 GB = 1,000 MB) | $0.10 per GB-month |
| A7 | Egress per page (previews, downloads, provider calls) at $0.09/GB; ingress free | 1 MB |
| A8 | Support and account overhead per account-month (about 1, 3 and 15 minutes at a $60/hour loaded rate) | Starter $1; Professional $3; Business $15 |
| A9 | Payment processing per monthly charge (sensitivity: 5% + $0.50 for a merchant-of-record service that handles sales tax/VAT) | 3% + $0.30 |
| A10 | Base processing mix | 50% native PDF, 50% OCR |
| A11 | Cost scales linearly with pages; multi-page documents were not benchmarked | linear |
| A12 | Tier mix of paying accounts (for break-even only) | 60% Starter, 30% Professional, 10% Business |
| A13 | Small local model on CPU (about 3–8B parameters, 4-bit, via Ollama): wall time per page on 8 vCPUs, **unmeasured** | 60 s |
| A14 | GPU VM price, and sequential seconds per page for a small model, **unmeasured** | $1.00/GPU-hour; 5 s/page |
| A15 | Fixed cost base scenarios (breakdown in §8) | F1 $1,000/month; F2 $10,000/month |
| A16 | Hours per month | 730 |

The tier quotas (2,000 / 7,500 / 30,000 pages) and overage prices ($10 / $7 / $5 per 1,000 pages) are **proposals**. They are argued in `BUSINESS_MODEL.md` §6 and tested here.

## 3. Processing cost per page, by path

### 3.1 Formulas

```
compute $/page      = (P_vcpu × k) / (T × 60 × U)        P_vcpu = A1, k = A3, U = A2, T = pages/min [M]
storage $/page      = (S_MB / 1000) × P_storage × months  S_MB = A5, P_storage = A6, months = 1
bandwidth $/page    = (E_MB / 1000) × P_egress           E_MB = 1, P_egress = $0.09 (A7)
LLM $/page          = (t_in × p_in + t_out × p_out) / 1,000,000     tokens and prices [R §6.2–6.3]
page cost (path)    = compute + inference (if any) + storage + bandwidth
mix cost            = Σ share(path) × page cost(path)
```

All tables show **dollars per 1,000 pages** (multiply $/page by 1,000).

### 3.2 (a) Deterministic native PDF and (b) OCR: compute only

| Path | T [M] | k=1, U=100% | k=1, U=50% | k=8, U=100% | **k=8, U=50% (planning)** |
|---|---|---|---|---|---|
| (a) Deterministic, native PDF | 1,531.5 | $0.0004 | $0.0009 | $0.0035 | **$0.0070** |
| (b) OCR | 12.4 | $0.054 | $0.108 | $0.430 | **$0.860** |

Example for (b) at the planning value: $0.04 × 8 / (12.4 × 60 × 0.5) = $0.32 / 372 = $0.00086 per page, or $0.86 per 1,000 pages.

The k=1 to k=8 spread is the main uncertainty. ONNX-based OCR may use several threads in one process. Measuring CPU-seconds per page (§10) would remove this range.

### 3.3 (c) Small local or open model on our own CPU or GPU: unmeasured estimate

| Variant | Basis | Inference $/1,000 pages at U=100% | at U=50% | Fixed exposure |
|---|---|---|---|---|
| CPU, 8 vCPUs | A13: 60 s/page; $0.04 × 8 × 60/3600 per page | $5.33 | $10.67 | none beyond VMs |
| GPU, one card | A14: 5 s/page; $1.00 × 5/3600 per page | $1.39 | $2.78 | $730/month per always-on GPU (A14 × A16), about 525,600 pages/month of capacity |

Both figures are added on top of path (a) or (b), because the model reads the parsed or OCR text. **These are estimates, not measurements.** `ROADMAP.md` v0.2 item 2 (live local-model benchmark) must replace them before anyone prices a managed local-model service.

What the estimate suggests:
- **CPU inference is not cost-competitive.** It is about 30 times the cost of a cheap cloud LLM ($0.35 per 1,000 pages [R §6.3]), and above Azure prebuilt ($10 per 1,000 [R §6.1]).
- **GPU inference only pays off at volume.** An always-on GPU is a fixed cost that a small customer base cannot fill.
- **The case for local models is privacy, not price.**

### 3.4 (d) Cloud LLM pass-through (we pay the provider)

| Model [R §6.2] | LLM $/1,000 pages [R §6.3] | With batch (50%) [R §6.2] |
|---|---|---|
| `gpt-6-luna`, `claude-haiku-5-5` | $0.35 | $0.18 |
| `gemini-3.5-flash-lite` | $1.45 | $0.73 (derived from the listed batch rates $0.15 in / $1.25 out: 1,500 × 0.15 + 400 × 1.25, per 1M) |
| `gemini-3.8-flash` | $2.63 until 2026-12-31; $5.25 after (derived: 1,500 × $1.50 + 400 × $7.50, per 1M) | — |
| `gpt-6.2-sol`, `claude-sonnet-5-5` | $7.00 | $3.50 |

Check of the formula for `gpt-6-luna`: (1,500 × $0.10 + 400 × $0.50) / 1,000,000 = $0.00035 per page, which matches §6.3. Real token counts depend on image tokenisation, tokenizer changes (Anthropic notes about 30% more tokens for Claude 4.7 and later) and reasoning tokens [R §6.2]. They have not been measured on our documents.

With bring-your-own-key, which is how cloud AI works today, the customer pays the provider and our cost for path (d) is zero.

## 4. All-in variable cost per 1,000 pages

Storage: 1 MB / 1,000 × $0.10 × 1 month = $0.0001 per page, or **$0.10 per 1,000** (A5, A6). Bandwidth: 1 MB / 1,000 × $0.09 = **$0.09 per 1,000** (A7).

| Path | Compute / inference | Storage | Bandwidth | **Total** | Market reference [R] |
|---|---|---|---|---|---|
| (a) Native PDF | $0.007 | $0.10 | $0.09 | **$0.20** | Extend Parse Light $2 (§3.2) |
| (b) OCR | $0.86 | $0.10 | $0.09 | **$1.05** | Cloud OCR $1.50 (§6.1) |
| (b) + (c) CPU local model | $0.86 + $10.67 | $0.10 | $0.09 | **$11.72** | Azure prebuilt $10 (§6.1) |
| (b) + (c) GPU local model | $0.86 + $2.78 | $0.10 | $0.09 | **$3.83** | Mistral OCR $4 (§6.1) |
| (b) + (d) cheap LLM | $0.86 + $0.35 | $0.10 | $0.09 | **$1.40** | — |
| (b) + (d) mid-tier LLM | $0.86 + $7.00 | $0.10 | $0.09 | **$8.05** | — |

| Processing mix | Formula | $/1,000 pages |
|---|---|---|
| Base (A10): 50% native, 50% OCR | 0.5 × 0.197 + 0.5 × 1.050 | **$0.62** |
| 80% OCR | 0.2 × 0.197 + 0.8 × 1.050 | **$0.88** |
| 100% OCR | 1.0 × 1.050 | **$1.05** |
| 100% OCR, optimistic compute (k=1) | 0.108 + 0.10 + 0.09 | **$0.30** |
| Base mix + cheap LLM on every page | 0.62 + 0.35 | **$0.97** |
| Base mix + `gemini-3.5-flash-lite` on every page | 0.62 + 1.45 | **$2.07** |
| Base mix + mid-tier LLM on every page | 0.62 + 7.00 | **$7.62** |

**Hosted demo.** A public demo that runs only on bundled samples can cache its results and costs close to nothing beyond fixed costs. If it accepts uploads, the worst case is $1.05 per 1,000 pages (all OCR), so 10,000 demo pages a month would cost about $10.50. The real costs of uploads are abuse handling and privacy, not compute.

## 5. Tiers and quotas (proposal under test)

| Tier | Price/month | Included pages/month | Effective $/1,000 included | Overage $/1,000 |
|---|---|---|---|---|
| Free (self-hosted community edition) | $0 | unlimited on the user's own hardware; no hosted pages | n/a | n/a |
| Starter | $19 | 2,000 | $9.50 | $10 |
| Professional | $49 | 7,500 | $6.53 | $7 |
| Business | $149 | 30,000 | $4.97 | $5 |
| Enterprise | custom | custom | priced so that the §6 formula gives ≥ 70% | custom |

Self-hosted community users cost us nothing per page. Their cost to us is community support time, which is included in the fixed base (§8).

## 6. Gross margin per tier (base mix, $0.62 per 1,000 pages)

```
COGS = (quota × utilisation / 1000) × mix cost + support (A8) + (price × 3% + $0.30) (A9)
Gross margin = (price − COGS) / price
```

The fixed platform costs are excluded from COGS here and covered in §8.

| Tier | Utilisation | Pages | Processing | Support | Payment | COGS | **Gross margin** |
|---|---|---|---|---|---|---|---|
| Starter $19 | 50% | 1,000 | $0.62 | $1.00 | $0.87 | $2.49 | **86.9%** |
| Starter $19 | 100% | 2,000 | $1.25 | $1.00 | $0.87 | $3.12 | **83.6%** |
| Professional $49 | 50% | 3,750 | $2.34 | $3.00 | $1.77 | $7.11 | **85.5%** |
| Professional $49 | 100% | 7,500 | $4.68 | $3.00 | $1.77 | $9.45 | **80.7%** |
| Business $149 | 50% | 15,000 | $9.35 | $15.00 | $4.77 | $29.12 | **80.5%** |
| Business $149 | 100% | 30,000 | $18.71 | $15.00 | $4.77 | $38.48 | **74.2%** |

At low tiers, support and payment fees, not processing, are the largest costs. A Starter account that sends one support email a month more than assumed loses several points of margin.

## 7. Sensitivity

Gross margin at 50% / 100% quota use. A **bold** value is below the 70% target.

| Scenario | $/1,000 pages | Starter | Professional | Business |
|---|---|---|---|---|
| Base mix (50% OCR) | $0.62 | 86.9 / 83.6 | 85.5 / 80.7 | 80.5 / 74.2 |
| 80% OCR | $0.88 | 85.5 / 80.9 | 83.5 / 76.8 | 77.9 / **69.0** |
| 100% OCR | $1.05 | 84.6 / 79.1 | 82.2 / 74.2 | 76.2 / **65.6** |
| 100% OCR, optimistic compute (k=1) | $0.30 | 88.6 / 87.0 | 88.0 / 85.7 | 83.7 / 80.7 |
| Cheap LLM (luna/haiku) on every page, counted 1:1 | $0.97 | 85.0 / 79.9 | 82.8 / 75.4 | 76.9 / **67.1** |
| Cheap LLM on every page, an AI page counts as 2 pages | $0.97 | 87.6 / 85.0 | 86.5 / 82.8 | 81.8 / 76.9 |
| `gemini-3.5-flash-lite` on every page, 1:1 | $2.07 | 79.2 / **68.3** | 74.4 / **58.5** | **65.9** / **45.0** |
| Mid-tier LLM (sol/sonnet) on every page, 1:1 | $7.62 | **50.0** / **9.9** | **31.9** / **−26.4** | **10.0** / **−66.8** |
| Base mix, payment 5% + $0.50 | $0.62 | 83.8 / 80.5 | 83.1 / 78.3 | 78.3 / 72.0 |

How to read it:
- **High OCR share.** Only Business at full use falls below target. Whether it does depends on A3. At k=1 it stays at 80.7% even at 100% OCR, so measure CPU per OCR page before fixing the Business quota.
- **LLM pass-through.** Cheap models fit if an AI page counts as 2 quota pages, or if they are metered. Gemini Flash-Lite and mid-tier models only work as bring-your-own-key or metered at provider cost plus a fee.
- **Batch.** Batch pricing [R §6.2] halves LLM costs where latency allows.
- **Gemini 3.8 Flash.** Its price doubles after 2026-12-31 [R §6.2], so managed LLM prices must not be fixed long-term.

### Overage margins

`margin = (overage × (1 − 3%) − cost) / overage`, per 1,000 pages:

| Tier | Overage | Base mix ($0.62) | 100% OCR ($1.05) |
|---|---|---|---|
| Starter | $10 | 90.8% | 86.5% |
| Professional | $7 | 88.1% | 82.0% |
| Business | $5 | 84.5% | 76.0% |

## 8. Fixed costs and break-even

F1 ($1,000/month) is an infrastructure-only base. Every line is an assumption except the first, which is derived from A1:

| Item | $/month | Basis |
|---|---|---|
| Always-on API and worker capacity, 8 vCPUs | $233.60 | 8 × 730 h × $0.04 (A1, A16) |
| Managed PostgreSQL with backups | $150 | A15 |
| Monitoring, logs, error tracking, status page, transactional email | $150 | A15 |
| Staging environment | $100 | A15 |
| Billing/accounting tools, domain, miscellaneous | $100 | A15 |
| Legal and insurance reserve | $250 | A15 |
| **Total (rounded)** | **≈ $1,000** | |

The 8 always-on vCPUs alone could process up to about 543,000 OCR pages a month at the conservative k=8 (12.4 × 60 × 730). Until that is used up, the per-page compute in §6 double-counts capacity that is already paid for. That makes the margins above conservative.

F2 ($10,000/month) adds about $9,000 for people: part of one person's time for operations and support. That cost depends heavily on location (A15).

```
contribution per account = price − COGS (base mix, 50% utilisation)
break-even accounts      = F / Σ (tier share × contribution)
```

| Tier | Contribution per account | Accounts to cover F1 alone | Accounts to cover F2 alone |
|---|---|---|---|
| Starter | $16.51 | 61 | 606 |
| Professional | $41.89 | 24 | 239 |
| Business | $119.88 | 9 | 84 |
| **Blended (A12: 60/30/10)** | **$34.46** (average revenue per account $41.00) | **30** | **291** |

With 80% OCR, the blended contribution is $33.63, which needs 30 and 298 accounts. These numbers exclude customer acquisition, taxes, refunds, compliance programmes (for example SOC 2; see MARKET_RESEARCH.md §5 Q5) and founders' time beyond F2. They are thresholds, not forecasts.

## 9. Which configurations meet a 70% gross margin

| Configuration | Meets 70%? |
|---|---|
| Deterministic + OCR, base mix, all tiers, 50% and 100% use | Yes (74.2–86.9%) |
| 80–100% OCR, Starter and Professional | Yes (74.2–85.5%) |
| 80–100% OCR, Business at full use, conservative compute | No (65.6–69.0%). Yes if measured CPU per page is near k=1 |
| Cheap LLM managed, counted as 2 pages | Yes, all tiers (76.9–87.6%) |
| Cheap LLM managed, counted 1:1 | Yes, except Business at full use (67.1%) |
| Flash-Lite or mid-tier LLM managed inside the flat quota | No. Use bring-your-own-key or metering |
| Managed local model on CPU (estimate) | No at these prices (≈ $11.72 per 1,000 pages all-in) |
| Managed local model on GPU (estimate) | Only as a metered add-on with enough volume to fill a GPU |
| Overage at $10 / $7 / $5 per 1,000 | Yes (76.0–90.8%) |

## 10. Measurements that would replace assumptions

1. **CPU-seconds and threads per page** for deterministic and OCR (replaces A3). Run on at least one cloud VM type (replaces A4).
2. **Multi-page documents.** Throughput per page on 10- to 100-page PDFs (replaces A11).
3. **Local-model latency and memory** on CPU and GPU, from `ROADMAP.md` v0.2 item 2 (replaces A13, A14).
4. **Actual tokens per page per provider**, from dry runs on public sample documents (replaces the §6.3 token assumption).
5. **Stored bytes and egress per page**, including previews (replaces A5, A7).
6. **Support minutes per account and OCR share**, from any future hosted beta (replaces A8, A10).
7. **Current VM, storage, bandwidth and payment prices** from the chosen providers (replaces A1, A6, A7, A9).
