#!/usr/bin/env bash
# =====================================================================
# CareShield - deploy the physical design to Supabase (Project Part III)
# Usage (from the project root, psql 16 client installed):
#   export SUPABASE_DB_URL="postgresql://postgres.<project-ref>:<password>@<pooler-host>:5432/postgres?sslmode=require"
#   bash physical/deploy_supabase.sh
# The connection string is shown in Supabase under Project Settings > Database
# (use the "Session pooler" string; it works over IPv4).
# =====================================================================
set -euo pipefail
: "${SUPABASE_DB_URL:?set SUPABASE_DB_URL first}"
run() { echo ">> $1"; psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -q -f "$1"; }
run sql/01_schema.sql            # logical schema (Part II)
run sql/02_rules.sql
run sql/03_views.sql
run sql/04_load_synthetic.sql    # operational data (synthetic)
run sql/06_load_lake.sql         # lake extracts and catalog
run sql/07_physical_design.sql   # Part III: partitions, indexes, clustering, materialized views
run sql/08_ml_tables.sql         # Part III: tables for model results
run sql/09_load_ml_results.sql   # Part III: model runs, risk scores, claims forecast
psql "$SUPABASE_DB_URL" -f sql/05_tests.sql > physical/test_results_supabase.txt
psql "$SUPABASE_DB_URL" -c "SELECT relname, relkind FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                            WHERE n.nspname = 'careshield' AND relkind IN ('p','m') ORDER BY relname;"
echo ">> Done. Rule tests written to physical/test_results_supabase.txt"
