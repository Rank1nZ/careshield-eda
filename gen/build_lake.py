"""
CareShield data lake builder (Project Part II).

Lands the public source files in the RAW zone unchanged, writes cleaned and
typed copies to the CURATED zone, aggregates them to the grain of the
operational database (state x year [x cancer type]) in the ANALYTICS zone,
and writes the catalog (data_asset) that the database uses to trace every
loaded figure back to its file.

Usage (from the project root):
  python3 gen/build_lake.py --places export.csv --uscs USCS-1999-2023-ASCII.zip \
      --aqi annual_aqi_by_county_2023.zip [--acs acs_2023_state_population_socioeconomic.csv]
The local folder lake/ mirrors the folders raw/, curated/, analytics/ and
documents/ of the private Supabase Storage bucket careshield-data-lake.
"""
import argparse, csv, gzip, hashlib, io, json, shutil, zipfile
from datetime import datetime
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
LAKE = ROOT / "lake"
BUCKET = "careshield-data-lake"
URI = "supabase://" + BUCKET + "/{zone}/{path}"
YEARS = range(2010, 2024)                     # incidence years kept for analytics

STATE = pd.read_csv(ROOT / "data" / "synthetic" / "state.csv", dtype=str)
NAME2CODE = dict(zip(STATE.state_name, STATE.state_code))
CANCER = pd.read_csv(ROOT / "data" / "synthetic" / "cancer_type.csv", dtype=str)
SITE2CODE = dict(zip(CANCER.uscs_site_label, CANCER.cancer_type_code))

# Measures kept for the chronic-disease risk model, mapped to the factor
# groups of the course diagram (changeable / unchangeable / hard to change /
# social and environmental / typical chronic disease).
MEASURES = {
    "CSMOKING":   ("Current cigarette smoking among adults", "CHANGEABLE_BEHAVIOR", "% of adults"),
    "BINGE":      ("Binge drinking among adults", "CHANGEABLE_BEHAVIOR", "% of adults"),
    "LPA":        ("No leisure-time physical activity among adults", "CHANGEABLE_BEHAVIOR", "% of adults"),
    "SLEEP":      ("Short sleep duration (<7 hours) among adults", "CHANGEABLE_BEHAVIOR", "% of adults"),
    "MHLTH":      ("Frequent mental distress among adults", "CHANGEABLE_BEHAVIOR", "% of adults"),
    "FOODINSECU": ("Food insecurity in the past 12 months among adults", "HARD_TO_CHANGE", "% of adults"),
    "OBESITY":    ("Obesity among adults", "DISEASE_OUTCOME", "% of adults"),
    "DIABETES":   ("Diagnosed diabetes among adults", "DISEASE_OUTCOME", "% of adults"),
    "CHD":        ("Coronary heart disease among adults", "DISEASE_OUTCOME", "% of adults"),
    "STROKE":     ("Stroke among adults", "DISEASE_OUTCOME", "% of adults"),
    "HIGHCHOL":   ("High cholesterol among adults who have been screened", "DISEASE_OUTCOME", "% of adults"),
    "COPD":       ("Chronic obstructive pulmonary disease among adults", "DISEASE_OUTCOME", "% of adults"),
    "CANCER":     ("Cancer (non-skin) or melanoma among adults", "DISEASE_OUTCOME", "% of adults"),
    "AQI_MED":    ("Median daily Air Quality Index (days-weighted county mean)", "SOCIAL_ENVIRONMENTAL", "AQI"),
    "AQI_UHD":    ("Share of monitored days unhealthy for sensitive groups or worse", "SOCIAL_ENVIRONMENTAL", "% of days"),
}

assets = []                                   # rows for data_asset
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
    return h.hexdigest()

def register(name, org, url, zone, rel, fmt, geo, y0, y1, refresh, lic, df=None, rows=None, parent=None, steward="Data engineering"):
    path = LAKE / zone / rel
    schema = None
    if df is not None:
        schema = {"columns": [{"name": c, "type": str(t)} for c, t in df.dtypes.items()]}
        rows = len(df)
    assets.append(dict(data_asset_id=len(assets) + 1, asset_name=name, source_org=org, source_url=url,
                       lake_zone=zone, storage_uri=URI.format(zone=zone, path=rel), file_format=fmt,
                       geographic_level=geo, period_start_year=y0, period_end_year=y1,
                       refresh_frequency=refresh, license=lic, schema_json=json.dumps(schema) if schema else "",
                       row_count=rows if rows is not None else "", sha256=sha256(path),
                       derived_from_id=parent or "", ingested_at=datetime(2026, 11, 18, 17, 0).isoformat(" "),
                       data_steward=steward))
    return len(assets)

def land(src, rel):
    dst = LAKE / "raw" / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    return dst

def save(df, zone, rel, gz=False):
    p = LAKE / zone / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if gz:
        with gzip.open(p, "wt", newline="") as f: df.to_csv(f, index=False)
    else:
        df.to_csv(p, index=False)
    return df

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--places", required=True); ap.add_argument("--uscs", required=True)
    ap.add_argument("--aqi", required=True); ap.add_argument("--acs")
    a = ap.parse_args()
    if LAKE.exists(): shutil.rmtree(LAKE)

    # ------------------------------------------------------------------ RAW
    land(a.places, "cdc_places/2024_release/places_county_2024.csv")
    r_places = register("PLACES county data, 2024 release (raw)", "CDC", "https://data.cdc.gov/api/v3/views/swc5-untb/export.csv?accessType=DOWNLOAD",
                        "raw", "cdc_places/2024_release/places_county_2024.csv", "csv", "county", 2022, 2023, "annual", "Public domain (U.S. Government)",
                        rows=sum(1 for _ in open(a.places, encoding="utf-8")) - 1)
    land(a.uscs, "cdc_uscs/1999_2023/USCS-1999-2023-ASCII.zip")
    r_uscs = register("U.S. Cancer Statistics ASCII files 1999-2023 (raw)", "CDC / NCI", "https://www.cdc.gov/cancer/uscs/USCS-1999-2023-ASCII.zip",
                      "raw", "cdc_uscs/1999_2023/USCS-1999-2023-ASCII.zip", "zip", "state", 1999, 2023, "annual", "Public domain (U.S. Government)")
    land(a.aqi, "epa_airdata/2023/annual_aqi_by_county_2023.zip")
    r_aqi = register("EPA annual AQI by county 2023 (raw)", "U.S. EPA", "https://aqs.epa.gov/aqsweb/airdata/annual_aqi_by_county_2023.zip",
                     "raw", "epa_airdata/2023/annual_aqi_by_county_2023.zip", "zip", "county", 2023, 2023, "annual", "Public domain (U.S. Government)")
    r_acs = None
    if a.acs:
        land(a.acs, "census_acs/2023/acs_2023_state_population_socioeconomic.csv")
        r_acs = register("ACS 2023 5-Year state population and income, tables B01001 and B19013 (raw)", "U.S. Census Bureau",
                         "https://data.census.gov (ACS 5-Year 2019-2023, tables B01001 and B19013)",
                         "raw", "census_acs/2023/acs_2023_state_population_socioeconomic.csv", "csv", "state", 2023, 2023, "annual",
                         "Public domain (U.S. Government)", rows=sum(1 for _ in open(a.acs)) - 1)

    # ------------------------------------------------------------------ CURATED
    p = pd.read_csv(a.places, dtype=str)
    p = p[(p.DataValueTypeID == "CrdPrv") & (p.StateAbbr != "US")].copy()
    num = lambda s: pd.to_numeric(s.str.replace(",", ""), errors="coerce")
    cur_p = pd.DataFrame({
        "data_year": p.Year.astype(int), "state_code": p.StateAbbr, "county_fips": p.LocationID.str.zfill(5),
        "county_name": p.LocationName, "category": p.Category, "measure_code": p.MeasureId, "measure_name": p.Measure,
        "value_pct": num(p.Data_Value), "low_ci": num(p.Low_Confidence_Limit), "high_ci": num(p.High_Confidence_Limit),
        "adult_population": num(p.TotalPop18plus).astype("Int64"), "total_population": num(p.TotalPopulation).astype("Int64")})
    save(cur_p, "curated", "cdc_places/places_county_crude_prevalence.csv.gz", gz=True)
    c_places = register("PLACES county crude prevalence (curated)", "CDC", None, "curated",
                        "cdc_places/places_county_crude_prevalence.csv.gz", "csv", "county", 2022, 2023, "annual",
                        "Public domain (U.S. Government)", df=cur_p, parent=r_places)

    with zipfile.ZipFile(a.uscs) as z:
        with z.open("BYAREA.TXT") as f:
            u = pd.read_csv(io.TextIOWrapper(f, encoding="latin-1"), sep="|", dtype=str)
    u = u[u.YEAR.str.fullmatch(r"\d{4}") & u.AREA.isin(NAME2CODE) & (u.RACE == "All Races")].copy()
    cur_u = pd.DataFrame({
        "state_code": u.AREA.map(NAME2CODE), "data_year": u.YEAR.astype(int), "event_type": u.EVENT_TYPE,
        "sex": u.SEX, "site": u.SITE.str.replace("<i>", "").str.replace("</i>", ""),
        "case_count": pd.to_numeric(u.COUNT, errors="coerce").astype("Int64"),            # '~' and '+' = suppressed
        "age_adjusted_rate": pd.to_numeric(u.AGE_ADJUSTED_RATE, errors="coerce"),
        "rate_ci_lower": pd.to_numeric(u.AGE_ADJUSTED_CI_LOWER, errors="coerce"),
        "rate_ci_upper": pd.to_numeric(u.AGE_ADJUSTED_CI_UPPER, errors="coerce"),
        "population": pd.to_numeric(u.POPULATION, errors="coerce").astype("Int64")})
    save(cur_u, "curated", "cdc_uscs/uscs_state_by_site_year.csv.gz", gz=True)
    c_uscs = register("USCS state incidence and mortality by site, sex and year (curated)", "CDC / NCI", None, "curated",
                      "cdc_uscs/uscs_state_by_site_year.csv.gz", "csv", "state", 1999, 2023, "annual",
                      "Public domain (U.S. Government)", df=cur_u, parent=r_uscs)

    with zipfile.ZipFile(a.aqi) as z:
        e = pd.read_csv(z.open(z.namelist()[0]))
    e = e[e.State.isin(NAME2CODE)].copy()
    e.insert(0, "state_code", e.State.map(NAME2CODE))
    e.columns = [c.lower().replace(" ", "_").replace(".", "") for c in e.columns]
    save(e, "curated", "epa_airdata/county_aqi_2023.csv")
    c_aqi = register("EPA county AQI 2023 (curated)", "U.S. EPA", None, "curated", "epa_airdata/county_aqi_2023.csv",
                     "csv", "county", 2023, 2023, "annual", "Public domain (U.S. Government)", df=e, parent=r_aqi)

    acs = None
    if a.acs:
        acs = pd.read_csv(a.acs, dtype={"state_fips": str})
        acs = acs[acs.state_name.isin(NAME2CODE)].copy()
        acs.insert(0, "state_code", acs.state_name.map(NAME2CODE))
        save(acs, "curated", "census_acs/acs_state_2023.csv")
        c_acs = register("ACS 2023 state population and income (curated)", "U.S. Census Bureau", None, "curated",
                         "census_acs/acs_state_2023.csv", "csv", "state", 2023, 2023, "annual",
                         "Public domain (U.S. Government)", df=acs, parent=r_acs)

    # ------------------------------------------------------------------ ANALYTICS (database grain)
    inc = cur_u[(cur_u.event_type == "Incidence") & (cur_u.sex == "Male and Female") &
                cur_u.site.isin(SITE2CODE) & cur_u.data_year.isin(YEARS)].copy()
    inc_out = pd.DataFrame({"state_code": inc.state_code, "cancer_type_code": inc.site.map(SITE2CODE),
                            "data_year": inc.data_year, "incidence_count": inc.case_count,
                            "age_adjusted_rate": inc.age_adjusted_rate})
    save(inc_out, "analytics", "ods_load/cancer_incidence_stat.csv")
    a_inc = register("Cancer incidence by state, cancer type and year (ODS load)", "CareShield", None, "analytics",
                     "ods_load/cancer_incidence_stat.csv", "csv", "state", min(YEARS), max(YEARS), "annual",
                     "Derived from public data", df=inc_out, parent=c_uscs)
    inc_out["data_asset_id"] = a_inc

    popu = cur_u[(cur_u.event_type == "Incidence") & (cur_u.sex == "Male and Female") &
                 (cur_u.site == "All Cancer Sites Combined") & cur_u.data_year.isin(YEARS)][["state_code","data_year","population"]].copy()
    ACS_COLS = ("population_65_plus", "pct_65_plus", "median_household_income")
    for col in ACS_COLS: popu[col] = pd.NA
    if acs is not None:   # population stays the USCS figure (incidence denominator); ACS adds age and income for 2023
        m = acs.set_index("state_code")
        sel = popu.data_year == 2023
        for col in ACS_COLS:
            popu.loc[sel, col] = popu.loc[sel, "state_code"].map(m[col]).values
        popu["population_65_plus"] = popu.population_65_plus.astype("Int64")
        popu["median_household_income"] = popu.median_household_income.astype("Int64")
    save(popu, "analytics", "ods_load/state_population.csv")
    a_pop = register("State population and socio-economic profile (ODS load)", "CareShield", None, "analytics",
                     "ods_load/state_population.csv", "csv", "state", min(YEARS), max(YEARS), "annual",
                     "Derived from public data", df=popu, parent=c_uscs)
    popu["data_asset_id"] = a_pop

    sel = cur_p[cur_p.measure_code.isin(MEASURES) & cur_p.value_pct.notna() & cur_p.adult_population.notna()].copy()
    sel["w"] = sel.value_pct * sel.adult_population
    g = sel.groupby(["state_code", "data_year", "measure_code"]).agg(w=("w", "sum"), pop=("adult_population", "sum"),
                                                                       county_count=("county_fips", "nunique")).reset_index()
    g["measure_value"] = (g.w / g["pop"]).round(2)
    rf = g[["state_code", "data_year", "measure_code", "measure_value", "county_count"]]
    e2 = e.copy()
    e2["unh"] = e2[["unhealthy_for_sensitive_groups_days", "unhealthy_days", "very_unhealthy_days", "hazardous_days"]].sum(axis=1)
    ga = e2.groupby("state_code").apply(lambda d: pd.Series({
        "AQI_MED": round((d.median_aqi * d.days_with_aqi).sum() / d.days_with_aqi.sum(), 2),
        "AQI_UHD": round(100 * d.unh.sum() / d.days_with_aqi.sum(), 2), "county_count": d.county.nunique()}), include_groups=False).reset_index()
    aq = ga.melt(id_vars=["state_code", "county_count"], value_vars=["AQI_MED", "AQI_UHD"],
                 var_name="measure_code", value_name="measure_value")
    aq["data_year"] = 2023
    rf = pd.concat([rf, aq[rf.columns]], ignore_index=True).sort_values(["state_code", "data_year", "measure_code"])
    rf = rf[rf.state_code.isin(NAME2CODE.values())].copy()
    rf["county_count"] = rf.county_count.astype("Int64")
    save(rf, "analytics", "ods_load/state_risk_factor.csv")
    a_rf = register("Chronic-disease risk factors by state and year (ODS load)", "CareShield", None, "analytics",
                    "ods_load/state_risk_factor.csv", "csv", "state", 2022, 2023, "annual",
                    "Derived from public data", df=rf, parent=c_places)
    rf = rf.copy(); rf["data_asset_id"] = a_rf
    rm = pd.DataFrame([(k, v[0], v[1], v[2], c_aqi if k.startswith("AQI") else c_places) for k, v in MEASURES.items()],
                      columns=["measure_code", "measure_name", "factor_category", "unit", "data_asset_id"])

    # catalog: data_asset first (other tables reference it)
    cat = pd.DataFrame(assets)
    out = ROOT / "data" / "lake_load"; out.mkdir(parents=True, exist_ok=True)
    cat.to_csv(out / "data_asset.csv", index=False)
    rm.to_csv(out / "risk_measure.csv", index=False)
    popu.to_csv(out / "state_population.csv", index=False)
    inc_out.to_csv(out / "cancer_incidence_stat.csv", index=False)
    rf.to_csv(out / "state_risk_factor.csv", index=False)
    (LAKE / "_catalog").mkdir(exist_ok=True)
    (LAKE / "_catalog" / "catalog.json").write_text(json.dumps(
        [{k: (json.loads(v) if k == "schema_json" and v else v) for k, v in r.items()} for r in assets], indent=2, default=str))
    for r in assets:
        print(f"{r['data_asset_id']:>2} {r['lake_zone']:9s} {str(r['row_count']):>9s}  {r['storage_uri'].split(BUCKET + '/', 1)[1]}")

if __name__ == "__main__":
    main()
