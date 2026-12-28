# Company Sustainability Profile: ESG Evaluation and Stock Performance Insights

[![CI](https://github.com/prakgov/esg-profile/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/prakgov/esg-profile/actions/workflows/ci.yml)

## Overview
This project evaluates the sustainability profiles of the world's largest public companies (Forbes Global 2000) and tests whether their ESG (Environmental, Social and Governance) scores are associated with **corporate financial performance** (primary: sales, profit, assets and market value) and **stock performance** (secondary: returns, volatility and drawdowns) over 2023-2025.

ESG scores are built from Tekmon's 25 ESG KPIs, mapped to the GRI Standards and extracted from company sustainability reports with an LLM-assisted, evidence-validated pipeline. The results are shown in a Streamlit dashboard.

**Research question:** Does value creation that is reported in line with GRI-based ESG KPIs go together with resilient performance and sustained growth (H<sub>A</sub>), or does economic growth occur regardless of ESG reporting (H<sub>0</sub>)? Results are reported as associations, not causal claims. The full problem statement, hypotheses, scope and methodology are in [RESEARCH.md](docs/RESEARCH.md).

- [Project Status](#project-status)
- [Documentation](#documentation)
- [Quickstart](#quickstart)
- [Repository Layout](#repository-layout)
- [Tools and Technologies](#tools--technologies)
- [License](#license)

<hr>

## Project Status
**Pilot in progress.** The pilot is a thin end-to-end slice that runs every pipeline stage once on real data before scaling to the full top 100:

- **Companies:** the top 3 of the Forbes Global 2000 2026 list, selected at runtime. No company names or tickers are hard-coded; only the number of companies and the year window are configurable.
- **Period:** fiscal years 2023-2025 for sustainability reports, financials and stock prices.
- **Pipeline:** Forbes list → ticker and website resolution → financials and stock prices → sustainability report discovery → KPI extraction and validation → ESG scoring → analysis-ready tables → dashboard.
- **Purpose:** to prove the pipeline works. Three companies are too few for statistical conclusions, so the pilot dashboard shows data, not correlation results.

The work plan and its issues are in [PILOT_PLAN.md](docs/PILOT_PLAN.md). The decisions behind the pilot are logged in [DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md), and decisions still open are tracked in [RESEARCH.md "Open Decisions"](docs/RESEARCH.md#open-decisions).

<hr>

## Documentation

| Document | What it covers |
|---|---|
| [PILOT_PLAN.md](docs/PILOT_PLAN.md) | Pilot work plan: pipeline, key design points, dependencies, the GitHub issues for each step, and verification |
| [RESEARCH.md](docs/RESEARCH.md) | Background, problem statement, hypotheses, scope and constraints, open decisions, and the full methodology (data acquisition, KPI structure, extraction, ESG scoring, analysis workflow) |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Mermaid diagrams of the high-level architecture and each pipeline, plus the recommended project structure and its guidelines |
| [DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md) | Educational, ADR-style log of every design decision: context, alternatives, concepts and trade-offs |
| [DESIGN_PATTERNS.md](docs/DESIGN_PATTERNS.md) | Design patterns used in the code, where and why |
| [KPI_Breakdown.md](docs/KPI_Breakdown.md) | Tekmon's 25 ESG KPIs mapped to GRI Standards |

<hr>

## Quickstart
> The foundations (configuration, database, run tracking, CLI) and the `forbes` stage (company list) work today. The other pipeline stages are placeholders that fail with "not implemented yet" until their pilot issues are done.

Requirements: Python 3.13+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync                          # install dependencies
uv run esg-profile --help        # list the pipeline stages
uv run esg-profile run <stage>   # run one stage
uv run esg-profile run all       # run every stage, stopping at the first failure
```

Exit codes: `0` success, `1` a stage failed, `2` usage, configuration or missing-secret error. Every stage run is recorded in the `meta.pipeline_runs` table, and everything is logged to `data/logs/esg-profile.log`.

**Secrets** are looked up in this order: environment variables, a local `.env` file, then Azure Key Vault. Copy [.env.example](.env.example) to `.env`, then either fill in the keys or set only `AZURE_KEY_VAULT_URL` and sign in with `az login`. A stage asks only for the secrets it needs. See [DD-018](docs/DESIGN_DECISIONS.md#dd-018-secrets-from-the-environment-env-then-azure-key-vault).

**Checks:** every pull request must pass security (CodeQL), lint, format, type and test checks in [CI](.github/workflows/ci.yml) before it can reach `main`. See [DD-022](docs/DESIGN_DECISIONS.md#dd-022-ci-on-every-pull-request-and-a-protected-main).

Planned for the pilot: a Streamlit command to open the dashboard.

<hr>

## Repository Layout

```text
esg-profile/
├── .github/           # CI workflow and Dependabot settings
├── README.md          # Project overview and usage (this file)
├── pyproject.toml     # uv project definition
├── configs/           # Run configuration and the KPI subset (no secrets)
├── docs/              # Research, architecture, design decisions and patterns, KPI mapping
├── sql/               # Table definitions per layer
├── tests/             # Unit and integration tests
└── src/esg_profile/   # Python package
```

The full target structure, and the reasoning behind it, are in [ARCHITECTURE.md "Recommended Project Structure"](docs/ARCHITECTURE.md#recommended-project-structure) and [DD-011](docs/DESIGN_DECISIONS.md#dd-011-layered-python-package-with-ports-and-adapters).

<hr>

## Tools & Technologies
- Languages: **Python** and **SQL**
    - **Python** - for data acquisition, ingestion, processing, analysis and visualisation
    - **DuckDB** - for relational database management and data storage
- Storage: **Azure Blob Storage** or **Local Storage**
    - **Azure Blob Storage** - for object storage of PDF reports
- Data Sources:
    - **Forbes Global 2000 dataset (2026 list, via Kaggle)** - for top 100 companies (top 3 in the pilot)
    - **SerpApi** - web search API for finding sustainability report PDFs
    - **OpenBB MCP Server** - for historical stock price data and corporate financials
    - **yfinance** - unofficial Yahoo Finance API for Python, for corporate financials and historical stock prices (temporary solution)
    - **Company sustainability reports** - PDFs collected through automated web search
- Visualization:
    - **Streamlit** - for dashboard visualisation
- AI/ML:
    - **Azure AI Foundry (student account)** - for free LLM and OCR extraction
    - **LangChain** - for LLM-assisted feature extraction and validation
    - Feature Extraction - PDF Parsing, OCR, Semantic Search
- Diagramming:
    - **Mermaid** - for architecture and workflow visualisation
- ESG Reporting Framework:
    - **GRI Standards** - for ESG reporting framework and KPI mapping

See [DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md) for why each tool was chosen over its alternatives.

<hr>

## License
Licensed under the GNU General Public License v3.0. See [LICENSE](LICENSE).
