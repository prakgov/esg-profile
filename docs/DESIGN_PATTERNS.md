# Design Patterns

Tracks the design patterns used across the `esg-profile` codebase, why each was chosen, and where it's applied. Update this file whenever a new pattern is introduced or an existing one is reworked — do not let it drift from the code.

## Format for each entry

```
## <Pattern name>
- **Where:** <file(s)/module(s)>
- **Why:** <problem it solves in this codebase>
```

## Registry of strategies
- **Where:** `STAGES` in `src/esg_profile/stages.py`, run by `src/esg_profile/runner.py`
- **Why:** every stage is a `Stage` with the same `run(context)` signature, held in one ordered tuple. The CLI, `run all` and `--help` all read that tuple, so adding a stage means replacing one entry, not editing the runner.

## Chain of responsibility
- **Where:** `load_secrets` in `src/esg_profile/secrets.py`
- **Why:** environment, `.env` and Azure Key Vault are asked in turn until one has the secret. Stages don't know where a secret came from, so moving from a laptop to CI or the cloud needs no code change.

## Dependency injection
- **Where:** `StageContext` in `src/esg_profile/stages.py`, and the `load_secrets` argument of `run_stages` in `src/esg_profile/runner.py`
- **Why:** stages receive their settings, secrets and database connection instead of creating them, so tests can pass a temporary database and fake stages, and a stage only sees the secrets it declared.

## Ports and adapters
- **Where:** `CompanyListSource` in `src/esg_profile/ports.py`, implemented by `KaggleCompanyList` in `src/esg_profile/adapters/kaggle/company_list.py` and connected in `_run_forbes` in `src/esg_profile/stages.py`
- **Why:** parsing and selection in `src/esg_profile/forbes.py` never see Kaggle or DuckDB. If the dataset disappears, a new adapter that returns the same `Snapshot` replaces it.
