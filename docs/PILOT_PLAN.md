# Pilot Plan: end-to-end ESG pipeline for the top 3 Forbes 2026 companies (FY2023-2025)

The work plan for the pilot. The decisions behind it are in [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md) (mainly [DD-012][dd012] to [DD-016][dd016]); each implementation step is tracked as a GitHub issue (see [Issues](#issues)).

- [Context](#context)
- [Pipeline](#pipeline)
- [Key design points](#key-design-points)
- [Dependencies](#dependencies)
- [Issues](#issues)
- [Verification](#verification)

<hr>

## Context
The repo has a detailed design ([RESEARCH.md](RESEARCH.md), [ARCHITECTURE.md](ARCHITECTURE.md), [DD-001][dd001] to [DD-011][dd011]). Before scaling to 100 companies, we build a **thin, fully dynamic slice** that runs every pipeline stage once on real data: Forbes list → tickers → financials and prices → reports → extraction → scoring → Gold → Streamlit ([DD-012][dd012]). **No company names or tickers in code or config.** Only `top_n = 3` and the year window are configurable.

Agreed decisions:
- **Companies:** the top 3 of the **Forbes Global 2000 2026** list; the full study also uses the 2026 list ([DD-012][dd012]).
- **Data window:** **FY2023-FY2025**, the same years for reports, financials and stock prices ([DD-008][dd008]). FY2026 reports don't exist yet.
- **Forbes source:** the Kaggle dataset, downloaded with `kagglehub` ([DD-013][dd013]). It selects companies only; its profit column lost its minus signs and is not used ([DD-021][dd021]).
- **Report search:** **SerpApi** free plan ([DD-014][dd014]).
- **Market data:** **yfinance**, for financials and daily prices, behind a provider adapter ([DD-009][dd009]).
- **Extraction:** small LLM extraction on **Azure AI Foundry** (free student tier) ([DD-010][dd010], [DD-016][dd016]).
- **What the pilot proves:** that the pipeline works. With 3 companies × 3 years, the dashboard shows data, not correlation results.

## Pipeline
```mermaid
flowchart LR
  K[Kaggle Forbes 2026 CSV] -->|snapshot + checksum| B1[(bronze.forbes_list)]
  B1 -->|top_n by rank| S1[(silver.companies)]
  S1 -->|yfinance Search + info| S2[(silver.company_identifiers<br/>ticker, website, status)]
  S2 -->|yfinance| B2[(bronze.prices / bronze.financials)]
  S2 -->|SerpApi: site:domain sustainability report YEAR pdf| R[data/raw/reports/sha256.pdf]
  R --> B3[(bronze.reports)]
  B3 -->|pdfplumber| S3[(silver.report_pages)]
  S3 -->|keyword/GRI retrieval → Azure LLM → validate quote on page| S4[(silver.kpi_values + lineage)]
  B2 --> S5[(silver.prices / silver.financials)]
  S4 -->|disclosure rubric 0-5| G1[(gold.kpi_scores / gold.esg_scores)]
  S5 --> G2[(gold.company_year)]
  G1 --> G2
  G2 --> D[Streamlit dashboard]
```

## Key design points
- **Config (no hard-coding, [DD-012][dd012]):** follows the layout in [ARCHITECTURE.md](ARCHITECTURE.md#recommended-project-structure): `configs/`, `data/`, `sql/`, `tests/` and `src/` all sit at the repo root.
  - `configs/default.toml` holds `top_n`, `fiscal_years = [2023, 2024, 2025]`, the LLM deployment name, prompt version and paths.
  - `configs/kpi_mapping.toml` holds the pilot KPI subset (id, pillar, GRI code, keywords).
  - Relative paths resolve against the repo root, not the current directory, so the CLI behaves the same wherever it runs.
  - Secrets (`KAGGLE_API_TOKEN`, `SERP_API_KEY`, `AZURE_OPENAI_*`) are looked up in environment variables, then `.env` at the repo root, then Azure Key Vault, using `pydantic-settings` ([DD-018][dd018]). A committed `.env.example` lists them without values. Each stage declares and checks only the secrets it needs, so offline work needs no keys.
- **Ports and adapters ([DD-011][dd011], kept proportional):**
  - Ports are `typing.Protocol` interfaces: `CompanyListSource`, `MarketData`, `ReportSearch`, `Extractor`.
  - Adapters: `kaggle/`, `yfinance/`, `serpapi/`, `azure_llm/`, `duckdb/`.
  - Only the folders the pilot needs are created.
- **Storage ([DD-001][dd001], [DD-002][dd002], [DD-003][dd003]):** DuckDB (`data/warehouse.duckdb`) with Bronze, Silver and Gold schemas, plus a `meta` schema for pipeline bookkeeping; PDFs on local disk named by SHA-256, with the checksum recorded in DuckDB. Schema SQL lives in `sql/<layer>/` and is applied idempotently (`CREATE ... IF NOT EXISTS`).
- **Run tracking:** `meta.pipeline_runs` records every stage run: `run_id`, `stage`, `started_at` and `finished_at` (UTC), `status` (`running` / `succeeded` / `failed`) and `error`, keyed on `(run_id, stage)`. A missing secret is recorded as `failed`; broken configuration is written to `data/logs/esg-profile.log`, because the database location may be unknown ([DD-019][dd019]). Created in issue 0.
- **Ticker resolution, which fails loudly ([DD-015][dd015]):**
  - Run `yf.Search(forbes_name)` and keep only `EQUITY` quotes.
  - Prefer a listing on the exchange of the Forbes company's home country.
  - If exactly one candidate passes, mark it `resolved`. Otherwise store all candidates with status `needs_review` and stop that company.
  - Website comes from `Ticker.info["website"]`.
- **Report discovery ([DD-014][dd014]):**
  - SerpApi query: `"{name}" sustainability report {FY} filetype:pdf`, first restricted to `site:{domain}`, then a fallback without the site restriction.
  - Validation: the file starts with `%PDF`, and its first pages mention the company name and the year. The SHA-256 of the file becomes its filename and key.
  - Every query and response is cached in Bronze, so reruns cost no quota.
- **Financials ([DD-008][dd008], [DD-009][dd009]):**
  - From yfinance: revenue (sales), net income (profit) and total assets, per fiscal year.
  - Market value = closing price at fiscal year end × shares outstanding.
  - Each company's fiscal-year-end month is stored so ESG and financial periods line up.
  - **Risk:** yfinance usually returns only the last ~4 annual statements. As of 2026-11 that should still include FY2023, but it's at the edge. Missing years are recorded as missing, never filled in, and if FY2023 is missing the run logs a loud warning. If yfinance runs short, the fallback is the OpenBB adapter ([DD-009][dd009]), as a follow-up issue.
- **Extraction ([DD-004][dd004], [DD-010][dd010], [DD-016][dd016]):**
  - Parse text locally with `pdfplumber`. **No OCR** in the pilot: pages with no text are flagged and skipped.
  - For each KPI, pick the top-k pages by keyword and GRI code. Send them to the Azure LLM through LangChain's `AzureChatOpenAI` with structured (Pydantic) output.
  - Validation: the quote the LLM returns must appear on the cited page. Otherwise status is `unvalidated`.
  - Lineage stored per value: checksum, page, quote, confidence, model, prompt version, status.
  - Results are cached by (checksum, KPI, prompt version).
- **Pilot KPIs (9, [DD-016][dd016]):**
  - E: CO₂ emissions (GRI 305), energy consumption (302), renewable energy % (302).
  - S: workforce diversity (405), turnover (401), training hours (404).
  - G: board diversity (405-1), anti-corruption (205), executive pay linked to ESG (2-19).
- **Scoring ([DD-005][dd005], [DD-016][dd016]):**
  - Use the existing 0-5 rubric in [RESEARCH.md](RESEARCH.md#esg-score-based-on-gri-based-esg-kpis).
  - Pillar score = equal-weight mean of its KPI scores; overall score = mean of the three pillars.
  - Disclosure quality and performance are kept in separate columns.
  - **Open:** rubric level 5 includes "positive performance", which conflicts with [DD-005][dd005]. Resolve before issue 7 (see [Open Decisions](RESEARCH.md#open-decisions)).
- **Idempotency ([DD-001][dd001]):**
  - Every table has natural keys, e.g. `(ticker, date)` and `(checksum, kpi_id, prompt_version)`. Writes are upserts.
  - All timestamps are UTC, with `run_id` and `ingested_at`.
  - Bronze is append-only. Silver and Gold are rebuilt from it.
- **CLI (Typer):** `esg-profile run <stage>` and `esg-profile run all`. Stages: `forbes`, `identifiers`, `market`, `reports`, `extract`, `score`, `gold`. `run all` stops at the first failure. Exit codes: 0 success, 1 stage failed, 2 usage, config or missing-secret error. The dashboard ([DD-007][dd007]) runs with `streamlit run …/dashboard/app.py`.
- **Scripted only ([DD-011][dd011]):** no notebooks; exploration goes through the CLI or `scripts/`.

## Dependencies
- **Runtime:** `duckdb`, `typer`, `yfinance`, `kagglehub`, `httpx`, `pdfplumber`, `langchain-openai`, `pydantic`, `pydantic-settings`, `streamlit`, `plotly`, `pandas`, `azure-identity`, `azure-keyvault-secrets`.
- **Dev:** `pytest`, `ruff`, `mypy`, `cosmic-ray` (mutation testing, [DD-020][dd020]).
- SerpApi is called directly with `httpx` against its documented REST endpoint, so it needs no SDK.

## Issues
One branch and PR per issue. Each issue starts with failing tests (TDD) and updates [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md) and [DESIGN_PATTERNS.md](DESIGN_PATTERNS.md) in the same change.

| # | Issue | Main decisions |
|---|---|---|
| 0 | [#1](https://github.com/prakgov/esg-profile/issues/1) Foundations: `.gitignore`, `.gitattributes`, dependencies, pytest/ruff/mypy, config, DuckDB setup with `meta.pipeline_runs`, Typer CLI skeleton | [DD-001][dd001], [DD-002][dd002], [DD-011][dd011], [DD-012][dd012] |
| 1 | [#2](https://github.com/prakgov/esg-profile/issues/2) Forbes ingest: Kaggle adapter → `bronze.forbes_list` → `silver.companies` (top N) | [DD-012][dd012], [DD-013][dd013], [DD-021][dd021] |
| 2 | [#3](https://github.com/prakgov/esg-profile/issues/3) Identifier resolution: tickers and websites, with the `needs_review` path | [DD-015][dd015] |
| 3 | [#4](https://github.com/prakgov/esg-profile/issues/4) Market data: yfinance adapter → prices and financials, Bronze → Silver | [DD-008][dd008], [DD-009][dd009] |
| 4 | [#5](https://github.com/prakgov/esg-profile/issues/5) Report discovery: SerpApi adapter, PDF download and validation → `bronze.reports` | [DD-003][dd003], [DD-014][dd014] |
| 5 | [#6](https://github.com/prakgov/esg-profile/issues/6) Parse and retrieve: `silver.report_pages` and evidence selection per KPI | [DD-010][dd010], [DD-016][dd016] |
| 6 | [#7](https://github.com/prakgov/esg-profile/issues/7) LLM extraction and validation: `silver.kpi_values` with lineage | [DD-004][dd004], [DD-010][dd010], [DD-016][dd016] |
| 7 | [#8](https://github.com/prakgov/esg-profile/issues/8) Scoring: `gold.kpi_scores`, `gold.esg_scores` | [DD-005][dd005], [DD-016][dd016] |
| 8 | [#9](https://github.com/prakgov/esg-profile/issues/9) Gold and dashboard: `gold.company_year` and the Streamlit page | [DD-007][dd007], [DD-008][dd008] |

## Verification
- `uv run pytest`: unit tests for ticker selection, the scoring rubric, quote validation, return/volatility/drawdown math, and fiscal-year alignment. Integration tests use in-memory DuckDB and recorded fixtures (yfinance and SerpApi JSON, a 2-page PDF). Tests never call the network.
- `uv run ruff check` and `uv run mypy src`.
- An end-to-end `uv run esg-profile run all` with real keys. Then check with read-only `LIMIT` queries:
  - 3 companies resolved
  - prices for 2023-01-01 to 2025-12-31
  - financials for FY2023-2025, with any gaps logged
  - up to 9 reports (3 companies × 3 years)
  - 9 KPIs × company-year in `gold.kpi_scores`
- Run the same command again: row counts must not change, and no new SerpApi or LLM calls should be made (cache hits are logged).
- `uv run streamlit run src/esg_profile/dashboard/app.py`, then check the page manually.
- Before the real run: confirm the Azure quota and model deployment (an open item in [RESEARCH.md](RESEARCH.md#open-decisions)), and estimate the LLM cost (expected €0 on the student credit).

[dd001]: DESIGN_DECISIONS.md#dd-001-medallion-bronzesilvergold-architecture-for-storage
[dd002]: DESIGN_DECISIONS.md#dd-002-duckdb-as-the-analytical-database
[dd003]: DESIGN_DECISIONS.md#dd-003-object-storage-azure-blob--local-separate-from-the-relational-database
[dd004]: DESIGN_DECISIONS.md#dd-004-llm-assisted-extraction-with-a-validation-loop-not-direct-parsing
[dd005]: DESIGN_DECISIONS.md#dd-005-separate-disclosure-quality-from-performance-in-the-data-model
[dd007]: DESIGN_DECISIONS.md#dd-007-streamlit-for-the-dashboard
[dd008]: DESIGN_DECISIONS.md#dd-008-corporate-financial-performance-as-the-primary-dataset-2023-2025
[dd009]: DESIGN_DECISIONS.md#dd-009-openbb-mcp-server-and-yfinance-behind-a-provider-adapter
[dd010]: DESIGN_DECISIONS.md#dd-010-free-tier-llm-and-ocr-extraction-on-an-azure-ai-foundry-student-account
[dd011]: DESIGN_DECISIONS.md#dd-011-layered-python-package-with-ports-and-adapters
[dd012]: DESIGN_DECISIONS.md#dd-012-dynamic-pilot-on-the-forbes-2026-list-with-the-full-study-moving-to-2026
[dd013]: DESIGN_DECISIONS.md#dd-013-forbes-2026-list-from-kaggle-downloaded-with-kagglehub
[dd014]: DESIGN_DECISIONS.md#dd-014-serpapi-for-sustainability-report-discovery
[dd015]: DESIGN_DECISIONS.md#dd-015-runtime-ticker-and-website-resolution-with-a-human-review-stop
[dd016]: DESIGN_DECISIONS.md#dd-016-pilot-extraction-text-layer-only-keyword-and-gri-retrieval-nine-kpis
[dd018]: DESIGN_DECISIONS.md#dd-018-secrets-from-the-environment-env-then-azure-key-vault
[dd019]: DESIGN_DECISIONS.md#dd-019-typer-cli-with-every-stage-run-recorded
[dd020]: DESIGN_DECISIONS.md#dd-020-test-at-the-cli-boundary-and-check-the-tests-with-mutations
[dd021]: DESIGN_DECISIONS.md#dd-021-forbes-list-as-a-selection-source-only-pinned-by-version-without-its-profits
