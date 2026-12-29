"""
03b_harmonise_cohorts.py - Harmonised NUTS-2 cohorts (v2)

Applies two rules uniformly to Spain, the Netherlands and France, starting from the
cohort table written by 03_nuts2_cohorts.py (data/processed/nuts2_residential_cohorts_ES_NL_FR.csv):

1. Missing construction year: within each NUTS-2 region, cohorts with an observed
   construction year are rescaled so that their floor area (and building count) sum to
   the region's full EUBUCCO total. In v1 this was applied to France only; Spain and the
   Netherlands silently dropped unknown-age floor area (7.1% and 1.1%).
2. Territorial scope: the main analysis covers mainland regions only. Island and enclave
   regions are excluded (ES53 Illes Balears, ES63 Ceuta, ES64 Melilla, ES70 Canarias,
   FRM0 Corse). A second file keeps all regions for sensitivity analysis.

Outputs:
  data/processed/cohorts_v2_mainland.csv
  data/processed/cohorts_v2_all_regions.csv
  results/v2/harmonisation_log.json
"""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data/processed/nuts2_residential_cohorts_ES_NL_FR.csv"
FR_GT = ROOT / "data/processed/nuts2_cohorts_FR_GT_only_benchmark.csv"
OUT_DIR = ROOT / "data/processed"
LOG_DIR = ROOT / "results/v2"
LOG_DIR.mkdir(parents=True, exist_ok=True)

NON_MAINLAND = {"ES53": "Illes Balears", "ES63": "Ceuta", "ES64": "Melilla",
                "ES70": "Canarias", "FRM0": "Corse"}


def harmonise(df: pd.DataFrame) -> pd.DataFrame:
    tot = df.groupby(["country_code", "nuts2_id"]).agg(
        gfa_total=("gfa_m2", "sum"), bldg_total=("building_count", "sum")).reset_index()
    known = df[df["epoch"] != "UNKNOWN"].copy()
    kn = known.groupby(["country_code", "nuts2_id"]).agg(
        gfa_known=("gfa_m2", "sum"), bldg_known=("building_count", "sum")).reset_index()
    f = tot.merge(kn, on=["country_code", "nuts2_id"], how="left")
    f["gfa_scale"] = f["gfa_total"] / f["gfa_known"]
    f["bldg_scale"] = f["bldg_total"] / f["bldg_known"]
    known = known.merge(f[["country_code", "nuts2_id", "gfa_scale", "bldg_scale"]],
                        on=["country_code", "nuts2_id"])
    known["gfa_m2_raw_known"] = known["gfa_m2"]
    known["gfa_m2"] = known["gfa_m2"] * known["gfa_scale"]
    known["building_count"] = known["building_count"] * known["bldg_scale"]
    agg = (known.groupby(["country_code", "nuts2_id", "subtype", "epoch", "is_pre_1980"], as_index=False)
           .agg(gfa_m2=("gfa_m2", "sum"), gfa_m2_raw_known=("gfa_m2_raw_known", "sum"),
                building_count=("building_count", "sum"),
                building_count_subtype_estimated=("building_count_subtype_estimated", "sum")))
    agg["is_pre_1980"] = agg["is_pre_1980"].astype(int)
    return agg


def main():
    raw = pd.read_csv(SRC)
    h_all = harmonise(raw)
    h_main = h_all[~h_all["nuts2_id"].isin(NON_MAINLAND)].copy()
    h_all.to_csv(OUT_DIR / "cohorts_v2_all_regions.csv", index=False)
    h_main.to_csv(OUT_DIR / "cohorts_v2_mainland.csv", index=False)

    # Check: France harmonised here must equal the v1 France ground-truth benchmark
    fr_v1 = pd.read_csv(FR_GT)["gfa_scaled_m2"].sum()
    fr_v2 = h_all.loc[h_all.country_code == "FR", "gfa_m2"].sum()

    log = {"rule": "regional rescaling of known-age cohorts to NUTS-2 totals, all countries",
           "non_mainland_excluded": NON_MAINLAND, "countries": {},
           "check_FR_matches_v1_benchmark": bool(abs(fr_v1 - fr_v2) / fr_v1 < 1e-9)}
    for cc in ["ES", "NL", "FR"]:
        r = raw[raw.country_code == cc]
        a = h_all[h_all.country_code == cc]
        m = h_main[h_main.country_code == cc]
        log["countries"][cc] = {
            "regions_all": int(a.nuts2_id.nunique()), "regions_mainland": int(m.nuts2_id.nunique()),
            "buildings_all": int(round(r.building_count.sum())),
            "buildings_mainland": int(round(m.building_count.sum())),
            "gfa_km2_all": round(r.gfa_m2.sum() / 1e6, 1),
            "gfa_km2_mainland": round(m.gfa_m2.sum() / 1e6, 1),
            "unknown_age_gfa_share": round(r.loc[r.epoch == "UNKNOWN", "gfa_m2"].sum() / r.gfa_m2.sum(), 4),
            "pre1980_gfa_share_mainland": round(m.loc[m.is_pre_1980 == 1, "gfa_m2"].sum() / m.gfa_m2.sum(), 4),
            "apartment_gfa_share_mainland": round(m.loc[m.subtype == "apartment", "gfa_m2"].sum() / m.gfa_m2.sum(), 4),
            "subtype_estimated_share_buildings": round(r.building_count_subtype_estimated.sum() / r.building_count.sum(), 4),
        }
    (LOG_DIR / "harmonisation_log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
    print(json.dumps(log, indent=2))


if __name__ == "__main__":
    main()
