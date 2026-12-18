# CareShield Insurance – Enterprise Data Architecture (CSCI-GA.2433, Fall 2026)

Team: Minghao Zhang, Qingyi Xu. Supplemental cancer insurance; synthetic customer data, real public health data.

| Part | Content | Where |
|---|---|---|
| I | Conceptual model (ER diagrams, business rules) | `part1/` |
| II | Logical schema, data lake, data quality, Supabase | `sql/01`–`06`, `lake/`, `gen/`, `logical_model/`, `supabase/` |
| III | Physical design, use cases, ML models, BigQuery ML | `sql/07`–`09`, `physical/`, `usecases/`, `ml/`, `cloud/`, `architecture/` |
| IV | Workflow application (Flask + SQLAlchemy ORM), data-driven pipeline with re-training | `src/`, `sql/10_app_pipeline.sql`, `scripts/`, `tests/`, `.github/workflows/` |
| Reports | Parts I–IV (Word) | `docs/reports/`, `report/` |

## Run it (local PostgreSQL 16 or Supabase)

```bash
pip install -r requirements.txt
export PGURL=postgresql://postgres:postgres@localhost:5432/careshield            # empty database
export CARESHIELD_DB_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/careshield
export PYTHONPATH=src
bash scripts/setup_db.sh                       # sql/01-10 and the business-rule tests
python -m careshield_pipeline run              # first run: seed corpus, document model v1, risk models, forecast
flask --app careshield_app run                 # http://127.0.0.1:5000
python scripts/demo_drift.py                   # new partner-lab reports -> drift -> labels -> re-training
pytest -q                                      # offline tests; end-to-end tests when CARESHIELD_DB_URL is set
```

Pipeline modes: `python -m careshield_pipeline run [--force]` (cron / scheduler), `watch` (file events in
`lake/documents/inbox/` and `lake/curated/`), the *Run pipeline now* button on `/ops`, and the scheduled
GitHub Actions workflow `.github/workflows/pipeline.yml` (Supabase). `selftest` re-computes the model
metrics without a database.

## Layout of `src/`

* `careshield_core/` – settings, SQLAlchemy engine and session, ORM mapping of the schema
* `careshield_pipeline/` – change detection (`catalog`), document text and rules (`textextract`),
  document model M4 (`doc_model`), risk models M1–M3 (`risk_models`), model registry (`registry`),
  orchestrator (`run`), file watcher (`watch`)
* `careshield_app/` – Flask blueprints (customer, staff, operations), services (quoting, underwriting,
  applications, policies, claims), templates
