"""
CareShield - machine learning models on the data lake (Project Part III).

M1  County cancer-prevalence regression (supervised): which county profiles carry
    a higher cancer burden -> geographic risk index for rate revision.
M2  County risk segmentation (unsupervised, k-means + PCA): segments of counties
    with similar chronic-disease profiles -> product design and marketing.
M3  Cancer incidence forecast by state and cancer type (time-series regression,
    back-tested) -> expected claims for reserves and staffing.

Inputs : lake/curated (CDC PLACES, CDC USCS, Census ACS) and data/synthetic (portfolio).
Outputs: ml/results.json, ml/figures/*.png, lake/analytics/ml/*.csv,
         sql/09_load_ml_results.sql (model_run, model_run_input, claims_forecast,
         state_risk_score, risk_segment, data_asset rows for the new lake files).
Run from the project root:  python3 ml/train_models.py
"""
import json, hashlib
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score, silhouette_score, mean_squared_error
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent.parent
LAKE, SYN = ROOT / "lake", ROOT / "data" / "synthetic"
OUT_ML = LAKE / "analytics" / "ml"; OUT_ML.mkdir(parents=True, exist_ok=True)
FIG = ROOT / "ml" / "figures"; FIG.mkdir(parents=True, exist_ok=True)
SEED = 2433
RUN_TS = "2026-12-02 10:00:00"
BUCKET = "supabase://careshield-data-lake/"

# chart style (plain, report-friendly)
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
INK, INK2, GRID = "#191919", "#666666", "#e7e7e7"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": "#c2c2c2", "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True, "figure.dpi": 200})

results = {}

# ============================================================== features
places = pd.read_csv(LAKE / "curated/cdc_places/places_county_crude_prevalence.csv.gz", dtype={"county_fips": str})
MEAS = ["CSMOKING", "BINGE", "LPA", "OBESITY", "MHLTH", "SLEEP", "DIABETES", "CHD", "COPD", "HIGHCHOL", "STROKE", "CANCER"]
county = places[places.measure_code.isin(MEAS)].pivot_table(index=["county_fips", "state_code", "county_name"],
                                                            columns="measure_code", values="value_pct").reset_index()
adults = places[places.measure_code == "SLEEP"][["county_fips", "adult_population"]].drop_duplicates("county_fips")
county = county.merge(adults, on="county_fips", how="left")
acs = pd.read_csv(LAKE / "curated/census_acs/acs_state_2023.csv")
county = county.merge(acs[["state_code", "pct_65_plus", "median_household_income"]], on="state_code", how="left")
county.columns.name = None
county.to_csv(OUT_ML / "county_features.csv", index=False)

LIFESTYLE = ["CSMOKING", "BINGE", "LPA", "OBESITY", "MHLTH", "SLEEP", "pct_65_plus", "median_household_income"]
PROFILE = LIFESTYLE[:6] + ["CHD", "COPD", "DIABETES", "HIGHCHOL", "STROKE", "pct_65_plus", "median_household_income"]
d = county.dropna(subset=PROFILE + ["CANCER", "adult_population"]).reset_index(drop=True)
results["data"] = dict(counties_total=int(len(county)), counties_modelled=int(len(d)), states_modelled=int(d.state_code.nunique()),
                       states_missing=sorted(set(county.state_code) - set(d.state_code)))

# ============================================================== M1 regression
MODELS = {
    "Linear regression": lambda: make_pipeline(StandardScaler(), LinearRegression()),
    "Random forest": lambda: RandomForestRegressor(n_estimators=300, min_samples_leaf=5, n_jobs=-1, random_state=SEED),
    "Gradient boosting": lambda: HistGradientBoostingRegressor(random_state=SEED),
}
cv = GroupKFold(n_splits=5)          # whole states are held out: no spatial leakage between train and test
y, groups = d.CANCER.values, d.state_code.values
m1 = {"baseline_mae": float(mean_absolute_error(y, np.full_like(y, y.mean())))}
oof = {}
for fs_name, F in (("A: lifestyle and state context", LIFESTYLE), ("B: full chronic-disease profile", PROFILE)):
    X = d[F].values
    for mname, make in MODELS.items():
        pred = np.zeros_like(y); r2s, maes, rmses = [], [], []
        for tr, te in cv.split(X, y, groups):
            m = make().fit(X[tr], y[tr]); pred[te] = m.predict(X[te])
            r2s.append(r2_score(y[te], pred[te])); maes.append(mean_absolute_error(y[te], pred[te]))
            rmses.append(mean_squared_error(y[te], pred[te]) ** 0.5)
        m1[f"{fs_name} | {mname}"] = dict(r2=round(float(np.mean(r2s)), 3), r2_sd=round(float(np.std(r2s)), 3),
                                         mae=round(float(np.mean(maes)), 3), rmse=round(float(np.mean(rmses)), 3))
        oof[(fs_name, mname)] = pred
best_key = max((k for k in m1 if "|" in k and k.startswith("B")), key=lambda k: m1[k]["r2"])
best_model_name = best_key.split(" | ")[1]
m1["selected"] = best_key
# permutation importance of the selected model, measured on held-out states
imp = np.zeros(len(PROFILE))
for tr, te in cv.split(d[PROFILE].values, y, groups):
    m = MODELS[best_model_name]().fit(d[PROFILE].values[tr], y[tr])
    imp += permutation_importance(m, d[PROFILE].values[te], y[te], n_repeats=10, random_state=SEED, scoring="r2").importances_mean
imp /= 5
m1["permutation_importance"] = {f: round(float(v), 3) for f, v in sorted(zip(PROFILE, imp), key=lambda t: -t[1])}
final = MODELS[best_model_name]().fit(d[PROFILE].values, y)
if best_model_name == "Linear regression":
    lr = final.named_steps["linearregression"]
    m1["standardized_coefficients"] = {f: round(float(c), 3) for f, c in zip(PROFILE, lr.coef_)}
d["predicted_cancer_pct"] = oof[("B: full chronic-disease profile", best_model_name)]
d["residual"] = d.CANCER - d.predicted_cancer_pct
results["M1"] = m1

# ============================================================== M2 clustering
CL = ["CSMOKING", "BINGE", "LPA", "OBESITY", "MHLTH", "SLEEP", "DIABETES", "CHD", "COPD", "CANCER"]
Z = StandardScaler().fit_transform(d[CL])
sil = {k: round(float(silhouette_score(Z, KMeans(k, n_init=20, random_state=SEED).fit_predict(Z))), 3) for k in range(2, 8)}
K = 4
km = KMeans(K, n_init=20, random_state=SEED).fit(Z)
d["raw_seg"] = km.labels_
zmean = pd.DataFrame(Z, columns=CL).groupby(d.raw_seg).mean()
risk = zmean[["CSMOKING", "LPA", "OBESITY", "DIABETES", "COPD"]].mean(axis=1)
low, high = risk.idxmin(), risk.idxmax()
rest = [s for s in zmean.index if s not in (low, high)]
older = max(rest, key=lambda s: zmean.loc[s, "CANCER"]); moderate = [s for s in rest if s != older][0]
names = {low: (1, "Low chronic risk"), moderate: (2, "Moderate risk, high distress and short sleep"),
         older: (3, "Older profile: high cancer and heart disease"), high: (4, "High chronic risk")}
d["segment_no"] = d.raw_seg.map(lambda s: names[s][0]); d["segment_name"] = d.raw_seg.map(lambda s: names[s][1])
seg = d.groupby(["segment_no", "segment_name"]).agg(counties=("county_fips", "count"), adults=("adult_population", "sum")).reset_index()
prof = d.groupby("segment_no")[CL].mean().round(1)
seg["profile"] = seg.segment_no.map(lambda s: json.dumps(prof.loc[s].to_dict()))
results["M2"] = dict(features=CL, silhouette_by_k=sil, k=K, segments=[
    dict(no=int(r.segment_no), name=r.segment_name, counties=int(r.counties), adults=int(r.adults), profile=prof.loc[r.segment_no].to_dict())
    for r in seg.itertuples()])
pca = PCA(2, random_state=SEED).fit(Z); P2 = pca.transform(Z)
results["M2"]["pca_explained"] = [round(float(v), 3) for v in pca.explained_variance_ratio_]
d[["county_fips", "state_code", "county_name", "adult_population", "CANCER", "predicted_cancer_pct", "residual",
   "segment_no", "segment_name"]].to_csv(OUT_ML / "county_risk_scores.csv", index=False)

# state roll-up (population-weighted)
def wavg(g, col): return np.average(g[col], weights=g.adult_population)
cancer_seg = int(prof.CANCER.idxmax())
st = d.groupby("state_code").apply(lambda g: pd.Series({
    "predicted_cancer_pct": wavg(g, "predicted_cancer_pct"), "observed_cancer_pct": wavg(g, "CANCER"),
    "dominant_segment": int(g.groupby("segment_no").adult_population.sum().idxmax()),
    "pct_adults_high_risk_seg": 100 * g.loc[g.segment_no == cancer_seg, "adult_population"].sum() / g.adult_population.sum()}),
    include_groups=False).reset_index()
national = np.average(d.predicted_cancer_pct, weights=d.adult_population)
st["risk_index"] = st.predicted_cancer_pct / national
st.round(3).to_csv(OUT_ML / "state_risk_scores.csv", index=False)
results["M2"]["high_risk_segment_for_cancer"] = cancer_seg
results["state_scores_operating"] = st[st.state_code.isin(["NY", "NJ", "PA", "MA", "CT"])].round(3).to_dict("records")

# ============================================================== M3 forecast
uscs = pd.read_csv(LAKE / "curated/cdc_uscs/uscs_state_by_site_year.csv.gz")
ctype = pd.read_csv(SYN / "cancer_type.csv")
site2code = dict(zip(ctype.uscs_site_label, ctype.cancer_type_code))
inc = uscs[(uscs.event_type == "Incidence") & (uscs.sex == "Male and Female") & uscs.site.isin(site2code)].copy()
inc["cancer_type_code"] = inc.site.map(site2code)
inc["crude_rate"] = inc.case_count / inc.population * 1e5
inc = inc[(inc.data_year >= 2010) & (inc.data_year != 2020)].dropna(subset=["crude_rate"])   # 2020: pandemic dip in diagnoses

def fit_trend(yrs, vals):
    b = np.polyfit(yrs, vals, 1); return lambda t: np.polyval(b, t)
methods = {
    "Naive (last observed year)": lambda yr, v: (lambda t: np.full(len(np.atleast_1d(t)), v[-1])),
    "Mean of last 3 years": lambda yr, v: (lambda t: np.full(len(np.atleast_1d(t)), v[-3:].mean())),
    "Linear trend (OLS on year)": lambda yr, v: fit_trend(yr, v),
    "Damped trend (3-year mean + half slope)": lambda yr, v: (lambda t: v[-3:].mean() + 0.5 * np.polyfit(yr, v, 1)[0] * (np.atleast_1d(t) - yr[-2])),
}
WINDOWS = {"2017-2019 (train 2010-2016)": (2016, 2017, 2019), "2021-2023 (train 2010-2019)": (2019, 2021, 2023)}
bt = {w: {m: [] for m in methods} for w in WINDOWS}
for (s, c), g in inc.groupby(["state_code", "cancer_type_code"]):
    g = g.sort_values("data_year")
    for w, (tr_end, te_from, te_to) in WINDOWS.items():
        tr = g[g.data_year <= tr_end]; te = g[(g.data_year >= te_from) & (g.data_year <= te_to)]
        if len(tr) < 6 or len(te) < 3: continue
        for m, f in methods.items():
            pred = f(tr.data_year.values, tr.crude_rate.values)(te.data_year.values)
            bt[w][m].extend(np.abs(pred - te.crude_rate.values) / te.crude_rate.values)
backtest = {w: {m: round(float(100 * np.mean(v)), 2) for m, v in d_.items()} for w, d_ in bt.items()}
avg_mape = {m: round(float(np.mean([backtest[w][m] for w in WINDOWS])), 2) for m in methods}
best_fc = min(avg_mape, key=avg_mape.get)
results["M3"] = dict(series=int(inc.groupby(["state_code", "cancer_type_code"]).ngroups), windows=list(WINDOWS),
                     mape_pct=backtest, mape_avg_pct=avg_mape, selected=best_fc, forecast_years=[2024, 2025, 2026, 2027])
OPER = ["NY", "NJ", "PA", "MA", "CT"]
fc_rows = []
for (s, c), g in inc[inc.state_code.isin(OPER)].groupby(["state_code", "cancer_type_code"]):
    g = g.sort_values("data_year"); f = methods[best_fc](g.data_year.values, g.crude_rate.values)
    for yr in (2024, 2025, 2026, 2027):
        fc_rows.append(dict(state_code=s, cancer_type_code=c, forecast_year=yr, crude_rate=max(0.0, float(f(np.array([yr]))[0]))))
fc = pd.DataFrame(fc_rows)
fc.round(3).to_csv(OUT_ML / "incidence_forecast.csv", index=False)

# exposure: active insured persons by residence state, and the benefit each would receive per cancer type
pol = pd.read_csv(SYN / "policy.csv"); pp = pd.read_csv(SYN / "policy_party.csv"); app = pd.read_csv(SYN / "application.csv")
cov = pd.read_csv(SYN / "plan_coverage.csv"); addr = pd.read_csv(SYN / "customer_address.csv")
ins = pp[(pp.party_role_code == "INSURED") & pp.end_date.isna()].merge(pol[pol.policy_status == "ACTIVE"], on="policy_number")
ins = ins.merge(app[["application_id", "plan_id"]], on="application_id")
cur = addr[addr.end_date.isna()][["customer_id", "state_code"]].rename(columns={"state_code": "res_state"})
ins = ins.merge(cur, on="customer_id")
exp = ins.merge(cov, on="plan_id")                                      # one row per insured x covered cancer type
exp = exp.groupby(["res_state", "cancer_type_code"]).agg(insured=("customer_id", "count"), benefit=("benefit_amount", "sum")).reset_index()
cf = fc.merge(exp, left_on=["state_code", "cancer_type_code"], right_on=["res_state", "cancer_type_code"])
cf["predicted_claim_count"] = cf.insured * cf.crude_rate / 1e5
cf["predicted_claim_amount"] = cf.benefit * cf.crude_rate / 1e5      # sum over insureds of P(diagnosis) x benefit
cf = cf[["state_code", "cancer_type_code", "forecast_year", "predicted_claim_count", "predicted_claim_amount"]]
cf.round(4).to_csv(OUT_ML / "claims_forecast.csv", index=False)
tot = cf[cf.forecast_year == 2027].groupby("state_code")[["predicted_claim_count", "predicted_claim_amount"]].sum().round(2)
results["M3"]["exposure_insured_persons"] = int(ins.customer_id.nunique())
results["M3"]["expected_2027_by_state"] = tot.reset_index().to_dict("records")
results["M3"]["expected_2027_total"] = dict(count=round(float(tot.predicted_claim_count.sum()), 2), amount=round(float(tot.predicted_claim_amount.sum()), 0))

# ============================================================== figures
def save(fig, name): fig.tight_layout(); fig.savefig(FIG / name, bbox_inches="tight"); plt.close(fig)
# Fig 1: model comparison
fig, ax = plt.subplots(figsize=(6.4, 3.0))
mn = list(MODELS); x = np.arange(len(mn)); w = 0.36
for i, (fs, col) in enumerate((("A: lifestyle and state context", BLUE), ("B: full chronic-disease profile", ORANGE))):
    vals = [m1[f"{fs} | {m}"]["r2"] for m in mn]
    bars = ax.bar(x + (i - 0.5) * w * 1.06, vals, w, color=col, label="Feature set " + fs)
    for b_, v in zip(bars, vals): ax.text(b_.get_x() + b_.get_width() / 2, v + 0.015, f"{v:.2f}", ha="center", fontsize=8, color=INK)
ax.set_xticks(x, mn); ax.set_ylim(0, 1.05); ax.set_ylabel("R² on held-out states (5-fold)")
ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2); ax.grid(axis="x", visible=False)
save(fig, "fig_m1_model_comparison.png")
# Fig 2: permutation importance
pi = pd.Series(m1["permutation_importance"]).sort_values()
labels = {"CSMOKING": "Smoking", "BINGE": "Binge drinking", "LPA": "Physical inactivity", "OBESITY": "Obesity", "MHLTH": "Mental distress",
          "SLEEP": "Short sleep", "CHD": "Coronary heart disease", "COPD": "COPD", "DIABETES": "Diabetes", "HIGHCHOL": "High cholesterol",
          "STROKE": "Stroke", "pct_65_plus": "Share aged 65+ (state)", "median_household_income": "Median income (state)", "CANCER": "Cancer"}
fig, ax = plt.subplots(figsize=(6.4, 3.4))
ax.barh([labels[i] for i in pi.index], pi.values, color=BLUE, height=0.6)
ax.set_xlabel("Drop in R² when the feature is shuffled"); ax.grid(axis="y", visible=False)
save(fig, "fig_m1_importance.png")
# Fig 3: PCA of segments
fig, ax = plt.subplots(figsize=(6.4, 4.0))
cols = {1: BLUE, 2: AQUA, 3: YELLOW, 4: ORANGE}
for sno in (1, 2, 3, 4):
    msk = d.segment_no.values == sno
    ax.scatter(P2[msk, 0], P2[msk, 1], s=9, alpha=0.65, color=cols[sno], edgecolors="none",
               label=f"{sno}. {d.segment_name[msk].iloc[0]} ({msk.sum()} counties)")
ax.set_xlabel(f"Principal component 1 ({100 * pca.explained_variance_ratio_[0]:.0f}% of variance)")
ax.set_ylabel(f"Principal component 2 ({100 * pca.explained_variance_ratio_[1]:.0f}%)")
ax.legend(frameon=False, fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2, markerscale=2)
save(fig, "fig_m2_segments_pca.png")
# Fig 4: forecast small multiples for New York
fig, axes = plt.subplots(2, 2, figsize=(6.4, 4.2), sharex=True)
for ax, c in zip(axes.ravel(), ["BRST", "PROS", "LUNG", "CRC"]):
    h = inc[(inc.state_code == "NY") & (inc.cancer_type_code == c)].sort_values("data_year")
    f_ = fc[(fc.state_code == "NY") & (fc.cancer_type_code == c)]
    ax.plot(h.data_year, h.crude_rate, color=BLUE, lw=2, marker="o", ms=3, label="Observed (USCS)")
    ax.plot(f_.forecast_year, f_.crude_rate, color=ORANGE, lw=2, ls="--", marker="o", ms=3, label="Forecast")
    ax.set_title(ctype.set_index("cancer_type_code").cancer_type_name[c], fontsize=9, color=INK)
    ax.set_ylabel("Cases per 100,000", fontsize=8)
axes[0, 0].legend(frameon=False, fontsize=7)
save(fig, "fig_m3_forecast_ny.png")

# ============================================================== SQL load file for the EDA
def q(v): return "NULL" if v is None or (isinstance(v, float) and np.isnan(v)) else ("'" + str(v).replace("'", "''") + "'")
runs = [(1, "county_cancer_risk_regression", "1.0", "CANCER prevalence (% adults, county)",
         {"algorithm": best_model_name, "features": PROFILE, "cv": "GroupKFold(5) by state", "r2": m1[best_key]["r2"]}, [5, 8]),
        (2, "county_risk_segmentation", "1.0", "Chronic-disease risk segment",
         {"algorithm": "k-means", "k": K, "features": CL, "silhouette": sil[K]}, [5]),
        (3, "cancer_claims_forecast", "1.0", "Expected claims (state, type, year)",
         {"algorithm": best_fc, "train_years": "2010-2023 excl. 2020", "backtest_mape_pct": avg_mape[best_fc]}, [6])]
L = ["-- Generated by ml/train_models.py: loads the model results into the EDA (run after 08_ml_tables.sql)",
     "SET search_path TO careshield, public, extensions;   -- extensions: schema used by Supabase", "BEGIN;",
     "DELETE FROM model_run WHERE model_run_id IN (1, 2, 3);",
     "DELETE FROM data_asset WHERE asset_name LIKE 'ML %';"]
for rid, name, ver, target, params, inputs in runs:
    L.append(f"INSERT INTO model_run (model_run_id, model_name, model_version, run_ts, target, parameters) VALUES "
             f"({rid}, {q(name)}, {q(ver)}, {q(RUN_TS)}, {q(target)}, {q(json.dumps(params))});")
    for a in inputs: L.append(f"INSERT INTO model_run_input VALUES ({rid}, {a});")
for r in cf.itertuples():
    L.append(f"INSERT INTO claims_forecast VALUES (3, {q(r.state_code)}, {q(r.cancer_type_code)}, {r.forecast_year}, "
             f"{r.predicted_claim_count:.3f}, {r.predicted_claim_amount:.2f});")
for r in st.itertuples():
    L.append(f"INSERT INTO state_risk_score VALUES (1, {q(r.state_code)}, {r.predicted_cancer_pct:.2f}, {r.observed_cancer_pct:.2f}, "
             f"{r.risk_index:.3f}, {int(r.dominant_segment)}, {r.pct_adults_high_risk_seg:.2f});")
for r in seg.itertuples():
    L.append(f"INSERT INTO risk_segment VALUES (2, {int(r.segment_no)}, {q(r.segment_name)}, {int(r.counties)}, {int(r.adults)}, {q(r.profile)});")
for fname, title, parent in (("county_features.csv", "ML county feature table", 5), ("county_risk_scores.csv", "ML county risk scores and segments", 5),
                             ("state_risk_scores.csv", "ML state risk scores", 5), ("incidence_forecast.csv", "ML incidence forecast", 6),
                             ("claims_forecast.csv", "ML claims forecast", 6)):
    pth = OUT_ML / fname; n = sum(1 for _ in open(pth)) - 1
    L.append("INSERT INTO data_asset (asset_name, source_org, lake_zone, storage_uri, file_format, geographic_level, refresh_frequency, "
             "license, row_count, sha256, derived_from_id, ingested_at, data_steward) VALUES "
             f"({q(title)}, 'CareShield', 'analytics', {q(BUCKET + 'analytics/ml/' + fname)}, 'csv', "
             f"{q('county' if 'county' in fname else 'state')}, 'annual', 'Internal', {n}, "
             f"{q(hashlib.sha256(pth.read_bytes()).hexdigest())}, {parent}, {q(RUN_TS)}, 'Analytics team');")
L += ["SELECT setval(pg_get_serial_sequence('careshield.model_run', 'model_run_id'), (SELECT max(model_run_id) FROM model_run));", "COMMIT;"]
(ROOT / "sql" / "09_load_ml_results.sql").write_text("\n".join(L) + "\n")
(ROOT / "ml" / "results.json").write_text(json.dumps(results, indent=1, default=str))
print(json.dumps({k: results[k] for k in ("data",)}, indent=0))
print("M1", {k: v for k, v in m1.items() if "|" in k}); print("selected", best_key); print("importance", m1["permutation_importance"])
print("M2 silhouette", sil); print(seg[["segment_no", "segment_name", "counties", "adults"]].to_string(index=False))
print("M3", avg_mape, best_fc, results["M3"]["expected_2027_total"], results["M3"]["exposure_insured_persons"])
print(pd.DataFrame(results["state_scores_operating"]))
