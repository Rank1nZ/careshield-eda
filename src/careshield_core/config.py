"""Settings, read from environment variables so the same code runs locally and on Supabase."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("CARESHIELD_ROOT", Path(__file__).resolve().parents[2])).resolve()
LAKE = ROOT / "lake"
INBOX = LAKE / "documents" / "inbox"          # new unstructured files arrive here (upload, partner labs)
MODELS = ROOT / "models"                      # trained model artifacts (joblib), one file per model run
DATABASE_URL = os.environ.get(
    "CARESHIELD_DB_URL", "postgresql+psycopg2://postgres:postgres@localhost:5432/careshield")
SCHEMA = "careshield"

# pipeline policy (documented in the report, Section 3)
CONFIDENCE_THRESHOLD = float(os.environ.get("CARESHIELD_CONFIDENCE", 0.60))   # below: adjuster checks the type first
RETRAIN_MIN_NEW_LABELS = int(os.environ.get("CARESHIELD_MIN_LABELS", 30))      # new confirmed labels that justify re-training
DRIFT_LOW_CONFIDENCE_SHARE = 0.30   # share of low-confidence predictions (last 100 documents) that signals drift
PROMOTION_TOLERANCE = 0.01          # a challenger may be at most this much worse than the champion on the old data
FAIRNESS_MAX_RESIDUAL_GAP = 0.50    # M1: max gap in mean error between poorest and richest quartile of states (points)
OPERATING_STATES = ["CT", "MA", "NJ", "NY", "PA"]
SEED = 2433
