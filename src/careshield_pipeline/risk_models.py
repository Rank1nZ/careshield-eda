"""Risk models of Part III, packaged for the pipeline (no plotting).

M1  county cancer-prevalence regression -> state risk index (territory factor of the quote)
M2  county risk segmentation (k-means)  -> risk segments, share of adults in the high-cancer segment
M3  incidence forecast x exposure       -> expected claims per state, cancer type and year

The modelling choices are the ones selected in Part III (feature set B with linear
regression, k = 4, naive forecast); the pipeline re-runs the validation every time it
re-trains, so a change in the source data that makes a model worse is detected.
"""
import json
from datetime import date
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SEED = 2433
MEAS = ["CSMOKING", "BINGE", "LPA", "OBESITY", "MHLTH", "SLEEP", "DIABETES", "CHD", "COPD", "HIGHCHOL", "STROKE", "CANCER"]
PROFILE = ["CSMOKING", "BINGE", "LPA", "OBESITY", "MHLTH", "SLEEP", "CHD", "COPD", "DIABETES", "HIGHCHOL", "STROKE",
           "pct_65_plus", "median_household_income"]
CLUSTER = ["CSMOKING", "BINGE", "LPA", "OBESITY", "MHLTH", "SLEEP", "DIABETES", "CHD", "COPD", "CANCER"]
SOURCES = {  # curated lake files the risk models read (paths relative to lake/)
    "places": "curated/cdc_places/places_county_crude_prevalence.csv.gz",
    "acs": "curated/census_acs/acs_state_2023.csv",
    "uscs": "curated/cdc_uscs/uscs_state_by_site_year.csv.gz",
}


# ------------------------------------------------------------------ features
def county_features(lake) -> pd.DataFrame:
    places = pd.read_csv(lake / SOURCES["places"], dtype={"county_fips": str})
    county = places[places.measure_code.isin(MEAS)].pivot_table(
        index=["county_fips", "state_code", "county_name"], columns="measure_code", values="value_pct").reset_index()
    adults = places[places.measure_code == "SLEEP"][["county_fips", "adult_population"]].drop_duplicates("county_fips")
    acs = pd.read_csv(lake / SOURCES["acs"])
    county = county.merge(adults, on="county_fips", how="left").merge(
        acs[["state_code", "pct_65_plus", "median_household_income"]], on="state_code", how="left")
    county.columns.name = None
    return county.dropna(subset=PROFILE + ["CANCER", "adult_population"]).reset_index(drop=True)


# ------------------------------------------------------------------ M1
def train_m1(d: pd.DataFrame) -> dict:
    """Grouped (by state) 5-fold cross-validation, then a final fit on all counties."""
    X, y, groups = d[PROFILE].values, d.CANCER.values, d.state_code.values
    make = lambda: make_pipeline(StandardScaler(), LinearRegression())
    oof = np.zeros_like(y); r2s, maes = [], []
    for tr, te in GroupKFold(n_splits=5).split(X, y, groups):
        m = make().fit(X[tr], y[tr]); oof[te] = m.predict(X[te])
        r2s.append(r2_score(y[te], oof[te])); maes.append(mean_absolute_error(y[te], oof[te]))
    model = make().fit(X, y)
    d = d.assign(predicted_cancer_pct=oof, residual=y - oof)
    # fairness check: the model error must not differ much between poorer and richer states
    q = pd.qcut(d.median_household_income.rank(method="first"), 4, labels=False)
    gap = float(abs(d.residual[q == 0].mean() - d.residual[q == 3].mean()))
    metrics = {"r2": round(float(np.mean(r2s)), 4), "mae": round(float(np.mean(maes)), 4),
               "residual_gap_income_q1_q4": round(gap, 4), "counties": int(len(d)), "states": int(d.state_code.nunique())}
    return {"model": model, "metrics": metrics, "frame": d}


# ------------------------------------------------------------------ M2
def train_m2(d: pd.DataFrame, k: int = 4) -> dict:
    Z = StandardScaler().fit_transform(d[CLUSTER])
    km = KMeans(k, n_init=20, random_state=SEED).fit(Z)
    zmean = pd.DataFrame(Z, columns=CLUSTER).groupby(km.labels_).mean()
    risk = zmean[["CSMOKING", "LPA", "OBESITY", "DIABETES", "COPD"]].mean(axis=1)
    low, high = risk.idxmin(), risk.idxmax()
    rest = [s for s in zmean.index if s not in (low, high)]
    older = max(rest, key=lambda s: zmean.loc[s, "CANCER"]); moderate = [s for s in rest if s != older][0]
    names = {low: (1, "Low chronic risk"), moderate: (2, "Moderate risk, high distress and short sleep"),
             older: (3, "Older profile: high cancer and heart disease"), high: (4, "High chronic risk")}
    d = d.assign(segment_no=[names[s][0] for s in km.labels_])
    prof = d.groupby("segment_no")[CLUSTER].mean().round(1)
    seg = d.groupby("segment_no").agg(counties=("county_fips", "count"), adults=("adult_population", "sum")).reset_index()
    segments = [{"segment_no": int(r.segment_no), "segment_name": [v[1] for v in names.values() if v[0] == r.segment_no][0],
                 "counties": int(r.counties), "adults": int(r.adults), "profile": json.dumps(prof.loc[r.segment_no].to_dict())}
                for r in seg.itertuples()]
    from sklearn.metrics import silhouette_score
    metrics = {"k": k, "silhouette": round(float(silhouette_score(Z, km.labels_)), 4), "counties": int(len(d))}
    return {"model": km, "metrics": metrics, "frame": d, "segments": segments, "cancer_segment": int(prof.CANCER.idxmax())}


def state_scores(d: pd.DataFrame, cancer_segment: int) -> pd.DataFrame:
    """Adult-weighted state roll-up of the county results (rows of state_risk_score)."""
    w = lambda g, c: float(np.average(g[c], weights=g.adult_population))
    rows = []
    for s, g in d.groupby("state_code"):
        rows.append({"state_code": s, "predicted_cancer_pct": w(g, "predicted_cancer_pct"), "observed_cancer_pct": w(g, "CANCER"),
                     "dominant_segment": int(g.groupby("segment_no").adult_population.sum().idxmax()),
                     "pct_adults_high_risk_seg": 100 * g.loc[g.segment_no == cancer_segment, "adult_population"].sum() / g.adult_population.sum()})
    st = pd.DataFrame(rows)
    national = float(np.average(d.predicted_cancer_pct, weights=d.adult_population))
    st["risk_index"] = st.predicted_cancer_pct / national
    return st.round(3)


# ------------------------------------------------------------------ M3
def incidence_series(lake, site_to_code: dict) -> pd.DataFrame:
    uscs = pd.read_csv(lake / SOURCES["uscs"])
    inc = uscs[(uscs.event_type == "Incidence") & (uscs.sex == "Male and Female") & uscs.site.isin(site_to_code)].copy()
    inc["cancer_type_code"] = inc.site.map(site_to_code)
    inc["crude_rate"] = inc.case_count / inc.population * 1e5
    return inc[(inc.data_year >= 2010) & (inc.data_year != 2020)].dropna(subset=["crude_rate"])  # 2020: pandemic dip


def train_m3(inc: pd.DataFrame, states: list) -> dict:
    """Back-test the naive forecast against a 3-year mean, then forecast to next year."""
    last = int(inc.data_year.max())
    methods = {"naive": lambda v: v[-1], "mean3": lambda v: v[-3:].mean()}
    err = {m: [] for m in methods}
    for _, g in inc.groupby(["state_code", "cancer_type_code"]):
        g = g.sort_values("data_year"); tr = g[g.data_year <= last - 3]; te = g[g.data_year > last - 3]
        if len(tr) < 6 or te.empty:
            continue
        for m, f in methods.items():
            err[m].extend(np.abs(f(tr.crude_rate.values) - te.crude_rate.values) / te.crude_rate.values)
    mape = {m: round(float(100 * np.mean(v)), 3) for m, v in err.items()}
    best = min(mape, key=mape.get)
    years = list(range(last + 1, date.today().year + 2))
    rows = []
    for (s, c), g in inc[inc.state_code.isin(states)].groupby(["state_code", "cancer_type_code"]):
        rate = float(methods[best](g.sort_values("data_year").crude_rate.values))
        rows += [{"state_code": s, "cancer_type_code": c, "forecast_year": y, "crude_rate": rate} for y in years]
    return {"forecast": pd.DataFrame(rows), "metrics": {"mape_pct": mape, "selected": best, "last_data_year": last,
                                                         "forecast_years": years}}


def claims_forecast(fc: pd.DataFrame, exposure: pd.DataFrame) -> pd.DataFrame:
    """Expected claims = insured persons x rate; amount = sum of benefits x rate (per 100,000).
    exposure: state_code, cancer_type_code, insured, benefit (from the ODS, see run.py)."""
    cf = fc.merge(exposure, on=["state_code", "cancer_type_code"])
    cf["predicted_claim_count"] = cf.insured * cf.crude_rate / 1e5
    cf["predicted_claim_amount"] = cf.benefit * cf.crude_rate / 1e5
    return cf[["state_code", "cancer_type_code", "forecast_year", "predicted_claim_count", "predicted_claim_amount"]].round(4)
