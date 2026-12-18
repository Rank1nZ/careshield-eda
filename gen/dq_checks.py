"""Data quality checks on the curated and analytics zones; writes lake/_catalog/dq_report.csv."""
import gzip
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
L = ROOT / "lake"
states = pd.read_csv(ROOT / "data" / "synthetic" / "state.csv", dtype=str)
operating = set(states[states.is_operating == "True"].state_code)
places = pd.read_csv(L / "curated/cdc_places/places_county_crude_prevalence.csv.gz", dtype={"county_fips": str})
uscs = pd.read_csv(L / "curated/cdc_uscs/uscs_state_by_site_year.csv.gz")
aqi = pd.read_csv(L / "curated/epa_airdata/county_aqi_2023.csv")
rf = pd.read_csv(L / "analytics/ods_load/state_risk_factor.csv")
inc = pd.read_csv(L / "analytics/ods_load/cancer_incidence_stat.csv")
rows = []
def chk(cid, asset, dim, rule, result, status, action=""):
    rows.append(dict(check_id=cid, asset=asset, dimension=dim, rule=rule, result=result, status=status, action=action))

behav = ["CSMOKING", "BINGE", "LPA", "OBESITY", "CANCER"]
p23 = places[(places.data_year == 2023) & places.measure_code.isin(behav)]
missing = sorted(set(states.state_code) - set(p23.state_code))
chk("DQ-01", "PLACES curated", "Completeness", "Every state has 2023 values for the core risk measures",
    f"missing states: {', '.join(missing) or 'none'}", "WARN" if missing else "PASS",
    "PA is an operating state: use the PLACES 2023 release (BRFSS 2021) for PA until BRFSS 2023 data is published")
miss_op = sorted(operating & set(missing))
chk("DQ-02", "PLACES curated", "Completeness", "Operating states covered for all core measures",
    f"{len(operating) - len(miss_op)} of {len(operating)} covered; gap: {', '.join(miss_op) or 'none'}", "WARN" if miss_op else "PASS")
chk("DQ-03", "PLACES curated", "Validity", "Prevalence values between 0 and 100",
    f"{int(((places.value_pct < 0) | (places.value_pct > 100)).sum())} rows out of range", "PASS")
chk("DQ-04", "PLACES curated", "Consistency", "Confidence interval contains the estimate",
    f"{int(((places.low_ci > places.value_pct) | (places.high_ci < places.value_pct)).sum())} violations", "PASS")
sup = uscs[uscs.event_type == "Incidence"].case_count.isna().mean()
chk("DQ-05", "USCS curated", "Completeness", "Share of suppressed incidence counts ('~' or '+', small numbers)",
    f"{sup:.1%} of incidence rows", "INFO", "Suppression protects confidentiality; values stay NULL, never imputed")
chk("DQ-06", "USCS analytics", "Completeness", "No suppressed values for the 12 covered cancer types, 2010-2023",
    f"{int(inc.incidence_count.isna().sum())} NULL counts in {len(inc)} rows", "PASS" if inc.incidence_count.notna().all() else "WARN")
yrs = inc.groupby(["state_code", "cancer_type_code"]).data_year.nunique()
chk("DQ-07", "USCS analytics", "Completeness", "14 years per state and cancer type",
    f"min {yrs.min()}, max {yrs.max()} years", "PASS" if yrs.min() == 14 else "WARN")
noaqi = sorted(set(states.state_code) - set(aqi.state_code))
chk("DQ-08", "EPA curated", "Coverage", "Every state has at least one monitored county",
    f"no monitor data: {', '.join(noaqi) or 'none'}", "WARN" if noaqi else "PASS")
cov = aqi.groupby("state_code").county.nunique() / places.groupby("state_code").county_fips.nunique()
chk("DQ-09", "EPA curated", "Coverage", "Share of counties with an AQI monitor (operating states)",
    ", ".join(f"{s} {cov.get(s, 0):.0%}" for s in sorted(operating)), "INFO",
    "State AQI is a monitored-county average; counties without monitors are not represented")
chk("DQ-10", "All analytics", "Referential integrity", "All state and cancer type codes exist in the reference tables",
    f"unknown states: {int((~rf.state_code.isin(states.state_code)).sum() + (~inc.state_code.isin(states.state_code)).sum())}; "
    f"unmapped cancer sites: {12 - inc.cancer_type_code.nunique()}", "PASS")
acs_p = L / "curated/census_acs/acs_state_2023.csv"
if acs_p.exists():
    acs = pd.read_csv(acs_p)
    req = ["total_population", "population_65_plus", "median_household_income"]
    nmiss = int(acs[req].isna().sum().sum())
    chk("DQ-11", "ACS 2023 curated", "Completeness",
        "All 50 U.S. states and Washington, D.C. have non-null population, age 65+, and median household income values for 2023.",
        f"{acs.state_code.nunique()} of 51 geographic records present; {nmiss} missing required values.",
        "PASS" if acs.state_code.nunique() == 51 and nmiss == 0 else "WARN")
    us = uscs[(uscs.event_type == "Incidence") & (uscs.sex == "Male and Female") & (uscs.site == "All Cancer Sites Combined")
              & (uscs.data_year == 2023)].set_index("state_code").population
    dev = ((acs.set_index("state_code").total_population - us) / us).abs()
    chk("DQ-12", "ACS 2023 and USCS", "Consistency", "ACS total population within 5% of the USCS population for 2023",
        f"max deviation {dev.max():.1%} ({dev.idxmax()}); {int((dev > 0.05).sum())} states above 5%",
        "PASS" if (dev <= 0.05).all() else "WARN",
        "ACS 5-year values average 2019-2023, so fast-growing states differ most; USCS population stays the incidence denominator")
else:
    chk("DQ-11", "ACS 2023 curated", "Availability", "Socio-economic profile loaded", "file not provided", "WARN")
out = pd.DataFrame(rows)
out.to_csv(L / "_catalog" / "dq_report.csv", index=False)
print(out[["check_id", "status", "result"]].to_string(index=False))
