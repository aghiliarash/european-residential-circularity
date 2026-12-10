"""
04_run_model_v2.py - Runs the calibrated v2 ensemble and all sensitivity cases.

Inputs:  data/processed/cohorts_v2_mainland.csv, cohorts_v2_all_regions.csv (03b),
         data/raw/MI_ranges_20230905.xlsx, eurostat_env_wastrt_W121_ES_NL_FR.csv,
         eurostat_sts_copi_q_I21_ES_NL_FR.csv, data/calibration/calibration_targets.csv
Outputs: results/v2/model_v2_results.json, regional_results.csv, draws_summary.csv.gz,
         calibration_posterior.csv
Deterministic: SEED = 20261130.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import qmc

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_v2 as M  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/v2"
OUT.mkdir(parents=True, exist_ok=True)
SEED = 20261130
N = 10_000
N_PRIOR = 400_000

NON_MAINLAND = ["ES53", "ES63", "ES64", "ES70", "FRM0"]


def q(a, s=1.0, d=3):
    a = np.asarray(a) / s
    return {"p05": round(float(np.percentile(a, 5)), d), "p50": round(float(np.median(a)), d),
            "p95": round(float(np.percentile(a, 95)), d)}


def load_targets():
    t = pd.read_csv(ROOT / "data/calibration/calibration_targets.csv")
    get = lambda p, c: t[(t.parameter == p) & (t.country == c)].iloc[0]
    bands = {c: (float(get("annual_demolition_rate_band", c)["low"]), float(get("annual_demolition_rate_band", c)["high"]))
             for c in M.COUNTRIES}
    usable_km2 = {
        "NL": float(get("dwelling_stock_2024", "NL")["value"]) * float(get("mean_usable_area_2024", "NL")["value"]) / 1e6,
        "FR": float(get("dwelling_stock_2025", "FR")["value"]) * float(get("mean_area_main_residence_2024", "FR")["value"]) / 1e6,
        "ES": float(get("dwelling_stock_2021", "ES")["value"]) * float(get("mean_dwelling_size_2023", "ES")["value"]) / 1e6,
    }
    return bands, usable_km2


def load_waste():
    w = pd.read_csv(ROOT / "data/raw/eurostat_env_wastrt_W121_ES_NL_FR.csv")
    w = w[w.unit == "T"]
    out = {}
    for cc in M.COUNTRIES:
        s = w[w.geo == cc]
        g = lambda op, hz="HAZ_NHAZ": float(s[(s.wst_oper == op) & (s.hazard == hz)]["2024"].iloc[0])
        tot = g("TRT")
        out[cc] = {"trt_t": tot, "rcv_r_share": g("RCV_R") / tot, "rcv_b_share": g("RCV_B") / tot,
                   "headline_share": g("RCV_R_B") / tot, "dsp_share": g("DSP_L_OTH") / tot,
                   "haz_trt_share": g("TRT", "HAZ") / tot, "haz_dsp_share": g("DSP_L_OTH", "HAZ") / tot,
                   "haz_recycled_share_of_haz": g("RCV_R", "HAZ") / max(g("TRT", "HAZ"), 1.0)}
    return out


def load_prices():
    p = pd.read_csv(ROOT / "data/raw/eurostat_sts_copi_q_I21_ES_NL_FR.csv")
    p = p[p.indic_bt == "PRC_PRR"]
    return {cc: (float(p[p.geo == cc]["2024-Q4"].iloc[0]), float(p[p.geo == cc]["2026-Q2"].iloc[0])) for cc in M.COUNTRIES}


def epoch_shares(coh):
    s = coh.groupby("epoch")["gfa_m2"].sum()
    return (s / s.sum()).to_dict()


def build_draws(posterior, u, cc):
    k_post, L_post = posterior
    idx = np.minimum((u[:, 0] * len(k_post)).astype(int), len(k_post) - 1)
    lo = lambda r, x: r[0] + x * (r[1] - r[0])
    return {"k": k_post[idx], "L": L_post[idx], "dL": lo(M.DELTA_L, u[:, 1]),
            "r_bau": lo(M.REUSE_BAU, u[:, 2]), "r_sb": lo(M.REUSE_SB, u[:, 3]),
            "carbon_price": lo(M.CARBON_PRICE, u[:, 4]), "decon": lo(M.DECON_PREMIUM, u[:, 5]),
            "proxy": lo(M.PROXY_ERR, u[:, 6]), "g": lo(M.GROSS_TO_USABLE, u[:, 7]),
            "phi": lo(M.REFURB_PHI, u[:, 8]), "theta_nl": lo(M.NL_MULTIFAMILY_SHARE, u[:, 9]),
            "agg_credit": lo(M.AGG_CREDIT, u[:, 10])}


def run_case(cohorts, mi, waste, posteriors, usable_km2, raw_gfa_km2, u, seed_offset=0,
             anchored=True, prior_shift=None, fixed_prior=None):
    res, draws_all = {}, {}
    for i, cc in enumerate(M.COUNTRIES):
        coh = cohorts[cohorts.country_code == cc]
        if fixed_prior is not None:
            kk = np.full(N, fixed_prior[0]); LL = fixed_prior[1][0] + u[:, 0] * (fixed_prior[1][1] - fixed_prior[1][0])
            d = build_draws((np.array([0.0]), np.array([0.0])), u, cc)
            d["k"], d["L"] = kk, LL
        else:
            d = build_draws(posteriors[cc], u, cc)
        anchor = (usable_km2[cc] * d["g"] / raw_gfa_km2[cc]) if anchored else np.ones(N)
        rng = np.random.default_rng(SEED + 101 * (i + 1) + seed_offset)
        res[cc] = M.country_ensemble(cc, coh, d, mi, waste[cc], anchor, rng, prior_shift)
        res[cc]["anchor"] = anchor
        draws_all[cc] = d
    return res, draws_all


def main():
    bands, usable_km2 = load_targets()
    waste = load_waste()
    prices = load_prices()
    coh_main = pd.read_csv(ROOT / "data/processed/cohorts_v2_mainland.csv")
    coh_all = pd.read_csv(ROOT / "data/processed/cohorts_v2_all_regions.csv")
    raw_gfa_km2 = {cc: coh_all[coh_all.country_code == cc].gfa_m2.sum() / 1e6 for cc in M.COUNTRIES}
    rasmi = M.load_rasmi(ROOT / "data/raw/MI_ranges_20230905.xlsx")
    mi = M.sample_mi(rasmi, N, SEED + 7)
    u = qmc.LatinHypercube(d=11, seed=SEED).random(N)

    # ---- calibration ---------------------------------------------------------------
    posteriors, calib = {}, {}
    post_rows = []
    for i, cc in enumerate(M.COUNTRIES):
        es = epoch_shares(coh_main[coh_main.country_code == cc])
        k, L, rate, info = M.calibrate(es, bands[cc], N_PRIOR, SEED + i)
        posteriors[cc] = (k, L)
        v1_rate = M.stock_annual_rate(es, np.full(2001, 3.5), np.linspace(70, 100, 2001))
        calib[cc] = {**info, "band_per_yr": bands[cc], "k_posterior": q(k, d=2), "L_posterior": q(L, d=1),
                     "corr_k_L": round(float(np.corrcoef(k, L)[0, 1]), 3),
                     "v1_prior_rate_2025": q(v1_rate, d=5), "epoch_gfa_shares": {e: round(v, 4) for e, v in es.items()}}
        post_rows.append(pd.DataFrame({"country": cc, "k": k, "L": L, "rate_2025": rate}))
    pd.concat(post_rows).to_csv(OUT / "calibration_posterior.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})

    # ---- main and sensitivity cases ----------------------------------------------------
    main_res, main_draws = run_case(coh_main, mi, waste, posteriors, usable_km2, raw_gfa_km2, u)
    cases = {
        "uncalibrated_v1_lifetimes": run_case(coh_main, mi, waste, posteriors, usable_km2, raw_gfa_km2, u,
                                              anchored=False, fixed_prior=(3.5, (70.0, 100.0)))[0],
        "no_floor_area_anchoring": run_case(coh_main, mi, waste, posteriors, usable_km2, raw_gfa_km2, u, anchored=False)[0],
        "all_regions_incl_islands": run_case(coh_all, mi, waste, posteriors, usable_km2, raw_gfa_km2, u)[0],
        "dirichlet_prior_shift_concrete": run_case(coh_main, mi, waste, posteriors, usable_km2, raw_gfa_km2, u, prior_shift="concrete")[0],
        "dirichlet_prior_shift_masonry": run_case(coh_main, mi, waste, posteriors, usable_km2, raw_gfa_km2, u, prior_shift="masonry")[0],
        "dirichlet_reseeded": run_case(coh_main, mi, waste, posteriors, usable_km2, raw_gfa_km2, u, seed_offset=999)[0],
    }

    summary = {"settings": {"seed": SEED, "n_draws": N, "n_prior_abc": N_PRIOR, "non_mainland_excluded": NON_MAINLAND,
                            "usable_floor_area_km2": {k: round(v, 1) for k, v in usable_km2.items()},
                            "eubucco_gfa_km2_all_regions": {k: round(v, 1) for k, v in raw_gfa_km2.items()}},
               "calibration": calib, "waste_2024": waste, "countries": {}, "sensitivity_cases": {},
               "economics": {}, "haulage": {}, "first_order_indices": {}}

    for cc in M.COUNTRIES:
        r, d = main_res[cc], main_draws[cc]
        summary["countries"][cc] = {
            "regions": len(r["regions"]),
            "anchor_factor": q(r["anchor"], d=3),
            "gfa_modelled_km2": q(r["gfa_total"], 1e6, 1),
            "stock_mass_Mt": q(r["stock_mass"], 1e6, 1),
            "implied_rate_2025_pct_per_yr": q(r["rate_2025"] * 100, d=3),
            "retired_share_2025_2050_pct": q(r["retired_share"] * 100, d=2),
            "outflow_Mt": q(r["out_mass"], 1e6, 2),
            "primary_demand_Mt": {"BAU": q(r["mass_bau"], 1e6, 2), "S_A": q(r["mass_sa"], 1e6, 2), "S_B": q(r["mass_sb"], 1e6, 2)},
            "embodied_carbon_MtCO2e": {"BAU": q(r["ec_bau"], 1e6, 2), "S_A_gross": q(r["ec_sa_gross"], 1e6, 2),
                                       "S_A_refurbishment": q(r["refurb"], 1e6, 2), "S_A_net": q(r["ec_sa_net"], 1e6, 2),
                                       "S_B": q(r["ec_sb"], 1e6, 2)},
            "saving_pct": {"S_A_gross": q(100 * r["gap_sa_gross"], d=1), "S_A_net": q(100 * r["gap_sa_net"], d=1),
                           "S_B": q(100 * r["gap_sb"], d=1)},
            "prob_SA_net_exceeds_SB": round(float(np.mean(r["gap_sa_net"] > r["gap_sb"])), 3),
            "breakeven_reuse_rate_pct": q(100 * r["r_star"], d=1),
            "breakeven_refurbishment_phi": q(r["phi_star"], d=3),
            "carbon_per_t_demolished_tCO2e": q(r["ec_per_t_structure"], d=3),
            "mineral_outflow_Mt": q(r["out_min"], 1e6, 2),
            "mineral_headline_recovered_Mt": q(r["out_min"] * waste[cc]["headline_share"], 1e6, 2),
            "mineral_recycled_Mt": q(r["min_rcy"], 1e6, 2), "mineral_backfilled_Mt": q(r["min_bf"], 1e6, 2),
            "carbon_from_recycling_ktCO2e": q(r["carbon_from_recycling"], 1e3, 1),
            "carbon_from_backfill_ktCO2e": q(r["carbon_from_backfill"], 1e3, 1),
            "carbon_from_mineral_recovery_pct_of_BAU": q(100 * (r["carbon_from_recycling"] + r["carbon_from_backfill"]) / r["ec_bau"], d=3),
            "brick_share_of_mineral_outflow_pct": q(100 * r["out_brk"] / r["out_min"], d=1),
            "carbon_impr_recycled_share_pct_of_BAU": q(100 * r["carbon_impr_reported_share"] / r["ec_bau"], d=1),
            "carbon_impr_all_mineral_pct_of_BAU": q(100 * r["carbon_impr_full"] / r["ec_bau"], d=1),
            "haz_treated_kt": q(r["haz_trt"], 1e3, 1), "haz_disposed_kt": q(r["haz_dsp"], 1e3, 1),
        }
        # Economics: required discount on secondary material, 2024-Q4 and 2026-Q2
        econ = {}
        for m in ["steel", "wood", "concrete", "brick"]:
            p24 = M.PRICE_2021[m] * prices[cc][0] / 100 * d["proxy"]
            p26 = M.PRICE_2021[m] * prices[cc][1] / 100 * d["proxy"]
            pi24 = 1 - d["decon"] + d["carbon_price"] * M.EF[m] / p24
            pi26 = 1 - d["decon"] + d["carbon_price"] * M.EF[m] / p26
            econ[m] = {"pi_star_2024Q4": q(pi24, d=3), "pi_star_2026Q2": q(pi26, d=3),
                       "required_discount_2026Q2_pct": q(100 * (1 - pi26), d=1),
                       "delta_pi_star": q(pi26 - pi24, d=4), "prob_parity_2026Q2": round(float(np.mean(pi26 >= 1)), 3),
                       "carbon_term_2026Q2": q(d["carbon_price"] * M.EF[m] / p26, d=3)}
        summary["economics"][cc] = {"index_2024Q4": prices[cc][0], "index_2026Q2": prices[cc][1], "materials": econ}

        # First-order sensitivity
        inputs = {"Weibull shape k": d["k"], "Weibull scale L": d["L"], "Lifetime extension": d["dL"],
                  "Refurbishment share phi": d["phi"], "BAU reuse": d["r_bau"], "S-B reuse": d["r_sb"],
                  "Gross-to-usable factor g": d["g"], "MI concrete RM-C": mi["RM"]["concrete"][:, 0],
                  "MI concrete RS-C": mi["RS"]["concrete"][:, 0], "MI brick RS-M": mi["RS"]["brick"][:, 1],
                  "MI steel RM-C": mi["RM"]["steel"][:, 0]}
        if cc == "NL":
            inputs["NL multi-family share"] = d["theta_nl"]
        summary["first_order_indices"][cc] = {
            out: {name: round(M.first_order_index(x, r[key]), 3) for name, x in inputs.items()}
            for out, key in [("BAU embodied carbon", "ec_bau"), ("S-A net saving share", "gap_sa_net"),
                             ("S-A minus S-B saving", None)] if key is not None}
        diff = r["gap_sa_net"] - r["gap_sb"]
        summary["first_order_indices"][cc]["S-A minus S-B saving"] = {name: round(M.first_order_index(x, diff), 3)
                                                                       for name, x in inputs.items()}
        summary["first_order_indices"][cc]["joint_k_L"] = {
            "BAU embodied carbon": round(M.joint_index(d["k"], d["L"], r["ec_bau"]), 3),
            "S-A net saving share": round(M.joint_index(d["k"], d["L"], r["gap_sa_net"]), 3),
            "S-A minus S-B saving": round(M.joint_index(d["k"], d["L"], diff), 3)}
        kb = {"k 1.5-2.5": (1.5, 2.5), "k 2.5-4.0": (2.5, 4.0), "k 4.0-6.0": (4.0, 6.0)}
        summary["countries"][cc]["by_weibull_shape"] = {
            lab: {"share_of_draws": round(float(np.mean((d["k"] >= a) & (d["k"] < b))), 3),
                  "S_A_net_pct": q(100 * r["gap_sa_net"][(d["k"] >= a) & (d["k"] < b)], d=1),
                  "prob_SA_net_exceeds_SB": round(float(np.mean((r["gap_sa_net"] > r["gap_sb"])[(d["k"] >= a) & (d["k"] < b)])), 3)}
            for lab, (a, b) in kb.items()}
        summary["countries"][cc]["share_draws_phi_star_negative"] = round(float(np.mean(r["phi_star"] < 0)), 3)

    # Haulage break-even distances (km)
    summary["haulage"] = {
        "component_reuse_upper_bound_km": {m: round(max(0.0, (M.EF[m] * 1000 - M.SORT_EF) / M.FREIGHT_EF), 1)
                                           for m in ["concrete", "brick", "wood", "steel"]},
        "aggregate_recycling_km": {"ICE_processing": round(max(0.0, (M.EF_AGG_VIRGIN - M.EF_AGG_RECYCLED) / M.FREIGHT_EF), 1),
                                   "zero_processing_best_case": round(M.EF_AGG_VIRGIN / M.FREIGHT_EF, 1)},
    }

    for name, res in cases.items():
        summary["sensitivity_cases"][name] = {
            cc: {"embodied_carbon_BAU_MtCO2e": q(res[cc]["ec_bau"], 1e6, 2),
                 "outflow_Mt": q(res[cc]["out_mass"], 1e6, 2),
                 "implied_rate_2025_pct_per_yr": q(res[cc]["rate_2025"] * 100, d=3),
                 "S_A_net_saving_pct": q(100 * res[cc]["gap_sa_net"], d=1),
                 "S_A_gross_saving_pct": q(100 * res[cc]["gap_sa_gross"], d=1),
                 "S_B_saving_pct": q(100 * res[cc]["gap_sb"], d=1),
                 "prob_SA_net_exceeds_SB": round(float(np.mean(res[cc]["gap_sa_net"] > res[cc]["gap_sb"])), 3)}
            for cc in M.COUNTRIES}

    (OUT / "model_v2_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Regional table
    rows = []
    for cc in M.COUNTRIES:
        r = main_res[cc]
        for i, reg in enumerate(r["regions"]):
            rows.append({"country": cc, "nuts2_id": reg,
                         "gfa_km2_p50": np.median(r["gfa_r"][i]) / 1e6,
                         "stock_Mt_p50": np.median(r["stock_mass_r"][i]) / 1e6,
                         "outflow_Mt_p05": np.percentile(r["out_mass_r"][i], 5) / 1e6,
                         "outflow_Mt_p50": np.median(r["out_mass_r"][i]) / 1e6,
                         "outflow_Mt_p95": np.percentile(r["out_mass_r"][i], 95) / 1e6,
                         "ec_bau_MtCO2e_p50": np.median(r["ec_new_r"][i]) / 1e6,
                         "outflow_kg_per_m2_p50": np.median(r["out_mass_r"][i] / r["gfa_r"][i]) * 1000})
    pd.DataFrame(rows).round(4).to_csv(OUT / "regional_results.csv", index=False)

    # Per-draw summary for figures
    dr = []
    for cc in M.COUNTRIES:
        r, d = main_res[cc], main_draws[cc]
        unc = cases["uncalibrated_v1_lifetimes"][cc]
        dr.append(pd.DataFrame({
            "country": cc, "k": d["k"], "L": d["L"], "dL": d["dL"], "phi": d["phi"], "r_bau": d["r_bau"], "r_sb": d["r_sb"],
            "rate_2025": r["rate_2025"], "rate_2025_uncal": unc["rate_2025"],
            "ec_bau_Mt": r["ec_bau"] / 1e6, "ec_bau_uncal_Mt": unc["ec_bau"] / 1e6,
            "gap_sa_gross": r["gap_sa_gross"], "gap_sa_net": r["gap_sa_net"], "gap_sb": r["gap_sb"],
            "gap_sa_net_uncal": unc["gap_sa_net"], "r_star": r["r_star"], "phi_star": r["phi_star"],
            "ec_per_m2_bau": r["ec_bau"] / r["gfa_total"] * 1000, "carbon_rec_share": (r["carbon_from_recycling"] + r["carbon_from_backfill"]) / r["ec_bau"],
            "out_min_Mt": r["out_min"] / 1e6}))
    pd.concat(dr).to_csv(OUT / "draws_summary.csv.gz", index=False, compression={"method": "gzip", "mtime": 0}, float_format="%.6g")
    print(json.dumps({cc: summary["countries"][cc]["saving_pct"] for cc in M.COUNTRIES}, indent=1))
    print(json.dumps(calib, indent=1))


if __name__ == "__main__":
    main()
