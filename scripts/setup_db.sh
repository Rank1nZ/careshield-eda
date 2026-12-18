#!/usr/bin/env bash
# Builds the CareShield database from scratch (Parts II-IV). Run from the repository root.
#   export PGURL="postgresql://postgres:postgres@localhost:5432/careshield"   # or the Supabase session-pooler URL
#   bash scripts/setup_db.sh
set -euo pipefail
: "${PGURL:?set PGURL to the libpq connection string of an empty database}"
for f in 01_schema 02_rules 03_views 04_load_synthetic 06_load_lake 07_physical_design 08_ml_tables 09_load_ml_results 10_app_pipeline; do
  echo ">> sql/$f.sql"
  psql "$PGURL" -v ON_ERROR_STOP=1 -q -f "sql/$f.sql" > /dev/null
done
psql "$PGURL" -q -f sql/05_tests.sql > physical/test_results_part4.txt
echo ">> rule tests: $(grep -c PASS physical/test_results_part4.txt) PASS (physical/test_results_part4.txt)"
echo ">> next: export CARESHIELD_DB_URL=postgresql+psycopg2://... ; python -m careshield_pipeline run"
