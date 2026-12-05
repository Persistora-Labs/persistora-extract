# Persistora Extract: Market and Licensing Research

**Research date:** 2026-12-05. Every web source below was accessed on 2026-12-05.
**Scope:** 14 document parsing and extraction products, public benchmarks, licenses of reusable open-source libraries, and current cloud OCR and LLM prices for unit economics.
**Method:** I read official pricing pages, docs and GitHub repos. GitHub star counts come from the GitHub REST API, and library license metadata comes from PyPI and Hugging Face APIs. Complaints come from GitHub issues and Hacker News (HN) threads. Azure prices come from Microsoft's public Retail Prices API, because the Azure pricing page shows placeholder values.
**Limitations:** Reddit could not be read by this research tooling (both the search API and the site were blocked), so no Reddit threads are cited. Anything I could not check is marked **not verified**. Complaint threads are anecdotes, not statistics. This is not legal advice.

---

## 1. Executive summary

- **On-prem and VPC deployment is gated behind custom "Enterprise" contracts** at every commercial parsing vendor reviewed: Reducto, Extend, LlamaParse, Unstructured, Datalab, Nanonets and Mistral OCR. Azure's air-gapped containers require an access request and an annual commitment. The smallest listed disconnected prebuilt tier costs $8,640 per year. This is the clearest gap a self-hostable product can fill.
- **Vendors charge most for structured extraction, not OCR.** Raw OCR costs about $1.50 per 1,000 pages at AWS, Azure and Google. Field extraction lists at $10–$40 per 1,000 pages, and "deep" or agentic modes cost another 2x or more.
- **VLM-based OCR hallucinates**, and users notice. HN threads on Mistral OCR and Nanonets-OCR report invented text, and vendors now add confidence scores and per-field citations in response. Grounded, verifiable output is a real need that is still poorly served.
- **Open-source parsers are good but fragile at scale.** There are open issues about long PDFs, GPU and memory problems, and multi-column reading order (Docling, Marker, Unstructured, Tesseract).
- **Licenses are a minefield.** PyMuPDF and Firecrawl are AGPL-3.0. Marker, Surya and Chandra weights are under a modified OpenRAIL-M license with revenue and funding thresholds, after an earlier GPL-3.0 and CC-BY-NC-SA period. MinerU adds commercial thresholds and an attribution duty on top of Apache-2.0. RD-TableBench data is CC-BY-NC-ND. A dependency set that is permissive end to end is itself a differentiator.
- **A permissive core stack is available:** Docling (MIT, with Apache-2.0 and CDLA-Permissive weights), pypdfium2, pypdf, pdfplumber/pdfminer.six, Tesseract and pytesseract, PaddleOCR and RapidOCR (Apache-2.0), python-docx, openpyxl, Pillow, reportlab and jsonschema.
- **Cheap LLM tokens make bring-your-own-key extraction inexpensive.** OpenAI `gpt-6-luna` and Anthropic `claude-haiku-5-5` both list $0.10 input and $0.50 output per million tokens. Under an explicit token assumption (section 6), that is well under $1 per 1,000 pages, against $10–$20 per 1,000 for SaaS extraction.
- **Recommended first segment:** engineering teams at regulated mid-market organizations, and the ISVs and integrators who serve them, that process finance and back-office documents (invoices, receipts, statements, forms) and cannot send documents to third-party clouds.

---

## 2. Summary table

Stars were read from the GitHub API on 2026-12-05. "Entry pricing" is the cheapest published paid rate. Section 3 has the details.

| Product | Category | Deployment | Code license | Weights license | GitHub stars | Entry pricing (published) |
|---|---|---|---|---|---|---|
| Reducto | Parse/extract API | SaaS; VPC/on-prem on Enterprise | Proprietary | n/a | n/a (closed) | r-1 mini Parse $1/1K pages; Parse $10/1K |
| Extend | Parse/extract platform | SaaS; BYOC/Hybrid on Enterprise | Proprietary | n/a | n/a (closed) | Parse Light $0.002/page |
| Firecrawl | Web scraping (+PDF) | SaaS, self-host, Local | AGPL-3.0 (SDKs MIT) | n/a | 216,917 | Hobby $19/mo |
| Unstructured | ETL library + API | Library; SaaS; VPC/bare metal on Business | Apache-2.0 | not verified | 15,817 | Fast $0.002/page (legacy) |
| Docling | Library/server | Self-host library, server, MCP | MIT | Apache-2.0 / CDLA-Permissive-2.0 | 71,456 | Free |
| Marker / Surya / Chandra (Datalab) | Library + API | Library; SaaS; on-prem license | Apache-2.0 | Modified OpenRAIL-M ($5M / $2M thresholds) | 41,185 / 21,652 / 12,796 | Launch $25/mo |
| PaddleOCR | OCR / doc-parsing library | Self-host library | Apache-2.0 | Apache-2.0 (HF model cards) | 93,806 | Free |
| Tesseract | OCR engine | Self-host binary/library | Apache-2.0 | Apache-2.0 (tessdata) | 77,787 | Free |
| LlamaParse | Parse/extract API | SaaS (US/EU); BYOC/on-prem on Enterprise | Proprietary (SDK repo archived) | n/a | 4,270 (archived SDK) | 10K free credits/mo, then $1.50/1K credits |
| Azure Document Intelligence | Cloud OCR/IDP | SaaS + connected/disconnected containers | Proprietary | n/a | n/a | Read $1.50/1K pages |
| AWS Textract | Cloud OCR/IDP | SaaS only (not verified otherwise) | Proprietary | n/a | n/a | DetectDocumentText $0.0015/page |
| Google Document AI | Cloud OCR/IDP | SaaS (Google Cloud) | Proprietary | n/a | n/a | Enterprise OCR $1.50/1K pages |
| Nanonets | IDP workflow platform | SaaS; private cloud/on-prem on Enterprise | Proprietary (docstrange: MIT) | Nanonets-OCR HF models: no license tag found | docstrange 1,586 | $100/mo for 100 credits |
| Mistral OCR | OCR / Document AI API | API; self-hosted container for enterprise | Proprietary | open weights not found (not verified) | n/a | $4/1K pages ($2/1K batch) |

---

## 3. Product profiles

### 3.1 Reducto
- **What it does:** API for parsing, schema-based extraction, splitting, classifying and editing documents. Reducto Studio adds per-field evals and schema tooling ([Launch HN](https://news.ycombinator.com/item?id=44356799)).
- **Deployment:** SaaS. Enterprise tier adds "VPC and On-Prem Deployments" ([pricing](https://reducto.ai/pricing)).
- **License:** Proprietary.
- **Pricing** ([pricing](https://reducto.ai/pricing)):
  - **Tiers:** Standard is pay-as-you-go with $150 free usage and up to 5 Studio seats. Growth is custom and adds a Zero Data Retention agreement, a BAA and EU/AU data residency. Enterprise is custom.
  - **List rates per 1,000 pages:** r-1 Parse $10; r-1 mini Parse $1; Extract $20 (parsing included); Deep Extract $40; Split $20; Deep Split $40; Classify $7.50; Edit $60, or $15 for prefilled pages.
  - **Discounts and programs:** batch processing is 20% off Parse and Extract. A startup program has funding, revenue and headcount limits.
- **Weaknesses and complaints:**
  - Launch HN commenters asked for head-to-head benchmarks against Datalab and Marker, and the founders declined to claim superiority ([HN](https://news.ycombinator.com/item?id=44356799)).
  - In the same thread, a European user raised per-page price sensitivity, and another asked about DPA availability.
  - An "Ask HN" asked for alternatives because there is no clear public benchmark for tables and JSON accuracy ([HN](https://news.ycombinator.com/item?id=47204996)).

### 3.2 Extend
- **What it does:** APIs to parse, extract, classify, split, edit and verify documents. It includes Studio/Evals, a "Composer" prompt-optimization agent, agentic OCR correction and workflows ([pricing](https://www.extend.ai/pricing); [Launch HN](https://news.ycombinator.com/item?id=45529628)).
- **Deployment:** SaaS. Enterprise adds BYOC (your VPC) and Hybrid deployment ([pricing](https://www.extend.ai/pricing)).
- **License:** Proprietary.
- **Pricing** ([pricing](https://www.extend.ai/pricing)):
  - **Tiers:** Pay As You Go has no platform fee, 10,000 free credits ($100), then $0.01 per credit, and includes zero data retention. Growth is custom, with custom retention and HIPAA/BAA. Enterprise is custom.
  - **Parse:** Light $0.002/page; Performance $0.01/page.
  - **Extract (parse billed separately):** Light 0.7 credits/page; Performance 3 credits/page; Operator-1 5 credits/page.
  - **Split:** 0.25–2 credits/page. **Classify:** 0.1–0.5 credits/page.
- **Weaknesses and complaints:** On Launch HN (Oct 2025), commenters called the then-$300+ starter plan a barrier and found the two-axis credit and mode pricing confusing. They also asked for published benchmarks, such as OmniDocBench, which the thread did not provide ([HN](https://news.ycombinator.com/item?id=45529628)). The current page shows no platform fee.

### 3.3 Firecrawl
- **What it does:** Web scraping and crawling for LLM agents. It parses PDFs and Office documents during scraping, and the Cloud version adds a Parse feature for uploaded files ([README](https://github.com/firecrawl/firecrawl)). It is adjacent to this market, not a direct document-IDP competitor.
- **Deployment:** Cloud, self-hosted server, and "Firecrawl Local" ([README](https://github.com/firecrawl/firecrawl)). The default self-host setup uses bundled Playwright, and a separate engine (Fire-engine) must be configured if needed ([SELF_HOST.md](https://github.com/firecrawl/firecrawl/blob/main/SELF_HOST.md)).
- **License:** Mainly AGPL-3.0; SDKs and some UI are MIT ([README](https://github.com/firecrawl/firecrawl)). **Stars:** 216,917.
- **Pricing** ([pricing](https://www.firecrawl.dev/pricing)):
  - **Plans:** Free has 1,000 credits. Hobby is $19/mo ($16/mo annual) for 5,000 credits. Standard is $99/mo ($83 annual) for 100,000. Growth is $399/mo ($333 annual) for 500,000. Scale is $749/mo ($599 annual) for 1,000,000. Enterprise is custom.
  - **Credit costs:** PDF parsing costs 1 credit per PDF page, and JSON format adds 4 credits per page ([billing docs](https://docs.firecrawl.dev/billing)). The docs describe the PDF charge as "+1 credit / PDF page", so the exact base is ambiguous.
- **Weaknesses and complaints:** Self-host issues include an anti-bot "waterfall" loop ([#2350](https://github.com/firecrawl/firecrawl/issues/2350)), Docker build failures ([#948](https://github.com/firecrawl/firecrawl/issues/948)) and Playwright failures ([#902](https://github.com/firecrawl/firecrawl/issues/902)). AGPL makes it unusable as an embedded dependency for an Apache-2.0 product.

### 3.4 Unstructured
- **What it does:** Open-source library that partitions PDFs, HTML, Office files, images and more into elements for LLM pipelines, plus a paid Transform API and platform ([README](https://github.com/Unstructured-IO/unstructured)).
- **Deployment:** Library or Docker. Paid SaaS plans, with a dedicated instance, in-VPC (Azure/AWS/GCP) or bare metal on the Business plan ([pricing](https://unstructured.io/pricing)).
- **License:** Apache-2.0. **Stars:** 15,817.
- **Pricing** ([pricing](https://unstructured.io/pricing)):
  - **Plans:** Personal has a one-time $150 credit. Team is $0.01/page with a $50 initial balance. Business is custom.
  - **Per-page rates:** Balanced $0.010; Best $0.015. Legacy strategies: Fast $0.002, Hi-Res $0.020, VLM $0.030.
- **Weaknesses and complaints:**
  - The README itself says the paid API gives much better table and text accuracy than the free library, which is an open-core quality gap ([README](https://github.com/Unstructured-IO/unstructured)).
  - Open issues include broken `hi_res` inference ([#3718](https://github.com/Unstructured-IO/unstructured/issues/3718)), a request to disable OCR ([#2467](https://github.com/Unstructured-IO/unstructured/issues/2467)) and pdfminer.six version conflicts ([#3982](https://github.com/Unstructured-IO/unstructured/issues/3982)).
  - The most-reacted historical issue was two-column PDF support ([#356](https://github.com/Unstructured-IO/unstructured/issues/356)).

### 3.5 Docling
- **What it does:** Converts PDF, DOCX, PPTX, XLSX, HTML, images, email, audio and more into a unified DoclingDocument. It handles layout, reading order, tables and formulas, and exports Markdown, HTML or lossless JSON. It supports VLMs such as GraniteDocling, runs locally and air-gapped, and includes an MCP server and docling-serve API ([README](https://github.com/docling-project/docling)). It also offers schema-driven information extraction ([docs example](https://docling-project.github.io/docling/_generated/examples/extraction/)). Docling originated from IBM's Deep Search team ([HN](https://news.ycombinator.com/item?id=42032968)).
- **Deployment:** Self-hosted library, CLI or server.
- **License:** MIT, for docling, docling-core, docling-parse and docling-ibm-models ([PyPI](https://pypi.org/project/docling/)). Weights: `docling-layout-heron` is Apache-2.0, `docling-models` is tagged CDLA-Permissive-2.0 and Apache-2.0, and `granite-docling-258M` is Apache-2.0 ([HF](https://huggingface.co/docling-project/docling-layout-heron), [HF](https://huggingface.co/docling-project/docling-models), [HF](https://huggingface.co/ibm-granite/granite-docling-258M)). OCR engines are optional extras: RapidOCR, EasyOCR, tesserocr, ocrmac and nemotron-ocr ([pyproject](https://github.com/docling-project/docling/blob/main/pyproject.toml)). **Stars:** 71,456.
- **Pricing:** Free.
- **Weaknesses and complaints (open issues):**
  - The converter gets stuck on very large PDFs ([#1283](https://github.com/docling-project/docling/issues/1283)), and is unusable on long PDFs with CUDA ([#1304](https://github.com/docling-project/docling/issues/1304)).
  - A memory leak is traced to EasyOCR ([#1343](https://github.com/docling-project/docling/issues/1343)).
  - Reading order is wrong on multi-column PDFs ([#1203](https://github.com/docling-project/docling/issues/1203)).
  - Markdown export flattens heading levels ([#1023](https://github.com/docling-project/docling/issues/1023)), and there is a request for TOC and hierarchy detection ([#287](https://github.com/docling-project/docling/issues/287)).

### 3.6 Marker / Surya / Chandra (Datalab)
- **What it does:** Marker converts PDFs and other files to Markdown or JSON. Surya does OCR, layout, reading order and table recognition in 90+ languages. Chandra is an OCR model for complex tables, forms and handwriting ([marker](https://github.com/datalab-to/marker), [surya](https://github.com/datalab-to/surya), [chandra](https://github.com/datalab-to/chandra)). Datalab sells a hosted API.
- **Deployment:** Self-hosted library. Hosted API. VPC, air-gapped or on-prem license on Enterprise ([pricing](https://www.datalab.to/pricing)).
- **License:**
  - **Code:** Apache-2.0.
  - **Weights:** a modified AI Pubs OpenRAIL-M license. It is free for research, personal use and startups under $5M funding or revenue ([Marker README](https://github.com/datalab-to/marker), [Surya README](https://github.com/datalab-to/surya)). The pricing FAQ sets the threshold at $2M for Chandra and $5M for Marker and Surya ([pricing](https://www.datalab.to/pricing)).
  - **Inconsistent metadata:** the HF card for `datalab-to/surya_layout` is still tagged CC-BY-NC-SA-4.0 ([HF](https://huggingface.co/datalab-to/surya_layout)).
  - **License history:** a Jan-2025 issue describes the code as GPL-3.0 and the weights as CC-BY-NC-SA-4.0 at that time ([#485](https://github.com/datalab-to/marker/issues/485)).
  - **Stars:** Marker 41,185; Surya 21,652; Chandra 12,796.
- **Pricing** ([pricing](https://www.datalab.to/pricing)):
  - **Plans:** Free gets up to $10 credit at signup plus $10 with a card. Launch is $25/mo ($300/yr). Team is $400/mo ($4,800/yr, with BAA and DPA). Enterprise is custom.
  - **Per-1,000-page rates** (these include a default 25% data-sharing discount): Convert lite 0.375, fast 1, balanced 3, accurate 7.50. Extraction turbo/fast 4.50, balanced 3.75 ($5 list), accurate 11.25 ($15 list).
  - **Modifiers:** EU processing adds 25%. A startup program takes 33% off.
- **Weaknesses and complaints:**
  - Performance regressions: RTX 3090 slowness ([#919](https://github.com/datalab-to/marker/issues/919)) and 20x+ slowdown on Mac since v1.9 ([#960](https://github.com/datalab-to/marker/issues/960)).
  - Memory use on large PDFs ([#583](https://github.com/datalab-to/marker/issues/583)) and dropped text lines ([#988](https://github.com/datalab-to/marker/issues/988), open).
  - Licensing changed over time and needs clarification ([#485](https://github.com/datalab-to/marker/issues/485)).

### 3.7 PaddleOCR
- **What it does:** OCR (PP-OCRv5/v6) and document parsing to Markdown or JSON. PP-StructureV3 gives fine-grained coordinates, and the PaddleOCR-VL series of compact VLMs (0.9B, 109 languages) handles complex pages ([README](https://github.com/PaddlePaddle/PaddleOCR)). The README lists PaddleOCR-VL-1.8 as released on 2026-12-03.
- **Deployment:** Self-hosted library (Python, with C++ deployment). An official browser SDK (PaddleOCR.js) is mentioned in the README.
- **License:** Apache-2.0 code ([PyPI](https://pypi.org/project/paddleocr/)). HF weights for PP-OCRv5 and PaddleOCR-VL are tagged Apache-2.0 ([HF](https://huggingface.co/PaddlePaddle/PP-OCRv5_server_det), [HF](https://huggingface.co/PaddlePaddle/PaddleOCR-VL)). **Stars:** 93,806.
- **Pricing:** Free; no hosted pricing was verified.
- **Weaknesses and complaints:**
  - A community discussion raised maintenance concerns ([#11859](https://github.com/PaddlePaddle/PaddleOCR/issues/11859)).
  - Windows/torch DLL conflicts ([#14979](https://github.com/PaddlePaddle/PaddleOCR/issues/14979)).
  - A 56-comment deployment FAQ for PaddleOCR-VL points to deployment friction ([#16823](https://github.com/PaddlePaddle/PaddleOCR/issues/16823)).
  - Supply-chain caution: an issue alleges that a *third-party* C# wrapper, PaddleOCRSharp, embedded a shutdown command, and asks for it to be removed from the community list ([#17479](https://github.com/PaddlePaddle/PaddleOCR/issues/17479)).

### 3.8 Tesseract
- **What it does:** Classic OCR engine with an LSTM line recognizer. It supports more than 100 languages and outputs text, hOCR, PDF, TSV, ALTO and PAGE ([README](https://github.com/tesseract-ocr/tesseract)).
- **Deployment:** Self-hosted binary and C++ API.
- **License:** Apache-2.0. Trained data (tessdata_best and tessdata_fast) is Apache-2.0 ([tessdata_best](https://github.com/tesseract-ocr/tessdata_best)). **Stars:** 77,787.
- **Pricing:** Free.
- **Weaknesses and complaints:**
  - No table structure API; the feature request has been open since 2018 ([#1714](https://github.com/tesseract-ocr/tesseract/issues/1714)).
  - Arabic-script numbers come out reversed ([#2263](https://github.com/tesseract-ocr/tesseract/issues/2263)).
  - An HN user warns that Tesseract is unreliable for tables in financial contexts ([HN](https://news.ycombinator.com/item?id=42316447)).

### 3.9 LlamaParse (LlamaIndex)
- **What it does:** Hosted parsing with four tiers, plus Extract, Classify and Split. LlamaIndex also publishes LiteParse, an open-source local parser (Apache-2.0, 13,606 stars) ([pricing](https://www.llamaindex.ai/pricing), [repo](https://github.com/run-llama/liteparse)).
- **Deployment:** Managed SaaS (US/EU). Single-tenant, your-cloud or on-prem deployment is Enterprise-only ([pricing](https://www.llamaindex.ai/pricing)).
- **License:** Proprietary service. The former `llama_cloud_services` SDK repo (MIT, 4,270 stars) is archived ([repo](https://github.com/run-llama/llama_cloud_services)).
- **Pricing** ([pricing](https://www.llamaindex.ai/pricing)):
  - **Plans:** Pay-as-you-go is $0/mo with 10,000 free credits per month, then $1.50 per 1,000 credits. Pro is $500/mo with 400,000 credits, then $1.25 per 1,000. Enterprise is custom.
  - **Parse cost per page:** Fast 1 credit, Cost-effective 3, Agentic 10, Agentic Plus 25. On pay-as-you-go that is $1.50, $4.50, $15.00 and $37.50 per 1,000 pages.
  - **Extract:** adds its own credits per page; the rate is not stated (**not verified**).
- **Weaknesses and complaints:**
  - Sudden slowness ([#588](https://github.com/run-llama/llama_cloud_services/issues/588)), scanned-PDF failures ([#151](https://github.com/run-llama/llama_cloud_services/issues/151)) and missing text ([#115](https://github.com/run-llama/llama_cloud_services/issues/115)).
  - At launch, HN commenters objected to the closed-source parser and reported jumbled multi-column output ([HN](https://news.ycombinator.com/item?id=39443972)).

### 3.10 Azure Document Intelligence
- **What it does:** Read OCR, Layout, prebuilt models (invoice, receipt, ID, W-2, 1098, health insurance card, contract), custom extraction including generative extraction, and classification ([pricing page](https://azure.microsoft.com/en-us/pricing/details/ai-document-intelligence/)).
- **Deployment:** SaaS, plus connected and disconnected containers. Disconnected use requires an access request form and a commitment plan. Containers include Read, Layout, Invoice, Receipt, ID and Custom Template ([docs](https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/containers/disconnected)).
- **License:** Proprietary.
- **Pricing** (East US, S0 meters, [Azure Retail Prices API](https://prices.azure.com/api/retail/prices)):
  - **Read:** $1.50 per 1,000 pages for 0–1M; $0.60 per 1,000 above 1M.
  - **Prebuilt pages (incl. Layout and Invoice):** $10 per 1,000.
  - **Custom extraction:** $30 per 1,000. **Add-ons:** $6 per 1,000. **Query fields:** $10 per 1,000.
  - **Disconnected commitments (annual):** Prebuilt starts at $8,640 for the "100K" tier and Read at $12,960 for the "2000K" tier.
  - **Free tier:** F0 is 0–500 pages per month ([pricing page](https://azure.microsoft.com/en-us/pricing/details/ai-document-intelligence/)).
- **Weaknesses and complaints:**
  - The Layout model did not detect tables for .xlsx ([azure-sdk-for-python #34687](https://github.com/Azure/azure-sdk-for-python/issues/34687)).
  - Deserializing results is 20x slower in the new SDK ([#36765](https://github.com/Azure/azure-sdk-for-python/issues/36765)).
  - One HN user ranked it below LlamaParse, Unstructured and Docling for complex tables ([HN](https://news.ycombinator.com/item?id=44642592)). Another user's OCR test had it ahead of AWS and GCP ([HN](https://news.ycombinator.com/item?id=48114034)).

### 3.11 AWS Textract
- **What it does:** Textract Core offers DetectDocumentText, AnalyzeDocument (Forms, Tables, Queries, Signatures, Layout), AnalyzeExpense, AnalyzeID, AnalyzeLending and Custom Queries adapters. The new Textract Insights returns Extraction, Page summaries or Custom blueprint output ([pricing](https://aws.amazon.com/textract/pricing/)).
- **Deployment:** AWS-managed API; no self-hosted option was found (**not verified**).
- **License:** Proprietary.
- **Pricing** (per page; the page's examples are quoted for US West (Oregon)) ([pricing](https://aws.amazon.com/textract/pricing/)):
  - **DetectDocumentText:** $0.0015 for the first 1M pages per month, $0.0006 after.
  - **AnalyzeDocument:** Tables $0.015/$0.010. Forms $0.05/$0.04. Tables+Forms $0.065/$0.050.
  - **AnalyzeExpense:** $0.01/$0.008.
  - **Textract Insights** (us-east-1 and us-west-2): Extraction $8.50 per 1,000 pages; Custom $40 per 1,000.
  - **Free tier:** 3 months for new customers.
- **Documented limits** ([quotas](https://docs.aws.amazon.com/textract/latest/dg/limits-document.html)):
  - Handwriting recognition is English-only.
  - Synchronous PDF/TIFF requests are limited to 1 page.
  - XFA PDFs are not supported.
  - AnalyzeID only supports US passports and driver's licenses.
- **Weaknesses and complaints:**
  - Textractor layout linearization duplicates text and pushes tables to the end ([#297](https://github.com/aws-samples/amazon-textract-textractor/issues/297)), and ordering issues remain open ([#388](https://github.com/aws-samples/amazon-textract-textractor/issues/388)).
  - One HN user ranked Textract last among tested tools for complex tables ([HN](https://news.ycombinator.com/item?id=44642592)). Another praised its handling of tables that span pages ([HN](https://news.ycombinator.com/item?id=42316447)).

### 3.12 Google Document AI
- **What it does:**
  - Enterprise Document OCR, Form Parser, and Layout Parser with chunking.
  - Custom extractor, classifier and splitter.
  - Specialized parsers: invoice, expense, utility, bank statement, pay slip, W2 and IDs ([pricing](https://cloud.google.com/document-ai/pricing)).
- **Deployment:** Google Cloud managed service.
- **License:** Proprietary.
- **Pricing** ([pricing](https://cloud.google.com/document-ai/pricing)):
  - **Enterprise Document OCR:** the first 1,000 pages are listed as free (the period is **not verified**), then $1.50 per 1,000 pages up to 5M and $0.60 per 1,000 above. OCR add-ons are $6 per 1,000.
  - **Form Parser and Custom extractor:** $30 per 1,000 pages up to 1M, $20 above. **Layout Parser:** $10 per 1,000.
  - **Invoice and Expense parsers:** $0.10 per "count", where 1 count is up to 10 pages. **Bank statement:** $0.75 per classified document. **Pay slip and W2:** $0.30.
  - **Savings plans:** 1- and 3-year plans give discounts.
- **Weaknesses and complaints:**
  - Specialized processors do not accept documents over 10 pages in synchronous requests, and some processors are limited-access ([pricing](https://cloud.google.com/document-ai/pricing)).
  - The per-count model makes a 1-page invoice cost $0.10.
  - Public complaint evidence is thin. One HN user found Gemini Flash cheaper and more accurate than Textract and Document AI in production ([HN](https://news.ycombinator.com/item?id=43721303)).

### 3.13 Nanonets
- **What it does:** Document workflow automation. Pricing is per "block": extraction, classification, validation, routing, ERP integrations and approvals ([pricing](https://nanonets.com/pricing)). Nanonets also publishes open OCR VLMs and the MIT-licensed `docstrange` (1,586 stars) ([repo](https://github.com/NanoNets/docstrange)). It runs the IDP Leaderboard ([site](https://idp-leaderboard.org/)).
- **Deployment:** SaaS. Enterprise adds private cloud or on-prem and US/EU/APAC residency ([pricing](https://nanonets.com/pricing)).
- **License:** Proprietary platform. The HF cards for Nanonets-OCR-s and OCR2-3B show no license tag; both are fine-tuned from Qwen2.5-VL-3B ([HF](https://huggingface.co/nanonets/Nanonets-OCR2-3B)). The license status is **not verified**.
- **Pricing** ([pricing](https://nanonets.com/pricing)):
  - **Plans:** Starter is $50 in free credits, then $100/month for 100 credits. Growth is volume-priced, with up to 40% discount. Enterprise is custom.
  - **Per-block rates:** simple $0.02 per run; standard AI $0.10; complex AI $0.30.
  - **Vendor example:** a typical invoice workflow costs "under $2" per invoice.
- **Weaknesses and complaints:** For Nanonets-OCR-s, HN users reported hallucinations, slow inference on 8 GB GPUs, garbled handwritten tables and a disputed license ([HN](https://news.ycombinator.com/item?id=44287043)). Complaints about the platform itself were **not verified**.

### 3.14 Mistral OCR
- **What it does:** OCR 4 (announced 2026-06-23) returns text with bounding boxes, block-type labels and per-page and per-word confidence. It supports 170 languages and PDF, DOC, PPT and OpenDocument inputs. Document AI annotations take a JSON schema ([announcement](https://mistral.ai/news/ocr-4)). The current model is OCR 4.1, with IDs `mistral-ocr-4-1`, `mistral-ocr-4` and `mistral-ocr-latest` ([model card](https://docs.mistral.ai/models/ocr-4-1)).
- **Deployment:** API, Mistral Studio, SageMaker and Microsoft Foundry. Self-hosting in a single container is offered to enterprise customers ([announcement](https://mistral.ai/news/ocr-4)).
- **License:** Proprietary. No open-weight release was found (**not verified**).
- **Pricing:** $4 per 1,000 pages; $5 per 1,000 annotated pages ([model card](https://docs.mistral.ai/models/ocr-4-1)). Batch is $2 per 1,000 pages ([announcement](https://mistral.ai/news/ocr-4)).
- **Weaknesses and complaints:**
  - The original launch thread reported invented words, charts and receipts returned as image placeholders, poor tables, and doubts about the vendor's benchmarks ([HN](https://news.ycombinator.com/item?id=43282905)).
  - The OCR 4.1 thread says the price is more than double Textract or Azure ([HN comment](https://news.ycombinator.com/item?id=49291741)). It also reports whole invented sentences in 4.0, and asks for local, open weights ([HN](https://news.ycombinator.com/item?id=49288889)).

---

## 4. Public benchmarks (what they measure)

Most benchmarks are built by vendors. Treat their leaderboards as marketing until you reproduce the results. No scores are restated here.

| Benchmark | Owner | What it measures | Size / license |
|---|---|---|---|
| [OmniDocBench](https://github.com/opendatalab/OmniDocBench) (CVPR 2025, arXiv 2412.07626) | OpenDataLab | End-to-end page parsing plus layout detection, table, formula and OCR sub-tasks. Uses normalized edit distance (text, reading order), TEDS (tables), CDM (formulas) and COCO mAP (layout). | 1,651 pages initially, 296 added in v1.6; v1.7 dated 2026-04-30. Repo Apache-2.0. |
| [olmOCR-bench](https://huggingface.co/datasets/allenai/olmOCR-bench) | Ai2 | Pass/fail "unit tests" on PDF-to-Markdown output: text presence and absence (headers/footers), reading order, table cell neighbors, and math rendered via KaTeX. Categories include arXiv math, old scans, tables, multi-column and tiny text ([README](https://github.com/allenai/olmocr/blob/main/olmocr/bench/README.md)). | 1,403 PDFs, 7,010 tests; ODC-BY. |
| [RD-TableBench](https://reducto.ai/blog/rd-tablebench) | Reducto | Complex tables (scans, handwriting, multilingual, merged cells), scored by hierarchical Needleman-Wunsch alignment with Levenshtein cell similarity, from 0 to 1. | 1,000 human-labeled tables. HF dataset is **CC-BY-NC-ND-4.0** ([HF](https://huggingface.co/datasets/reducto/rd-tablebench)). |
| [ParseBench](https://huggingface.co/datasets/llamaindex/ParseBench) (arXiv 2604.08538) | LlamaIndex | Five dimensions: tables, charts, content faithfulness (omissions and hallucinations), semantic formatting, and visual grounding. | About 2,078 pages, 1,211 docs, about 169K rules; Apache-2.0. |
| [Omni OCR Benchmark](https://github.com/getomni-ai/benchmark) | OmniAI | Document to OCR to **JSON extraction accuracy**, using json-diff field accuracy plus Levenshtein text similarity. Closest to Persistora's use case. | MIT; dataset on HF. The results page now redirects to another domain, which I did not follow. |
| [IDP Leaderboard](https://idp-leaderboard.org/) | Nanonets | Aggregates OCR, table extraction, KIE and VQA, including OlmOCR and OmniDoc groups. | v1.5. |

**Implication for Persistora:**
- Ship an evaluation harness that can run olmOCR-bench (ODC-BY), ParseBench (Apache-2.0), OmniDocBench and the Omni JSON benchmark.
- Do not redistribute RD-TableBench data; its NC-ND license forbids it.
- Publish reproducible results for the deterministic, local and cloud modes.

---

## 5. Analysis

### Q1. Which customer problems remain poorly solved?

1. **Private, self-hosted extraction without an enterprise sales cycle.**
   - VPC or on-prem is Enterprise-only or custom at Reducto, Extend, LlamaParse, Unstructured, Datalab and Nanonets, and enterprise-only at Mistral (sections 3.1–3.14).
   - Azure's air-gapped route needs an approval form plus an annual commitment of $8,640 or more.
   - The fully open options (Docling, PaddleOCR, Tesseract) parse documents but do not provide schema extraction, validation, review and an API as one product.
2. **Trustworthy output.** VLM OCR hallucinations are the most repeated complaint (Mistral and Nanonets HN threads). Vendors have only recently added confidence scores (Mistral OCR 4) and per-field citations (Datalab extraction). ParseBench now scores "content faithfulness" and "visual grounding", a sign the problem is recognized but not solved.
3. **Complex layouts at scale in open source.** Open issues cover multi-column reading order, giant PDFs, GPU and memory leaks, and table structure (Docling #1203/#1283/#1304/#1343; Tesseract #1714; Unstructured #356; Textractor #297).
4. **License uncertainty.** Developers trip over AGPL (for example, GLM-OCR declares Apache-2.0 but hard-depends on PyMuPDF; [issue](https://github.com/zai-org/GLM-OCR/issues/197)). Model licenses with thresholds also change over time (Marker #485).
5. **Opaque, hard-to-forecast pricing.** Pricing mixes credits, modes and add-ons (Extend HN). Google's per-10-page "count" and Datalab's discount-adjusted rate card are other examples. Vendors offer up to $5,000 in migration credits (Reducto, Datalab), which shows switching is costly and contested.
6. **No credible way to compare on your own documents.** Users ask for benchmarks in almost every launch thread (Reducto, Extend, Mistral). Paid "eval" products (Reducto Studio, Extend Evals, Datalab Compare at $15 per 1,000 pages) confirm the need.
7. **Post-OCR plumbing.** Normalizing bounding boxes and outputs across engines is still hand-written glue code ([HN](https://news.ycombinator.com/item?id=48933889)).

### Q2. Which features do customers appear willing to pay for?

Evidence from price ladders, not surveys:
- **Structured extraction over raw OCR.**
  - Azure prebuilt costs $10 per 1,000 pages against $1.50 for Read, about 6.7x.
  - Textract Forms costs $0.05 per page against $0.0015 for text, about 33x.
  - Reducto Extract is $20 per 1,000 pages against $10 for Parse.
- **Harder or "deep" modes.** Reducto Deep Extract ($40/1K), LlamaParse Agentic Plus (25x the Fast tier) and Extend Operator-1 all carry a premium.
- **Finance and identity document packs.** Google charges $0.75 per bank statement and $0.30 per pay slip or W2. Nanonets cites roughly $2 per invoice workflow.
- **Compliance and deployment.** BAA and zero data retention sit on mid tiers (Reducto Growth, Extend Growth, Datalab Team). VPC, on-prem and SSO sit on Enterprise. EU residency is a paid modifier at Datalab (+25%).
- **Evals and schema tooling:** Studio products, prompt-optimization agents and Datalab's paid Compare processor.
- **Packet handling:** split and classify (Reducto Split $20/1K; Google custom splitter $5/1K).
- **Workflow and integrations:** Nanonets Growth adds ERP integrations and approvals.

### Q3. Which open-source libraries can an Apache-2.0 project reuse?

Versions and licenses come from PyPI, GitHub and HF metadata on 2026-12-05.

| Library | Code license | Models / data | Verdict |
|---|---|---|---|
| Docling (+core, parse, ibm-models) 2.156.0 | MIT | Heron layout Apache-2.0; docling-models CDLA-Permissive-2.0 / Apache-2.0; granite-docling Apache-2.0 | **Compatible.** Audit optional OCR extras: tesserocr and nemotron-ocr licenses are **not verified**. |
| PyMuPDF 2.2 (+pymupdf4llm) | AGPL-3.0 or Artifex commercial | n/a | **Incompatible (copyleft).** Do not depend on it. |
| pypdf 7.2.0 | BSD-3-Clause | n/a | Compatible |
| pdfplumber 0.11.11 / pdfminer.six 20260107 | MIT / MIT | n/a | Compatible |
| pypdfium2 5.15.2 | Apache-2.0 or BSD-3-Clause; PDFium BSD-style ([README](https://github.com/pypdfium2-team/pypdfium2)) | n/a | **Compatible.** Ship PDFium and dependency notices with binaries. |
| Tesseract | Apache-2.0 | tessdata Apache-2.0 | Compatible (system dependency) |
| pytesseract 0.3.13 | Apache-2.0 | n/a | Compatible |
| PaddleOCR 3.8.0 (+PaddlePaddle) | Apache-2.0 | PP-OCRv5 and PaddleOCR-VL HF cards Apache-2.0 | **Compatible.** Use official packages only (#17479). |
| RapidOCR 3.10.0 / rapidocr-onnxruntime 1.4.4 | Apache-2.0 | Bundled models are converted PaddleOCR models ([README](https://github.com/RapidAI/RapidOCR)). Upstream is Apache-2.0, but RapidOCR does not state a separate model license. | **Compatible, low risk.** Record model provenance. |
| Marker 2.2.1 / Surya 0.24.1 (and Chandra) | Apache-2.0 (formerly GPL-3.0, per #485) | Modified OpenRAIL-M with $5M (Chandra $2M) revenue/funding thresholds; `surya_layout` HF tag is CC-BY-NC-SA-4.0 | **Risky: non-commercial or thresholded weights.** Do not bundle or default to them. At most, offer an opt-in plugin that the user installs, with a license warning. |
| python-docx 1.2.0 | MIT | n/a | Compatible |
| openpyxl 3.1.5 | MIT | n/a | Compatible |
| Pillow 13.0.0 | MIT-CMU (HPND-style) | n/a | Compatible |
| reportlab 5.1.3 | BSD | n/a | Compatible |
| jsonschema 4.26.0 | MIT | n/a | Compatible |

Other flags:
- **Firecrawl:** AGPL-3.0, so incompatible.
- **MinerU:** Apache-2.0 plus commercial thresholds and a mandatory attribution clause for online services ([LICENSE](https://github.com/opendatalab/MinerU/blob/master/LICENSE.md)), so risky.
- **EasyOCR:** Apache-2.0. **onnxruntime:** MIT. Both compatible.
- **RD-TableBench data:** CC-BY-NC-ND, so do not redistribute it.

### Q4. Which features would differentiate Persistora Extract?

1. **A dependency tree that is permissive end to end, proven in CI.** No AGPL and no thresholded or NC weights by default. Publish an SBOM and a license report per release. This directly addresses the GLM-OCR and Marker problems.
2. **A real deterministic (no-LLM) mode.** Text-layer and coordinate extraction with anchors, regexes, table rules and templates. Same input, same output. It is cheap and auditable for digital PDFs and fixed forms. No reviewed SaaS sells this as a first-class mode.
3. **Grounded, schema-validated output with abstention.** Every field carries its page, bounding box, source span, method (deterministic, local or cloud) and confidence. JSON Schema validation produces explicit `null` or `needs_review` instead of guesses. This is aimed at the hallucination complaint.
4. **Policy-based hybrid routing.** Deterministic first, then local Ollama, then bring-your-own-key cloud. Per-document rules decide what may leave the network (for example, "PII documents never go to cloud"), with cost caps. The Gemini free tier is marked "used to improve our products" while the paid tier is not ([pricing](https://ai.google.dev/gemini-api/docs/pricing)), so routing should enforce paid or zero-data-retention endpoints.
5. **Local evals on the customer's own documents.** A golden-set runner with per-field accuracy, plus adapters for olmOCR-bench, ParseBench and the Omni JSON benchmark. This is the free counterpart to Reducto Studio and Extend Evals.
6. **Transparent cost estimates before each run,** using the published price table in section 6.
7. **Air-gap-ready packaging:** one compose file, offline model bundles, and no telemetry by default.

### Q5. What should NOT be built initially?

- **Training custom OCR or VLM models.** Reuse PaddleOCR, RapidOCR, Tesseract and Docling models.
- **Web crawling and scraping** (Firecrawl's territory, and AGPL).
- **RAG chunking, vector stores and embeddings,** which Unstructured, LlamaIndex and Docling already cover.
- **Form filling, document editing and redaction** (Reducto Edit, Datalab form fill and redaction). These are later upsells.
- **No-code workflow builders, ERP connectors and approvals,** which is Nanonets' space.
- **Audio and video parsing.**
- **A hosted multi-tenant SaaS with SOC 2 and HIPAA programs.** These are expensive. Start self-hosted.
- **Agentic multi-pass "deep extract".** Add it only after the eval harness shows it is needed.
- **Marker, Surya, Chandra, PyMuPDF or MinerU as default dependencies.**
- **Specialty ID and lending verticals** such as tamper and fraud verification.

### Q6. What is the most commercially attractive initial customer segment?

**Engineering teams at regulated mid-market organizations, and the ISVs and system integrators that build for them, processing finance and back-office documents on-prem.** The first targets are invoices, receipts, purchase orders, bank statements and standard forms in finance, insurance, healthcare administration, legal and EU firms.

Reasoning:
1. These documents have published prices to beat:
   - Azure prebuilt: $10 per 1,000 pages.
   - Textract AnalyzeExpense: $0.01 per page.
   - Google invoice parser: $0.10 per document of up to 10 pages; bank statement parser: $0.75 per document.
   - Nanonets: about $2 per invoice workflow.
2. They are form-like, so the deterministic and validation modes add the most value.
3. Privacy-bound buyers face Enterprise-only on-prem offerings or Azure's $8,640+ per year disconnected commitments plus approval, and Persistora removes that barrier.
4. Developers can adopt the open-source product bottom-up, and the vendor's own price ladders show organizations pay for SSO, audit, SLAs, BAAs and evals. Those are natural commercial add-ons (support, enterprise edition, review UI).

AI-native startups are a weaker first target: SaaS vendors court them with startup programs and free credits (Reducto, Datalab), and they rarely need air-gapped deployment.

---

## 6. Pricing reference for unit economics

All prices are USD list prices as published on 2026-12-05.

### 6.1 Per-page document APIs

| Provider / API | Published price | Source |
|---|---|---|
| AWS Textract DetectDocumentText | $0.0015/page (first 1M/mo); $0.0006 (>1M) | https://aws.amazon.com/textract/pricing/ |
| AWS Textract AnalyzeDocument – Tables | $0.015/page; $0.010 (>1M) | same |
| AWS Textract AnalyzeDocument – Forms | $0.05/page; $0.04 (>1M) | same |
| AWS Textract AnalyzeDocument – Tables+Forms | $0.065/page; $0.050 (>1M) | same (pricing example 4) |
| AWS Textract AnalyzeExpense | $0.01/page; $0.008 (>1M) | same |
| Azure DI Read (S0, East US) | $1.50/1K pages (0–1M); $0.60/1K (>1M) | https://prices.azure.com/api/retail/prices |
| Azure DI Prebuilt (Layout, Invoice, etc.) | $10/1K pages | same |
| Azure DI Custom extraction | $30/1K pages | same |
| Google Document AI Enterprise OCR | $1.50/1K pages (to 5M); $0.60/1K (>5M) | https://cloud.google.com/document-ai/pricing |
| Google Form Parser | $30/1K pages (to 1M); $20/1K (>1M) | same |
| Google Layout Parser | $10/1K pages | same |
| Google Invoice parser | $0.10 per count (1 count = up to 10 pages) | same |
| Mistral OCR 4.1 | $4/1K pages; $5/1K annotated pages | https://docs.mistral.ai/models/ocr-4-1 |
| Mistral OCR batch | $2/1K pages | https://mistral.ai/news/ocr-4 |

*Textract caveat:* the page quotes US West (Oregon). The same values appear in AWS's price feed for US East, but I did not verify the per-SKU mapping for US East.

### 6.2 LLM tokens (per 1M tokens, standard tier)

| Provider | Model ID (as provider names it) | Tier | Input | Output | Source |
|---|---|---|---|---|---|
| OpenAI | `gpt-6-luna` | Small/cheap ("most efficient… high-volume") | $0.10 | $0.50 | https://developers.openai.com/api/docs/models/gpt-6-luna |
| OpenAI | `gpt-6.1-terra` | Fast/efficient, visual reasoning | $1.00 | $5.00 | https://developers.openai.com/api/docs/models/gpt-6.1-terra |
| OpenAI | `gpt-6.2-sol` | Mid-tier ("balance intelligence and cost") | $2.00 | $10.00 | https://developers.openai.com/api/docs/models/gpt-6.2-sol |
| Anthropic | `claude-haiku-5-5` | Haiku | $0.10 (prompts ≤100K tokens); $0.50 (>100K) | $0.50; $2.50 (>100K) | https://platform.claude.com/docs/en/about-claude/pricing |
| Anthropic | `claude-sonnet-5-5` | Sonnet | $2.00 | $10.00 | same |
| Google | `gemini-3.5-flash-lite` | Flash-Lite (recommended "Fastest") | $0.30 | $2.50 | https://ai.google.dev/gemini-api/docs/pricing |
| Google | `gemini-3.1-flash-lite` | Older Flash-Lite | $0.25 (text/image/video) | $1.50 | same |
| Google | `gemini-3.8-flash` | Latest "Flash"-named model | $0.75 through 2026-12-31, then $1.50 | $3.75, then $7.50 | same |
| Google | `gemini-4-hydrogen` | Gemini 4 fast, cost-efficient tier | $1.50 | $7.50 | same; https://ai.google.dev/gemini-api/docs/choosing-a-model |

Notes on the LLM table:
- **Batch discounts:**
  - OpenAI Batch and Flex are 50% of Standard.
  - Anthropic Batch is 50% off.
  - Gemini batch: Flash-Lite 3.5 is $0.15 input and $1.25 output; Hydrogen is $0.75 and $3.75.
- **Long-context surcharges:** OpenAI prompts over 272K tokens pay 2x input and 1.5x output. Claude Haiku 5.5 prompts over 100K tokens pay higher rates.
- **Tokenizer:** Anthropic notes that Claude 4.7 and later models produce about 30% more tokens for the same text.
- **Thinking tokens** are billed as output at Gemini.
- **Current recommended cheap model IDs:**
  - OpenAI: `gpt-6-luna` (cheap) and `gpt-6.2-sol` (mid).
  - Anthropic: `claude-haiku-5-5` and `claude-sonnet-5-5`.
  - Google: `gemini-3.5-flash-lite` and `gemini-4-hydrogen`. The Gemini 4 line no longer uses "Flash" names, and the models page calls `gemini-3.8-flash` a previous-generation Flash model.

### 6.3 Illustrative LLM cost per 1,000 pages

**Assumption, not measured:** 1,500 input and 400 output tokens per page, covering OCR text or image, schema and prompt. Real token counts vary by provider image tokenization and reasoning effort.

| Model | Cost per 1,000 pages |
|---|---|
| `gpt-6-luna` and `claude-haiku-5-5` | about $0.35 |
| `gemini-3.5-flash-lite` | about $1.45 |
| `gemini-3.8-flash` (2026 price) | about $2.63 |
| `gemini-4-hydrogen` | about $5.25 |
| `gpt-6.2-sol` and `claude-sonnet-5-5` | about $7.00 |

For comparison: Mistral OCR is $4, Azure prebuilt is $10, Reducto Extract is $20, and Extend Extract Performance is $30 plus $10 parse, all per 1,000 pages.

---

## 7. Not verified / open questions

- **Reddit:** no threads could be read, because the tooling was blocked.
- **AWS Textract:** US East per-SKU prices (only US West examples are on the page). Whether any self-hosted Textract option exists.
- **Azure:** the pricing page shows placeholders; I used Retail Prices API meters instead. The mapping of disconnected tier names to page volumes is not confirmed.
- **Google:** whether the free first 1,000 Enterprise OCR pages reset monthly.
- **Mistral:** open-weight availability of Mistral OCR, and self-hosted pricing.
- **Nanonets:** OCR model licenses, and complaints about the Nanonets platform.
- **Pricing gaps:** LlamaExtract per-page credits. Firecrawl's exact base cost for PDF pages (the pricing page and docs word it differently).
- **Docling:** licenses of the tesserocr and nemotron-ocr extras, and which model Docling's extraction feature uses.
- **Reducto:** SOC 2 status.
- **OmniAI:** the current results page, which now redirects off-domain.

---

## 8. Sources (Accessed: 2026-12-05)

**Vendor pricing/docs:** https://reducto.ai/pricing · https://reducto.ai/blog/rd-tablebench · https://www.extend.ai/pricing · https://www.firecrawl.dev/pricing · https://docs.firecrawl.dev/billing · https://unstructured.io/pricing · https://www.datalab.to/pricing · https://www.llamaindex.ai/pricing · https://nanonets.com/pricing · https://idp-leaderboard.org/ · https://aws.amazon.com/textract/pricing/ · https://docs.aws.amazon.com/textract/latest/dg/limits-document.html · https://azure.microsoft.com/en-us/pricing/details/ai-document-intelligence/ · https://prices.azure.com/api/retail/prices · https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/containers/disconnected · https://cloud.google.com/document-ai/pricing · https://docs.mistral.ai/models/ocr-4-1 · https://mistral.ai/news/ocr-4 · https://mistral.ai/pricing · https://developers.openai.com/api/docs/pricing · https://developers.openai.com/api/docs/models · https://developers.openai.com/api/docs/models/gpt-6-luna · https://developers.openai.com/api/docs/models/gpt-6.2-sol · https://developers.openai.com/api/docs/models/gpt-6.1-terra · https://platform.claude.com/docs/en/about-claude/pricing · https://platform.claude.com/docs/en/about-claude/models/overview · https://ai.google.dev/gemini-api/docs/pricing · https://ai.google.dev/gemini-api/docs/models · https://ai.google.dev/gemini-api/docs/choosing-a-model · https://docling-project.github.io/docling/_generated/examples/extraction/

**Repositories / registries:** https://github.com/docling-project/docling · https://github.com/docling-project/docling/blob/main/pyproject.toml · https://github.com/datalab-to/marker · https://github.com/datalab-to/surya · https://github.com/datalab-to/chandra · https://github.com/PaddlePaddle/PaddleOCR · https://github.com/tesseract-ocr/tesseract · https://github.com/tesseract-ocr/tessdata_best · https://github.com/Unstructured-IO/unstructured · https://github.com/firecrawl/firecrawl · https://github.com/firecrawl/firecrawl/blob/main/SELF_HOST.md · https://github.com/run-llama/llama_cloud_services · https://github.com/run-llama/liteparse · https://github.com/NanoNets/docstrange · https://github.com/RapidAI/RapidOCR · https://github.com/pypdfium2-team/pypdfium2 · https://github.com/opendatalab/MinerU/blob/master/LICENSE.md · https://github.com/opendatalab/OmniDocBench · https://github.com/allenai/olmocr/blob/main/olmocr/bench/README.md · https://github.com/getomni-ai/benchmark · https://pypi.org/project/docling/ · https://pypi.org/project/pymupdf/ · https://pypi.org/project/pypdf/ · https://pypi.org/project/pdfplumber/ · https://pypi.org/project/pdfminer.six/ · https://pypi.org/project/pypdfium2/ · https://pypi.org/project/pytesseract/ · https://pypi.org/project/paddleocr/ · https://pypi.org/project/rapidocr/ · https://pypi.org/project/rapidocr-onnxruntime/ · https://pypi.org/project/marker-pdf/ · https://pypi.org/project/surya-ocr/ · https://pypi.org/project/python-docx/ · https://pypi.org/project/openpyxl/ · https://pypi.org/project/pillow/ · https://pypi.org/project/reportlab/ · https://pypi.org/project/jsonschema/ · https://huggingface.co/docling-project/docling-layout-heron · https://huggingface.co/docling-project/docling-models · https://huggingface.co/ibm-granite/granite-docling-258M · https://huggingface.co/datalab-to/surya_layout · https://huggingface.co/datalab-to/chandra · https://huggingface.co/PaddlePaddle/PP-OCRv5_server_det · https://huggingface.co/PaddlePaddle/PaddleOCR-VL · https://huggingface.co/nanonets/Nanonets-OCR2-3B · https://huggingface.co/datasets/llamaindex/ParseBench · https://huggingface.co/datasets/allenai/olmOCR-bench · https://huggingface.co/datasets/reducto/rd-tablebench

**GitHub issues:** docling #1283, #1304, #1343, #1203, #1023, #287 · marker #919, #960, #583, #988, #485 · PaddleOCR #11859, #14979, #16823, #17479 · tesseract #1714, #2263 · unstructured #356, #2467, #3718, #3982 · firecrawl #2350, #948, #902 · llama_cloud_services #588, #151, #115 · amazon-textract-textractor #297, #388 · azure-sdk-for-python #34687, #36765 · zai-org/GLM-OCR #197 (all URLs are linked inline above).

**Hacker News:** https://news.ycombinator.com/item?id=43282905 · https://news.ycombinator.com/item?id=49288889 · https://news.ycombinator.com/item?id=49291741 · https://news.ycombinator.com/item?id=44356799 · https://news.ycombinator.com/item?id=47204996 · https://news.ycombinator.com/item?id=45529628 · https://news.ycombinator.com/item?id=39443972 · https://news.ycombinator.com/item?id=44287043 · https://news.ycombinator.com/item?id=44642592 · https://news.ycombinator.com/item?id=48114034 · https://news.ycombinator.com/item?id=43721303 · https://news.ycombinator.com/item?id=42316447 · https://news.ycombinator.com/item?id=48933889 · https://news.ycombinator.com/item?id=42032968
