"""
04_dmsa_tea_lhs.py - Coupled NUTS-2 dMSA and Stochastic TEA Monte Carlo Engine
Target Venue: Resources, Conservation and Recycling (Elsevier)

Reproduces results/canonical_dmsa_tea_results.json deterministically (SEED=20261130):
  - Filters Eurostat env_wastrt strictly to unit == 'T' and 2024 W121 splits
    (RCV_R, RCV_B, RCV_R_B, DSP_L_OTH, HAZ treated vs. disposed).
  - Maps apartment cohorts to RASMI OECD_EU15 multi-family (RM) and other subtypes
    to single-family (RS) across 8 construction materials and 4 structural classes.
  - Propagates TABULA/EPISCOPE Dirichlet priors (alpha=10 pre-1980, alpha=20 post-1980)
    with Netherlands structural parity and robustness sweep over alpha in {5, 50}.
  - Runs 10,000-iteration Latin Hypercube Monte Carlo for BAU, S-A, S-B, break-even
    secondary price ratios (pi*, delta_pi* 2024-Q4 vs 2026-Q2), haulage radii d*,
    and squared Spearman rank sensitivity (R2_rank).
"""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import qmc, weibull_min, spearmanr

RAW_DIR = Path("data/raw")
PROC_DIR = Path("data/processed")
OUT_DIR = Path("results")
OUT_DIR.mkdir(parents=True, exist_ok=True)

COHORTS_ES_NL_FILE = PROC_DIR / "nuts2_residential_cohorts_ES_NL_FR.csv"
COHORTS_FR_GT_FILE = PROC_DIR / "nuts2_cohorts_FR_GT_only_benchmark.csv"
RASMI_FILE = RAW_DIR / "MI_ranges_20230905.xlsx"
WASTRT_FILE = RAW_DIR / "eurostat_env_wastrt_W121_ES_NL_FR.csv"
COPI_FILE = RAW_DIR / "eurostat_sts_copi_q_I21_ES_NL_FR.csv"

COUNTRIES = ["ES", "NL", "FR"]
STRUCTURES = ["C", "M", "T", "S"]
MATERIALS = ["concrete", "brick", "wood", "steel", "glass", "plastics", "aluminum", "copper"]

N_SIM = 10_000
RANDOM_SEED = 20261130
HORIZON_START, HORIZON_END = 2025, 2050
SIGMA_REG = 0.10
PRICE_PROXY_ERR = 0.04

EC_A1_A3 = {
    "concrete": 0.14, "brick": 0.24, "wood": 0.31, "steel": 1.85,
    "glass": 1.44, "plastics": 2.53, "aluminum": 6.67, "copper": 2.71,
}
PRICE_PRIMARY_2021_EUR_T = {
    "concrete": 65.0, "brick": 110.0, "wood": 420.0, "steel": 950.0,
    "glass": 850.0, "plastics": 1600.0, "aluminum": 2400.0, "copper": 7800.0,
}
FREIGHT_EF_KG_CO2_TKM = 0.085
SORTING_EF_KG_CO2_T = 18.0
EPOCH_MIDYEAR = {
    "pre_1945": 1925, "1945_1969": 1958, "1970_1979": 1975,
    "1980_1989": 1985, "1990_1999": 1995, "2000_2009": 2005, "2010_plus": 2016,
}


def get_dirichlet_prior(country: str, epoch: str, subtype: str, alpha_override=None):
    pre80 = epoch in ("pre_1945", "1945_1969", "1970_1979")
    alpha = float(alpha_override) if alpha_override is not None else (10.0 if pre80 else 20.0)
    if country == "ES":
        if subtype == "apartment":
            p = [0.55, 0.40, 0.02, 0.03] if pre80 else [0.78, 0.16, 0.01, 0.05]
        else:
            p = [0.30, 0.65, 0.03, 0.02] if pre80 else [0.55, 0.40, 0.02, 0.03]
    elif country == "NL":
        if subtype in ("apartment", "terraced", "semi-detached"):
            p = [0.35, 0.55, 0.08, 0.02] if pre80 else [0.62, 0.30, 0.05, 0.03]
        else:
            p = [0.25, 0.60, 0.13, 0.02] if pre80 else [0.45, 0.42, 0.10, 0.03]
    else:
        if subtype == "apartment":
            p = [0.58, 0.36, 0.04, 0.02] if pre80 else [0.75, 0.17, 0.04, 0.04]
        else:
            p = [0.28, 0.60, 0.10, 0.02] if pre80 else [0.48, 0.36, 0.13, 0.03]
    return np.array(p, dtype=float), alpha


def load_inputs():
    xl = pd.ExcelFile(RASMI_FILE)
    mi_bounds = {func: {m: {} for m in MATERIALS} for func in ["RM", "RS"]}
    for mat in MATERIALS:
        df_m = xl.parse(mat)
        for func in ["RM", "RS"]:
            sub = df_m[(df_m["R5_32"] == "OECD_EU15") & (df_m["function"] == func)]
            for s in STRUCTURES:
                s_sub = sub[sub["structure"] == s]
                if not s_sub.empty:
                    lo, hi = float(s_sub["p_25"].iloc[0]), float(s_sub["p_75"].iloc[0])
                    mi_bounds[func][mat][s] = (lo, max(hi, lo + 1e-6))
                else:
                    mi_bounds[func][mat][s] = (0.0, 0.0)

    df_all = pd.read_csv(COHORTS_ES_NL_FILE)
    es_nl = df_all[(df_all["country_code"].isin(["ES", "NL"])) & (df_all["epoch"] != "UNKNOWN")][
        ["country_code", "nuts2_id", "subtype", "epoch", "is_pre_1980", "gfa_m2"]
    ].copy()
    fr_gt = pd.read_csv(COHORTS_FR_GT_FILE).rename(columns={"gfa_scaled_m2": "gfa_m2"})[
        ["country_code", "nuts2_id", "subtype", "epoch", "is_pre_1980", "gfa_m2"]
    ]
    cohorts = pd.concat([es_nl, fr_gt], ignore_index=True)
    cohorts["is_pre_1980"] = cohorts["is_pre_1980"].astype(int)
    cohorts["rasmi_func"] = np.where(cohorts["subtype"] == "apartment", "RM", "RS")

    w = pd.read_csv(WASTRT_FILE)
    w_t = w[w["unit"] == "T"].copy()
    waste_regimes = {}
    for cc in COUNTRIES:
        sub = w_t[w_t["geo"] == cc]
        tot = float(sub[(sub["wst_oper"] == "TRT") & (sub["hazard"] == "HAZ_NHAZ")]["2024"].iloc[0])
        rcv_r = float(sub[(sub["wst_oper"] == "RCV_R") & (sub["hazard"] == "HAZ_NHAZ")]["2024"].iloc[0])
        rcv_b = float(sub[(sub["wst_oper"] == "RCV_B") & (sub["hazard"] == "HAZ_NHAZ")]["2024"].iloc[0])
        rcv_rb = float(sub[(sub["wst_oper"] == "RCV_R_B") & (sub["hazard"] == "HAZ_NHAZ")]["2024"].iloc[0])
        dsp_l = float(sub[(sub["wst_oper"] == "DSP_L_OTH") & (sub["hazard"] == "HAZ_NHAZ")]["2024"].iloc[0])
        haz_trt = float(sub[(sub["wst_oper"] == "TRT") & (sub["hazard"] == "HAZ")]["2024"].iloc[0])
        haz_dsp = float(sub[(sub["wst_oper"] == "DSP_L_OTH") & (sub["hazard"] == "HAZ")]["2024"].iloc[0])
        haz_rcy = float(sub[(sub["wst_oper"] == "RCV_R") & (sub["hazard"] == "HAZ")]["2024"].iloc[0])
        waste_regimes[cc] = {
            "year": "2024",
            "trt_Mt": round(tot / 1e6, 2),
            "headline_recovery_RCV_R_B_pct": round(100 * rcv_rb / tot, 2),
            "recycling_RCV_R_pct": round(100 * rcv_r / tot, 2),
            "backfill_RCV_B_pct": round(100 * rcv_b / tot, 2),
            "disposal_DSP_L_OTH_pct": round(100 * dsp_l / tot, 2),
            "haz_trt_share": round(haz_trt / tot, 6),
            "haz_trt_pct": round(100 * haz_trt / tot, 4),
            "haz_disposal_share": round(haz_dsp / tot, 6),
            "haz_recycled_of_haz_pct": round(100 * haz_rcy / max(haz_trt, 1.0), 1),
        }

    p = pd.read_csv(COPI_FILE)
    p = p[p["indic_bt"] == "PRC_PRR"]
    price_anchors = {}
    for cc in COUNTRIES:
        row = p[p["geo"] == cc].iloc[0]
        p_2024, p_2026 = float(row["2024-Q4"]), float(row["2026-Q2"])
        price_anchors[cc] = {
            "I21_2024Q4": round(p_2024, 2),
            "I21_2026Q2": round(p_2026, 2),
            "pct_change_24Q4_to_26Q2": round(100 * (p_2026 / p_2024 - 1), 2),
        }
    return cohorts, mi_bounds, waste_regimes, price_anchors


def cohort_outflow_fraction(epoch: str, mean_life: np.ndarray, shape_k: float = 3.5):
    age_2025 = max(1.0, HORIZON_START - EPOCH_MIDYEAR[epoch])
    age_2050 = HORIZON_END - EPOCH_MIDYEAR[epoch]
    cdf_25 = weibull_min.cdf(age_2025, c=shape_k, scale=mean_life)
    cdf_50 = weibull_min.cdf(age_2050, c=shape_k, scale=mean_life)
    surv_25 = np.maximum(1.0 - cdf_25, 1e-6)
    return np.clip((cdf_50 - cdf_25) / surv_25, 0.0, 0.95)


def run_mc(cohorts, mi_bounds, waste_regimes, price_anchors, alpha_override=None):
    rng = np.random.default_rng(RANDOM_SEED)
    sampler = qmc.LatinHypercube(d=8, seed=RANDOM_SEED)
    u = sampler.random(n=N_SIM)

    life_bau = 70.0 + u[:, 0] * 30.0
    life_ext_sa = 15.0 + u[:, 1] * 10.0
    reuse_bau = 0.01 + u[:, 2] * 0.04
    reuse_sb = 0.10 + u[:, 3] * 0.20
    carbon_price = 60.0 + u[:, 4] * 120.0
    decon_premium = 0.15 + u[:, 5] * 0.25
    proxy_err = 1.0 + (u[:, 6] * 2.0 - 1.0) * PRICE_PROXY_ERR
    reg_disp = np.clip(rng.normal(1.0, SIGMA_REG, size=N_SIM), 0.70, 1.30)

    mi_draws = {func: {} for func in ["RM", "RS"]}
    for func in ["RM", "RS"]:
        for m in MATERIALS:
            mi_draws[func][m] = np.column_stack([
                rng.uniform(mi_bounds[func][m][s][0], mi_bounds[func][m][s][1], size=N_SIM)
                for s in STRUCTURES
            ])

    summary = {}
    for cc in COUNTRIES:
        c_df = cohorts[cohorts["country_code"] == cc]
        w_reg, p_anc = waste_regimes[cc], price_anchors[cc]

        mass_bau, mass_sa, mass_sb = np.zeros(N_SIM), np.zeros(N_SIM), np.zeros(N_SIM)
        ec_bau, ec_sa, ec_sb = np.zeros(N_SIM), np.zeros(N_SIM), np.zeros(N_SIM)
        haz_trt_bau, haz_dsp_bau = np.zeros(N_SIM), np.zeros(N_SIM)

        agg_df = c_df.groupby(["epoch", "subtype", "rasmi_func", "is_pre_1980"], as_index=False)["gfa_m2"].sum()
        for _, row in agg_df.iterrows():
            gfa = float(row["gfa_m2"])
            ep, sub, func, pre80 = row["epoch"], row["subtype"], row["rasmi_func"], int(row["is_pre_1980"])
            prior_p, alpha = get_dirichlet_prior(cc, ep, sub, alpha_override)
            p_struct = rng.dirichlet(alpha * prior_p, size=N_SIM)
            f_bau = cohort_outflow_fraction(ep, life_bau)
            f_sa = cohort_outflow_fraction(ep, life_bau + life_ext_sa)

            cohort_mass_t = np.zeros(N_SIM)
            cohort_ec_tco2 = np.zeros(N_SIM)
            for m in MATERIALS:
                mi_kg_m2 = np.sum(p_struct * mi_draws[func][m], axis=1)
                m_tonnes = (gfa * mi_kg_m2) / 1000.0
                cohort_mass_t += m_tonnes
                cohort_ec_tco2 += m_tonnes * EC_A1_A3[m]

            out_bau_t, out_sa_t = cohort_mass_t * f_bau, cohort_mass_t * f_sa
            mass_bau += out_bau_t * (1.0 - reuse_bau)
            mass_sa += out_sa_t * (1.0 - reuse_bau)
            mass_sb += out_bau_t * (1.0 - reuse_sb)
            ec_bau += cohort_ec_tco2 * f_bau * (1.0 - reuse_bau)
            ec_sa += cohort_ec_tco2 * f_sa * (1.0 - reuse_bau)
            ec_sb += cohort_ec_tco2 * f_bau * (1.0 - reuse_sb)

            if pre80 == 1:
                haz_trt_bau += out_bau_t * w_reg["haz_trt_share"]
                haz_dsp_bau += out_bau_t * w_reg["haz_disposal_share"]

        pi_24_d, pi_26_d, dpi_d, d_star = {}, {}, {}, {}
        for m in ["steel", "wood", "concrete", "brick"]:
            p_base = PRICE_PRIMARY_2021_EUR_T[m]
            p_24 = p_base * (p_anc["I21_2024Q4"] / 100.0) * proxy_err * reg_disp
            p_26 = p_base * (p_anc["I21_2026Q2"] / 100.0) * proxy_err * reg_disp
            c_credit = EC_A1_A3[m] * carbon_price
            pi_24 = (p_24 + c_credit - p_24 * decon_premium) / p_24
            pi_26 = (p_26 + c_credit - p_26 * decon_premium) / p_26
            pi_24_d[m] = round(float(np.median(pi_24)), 4)
            pi_26_d[m] = round(float(np.median(pi_26)), 4)
            dpi_d[m] = round(float(np.median(pi_26 - pi_24)), 4)
            d_star[m] = round(float(max(0.0, (EC_A1_A3[m] * 1000.0 - SORTING_EF_KG_CO2_T) / FREIGHT_EF_KG_CO2_TKM)), 1)

        def pct(arr, scale=1e6):
            return {"p05": round(float(np.percentile(arr, 5) / scale), 2),
                    "p50": round(float(np.median(arr) / scale), 2),
                    "p95": round(float(np.percentile(arr, 95) / scale), 2)}

        summary[cc] = {
            "waste_regime_2024": w_reg,
            "price_anchors_PRC_PRR": p_anc,
            "primary_material_Mt": {"BAU": pct(mass_bau), "S_A": pct(mass_sa), "S_B": pct(mass_sb)},
            "embodied_carbon_MtCO2e": {"BAU": pct(ec_bau), "S_A": pct(ec_sa), "S_B": pct(ec_sb)},
            "median_reduction_pct": {
                "S_A_mass": round(float(np.median(100 * (1 - mass_sa / mass_bau))), 1),
                "S_B_mass": round(float(np.median(100 * (1 - mass_sb / mass_bau))), 1),
                "S_A_ec": round(float(np.median(100 * (1 - ec_sa / ec_bau))), 1),
                "S_B_ec": round(float(np.median(100 * (1 - ec_sb / ec_bau))), 1),
            },
            "haz_trt_BAU_kt": pct(haz_trt_bau, 1e3),
            "haz_disposal_BAU_kt": pct(haz_dsp_bau, 1e3),
            "pi_star_2024Q4": pi_24_d,
            "pi_star_2026Q2": pi_26_d,
            "delta_pi_star": dpi_d,
            "d_star_km": d_star,
            "rank_r2": {
                "weibull_life": round(float(spearmanr(life_bau, ec_bau).statistic ** 2), 3),
                "reuse_sb": round(float(spearmanr(reuse_sb, ec_sb).statistic ** 2), 3),
                "mi_concrete_RM": round(float(spearmanr(mi_draws["RM"]["concrete"][:, 0], ec_bau).statistic ** 2), 3),
                "mi_steel_RM": round(float(spearmanr(mi_draws["RM"]["steel"][:, 0], ec_bau).statistic ** 2), 3),
            },
        }
    return summary


if __name__ == "__main__":
    inputs = load_inputs()
    main_res = run_mc(*inputs, alpha_override=None)
    sens_a5 = run_mc(*inputs, alpha_override=5.0)
    sens_a50 = run_mc(*inputs, alpha_override=50.0)
    dirichlet_sens = {
        cc: {
            "BAU_EC_p50_base": main_res[cc]["embodied_carbon_MtCO2e"]["BAU"]["p50"],
            "BAU_EC_p50_alpha5": sens_a5[cc]["embodied_carbon_MtCO2e"]["BAU"]["p50"],
            "BAU_EC_p50_alpha50": sens_a50[cc]["embodied_carbon_MtCO2e"]["BAU"]["p50"],
            "max_pct_diff": round(max(
                abs(sens_a5[cc]["embodied_carbon_MtCO2e"]["BAU"]["p50"] - main_res[cc]["embodied_carbon_MtCO2e"]["BAU"]["p50"]),
                abs(sens_a50[cc]["embodied_carbon_MtCO2e"]["BAU"]["p50"] - main_res[cc]["embodied_carbon_MtCO2e"]["BAU"]["p50"]),
            ) / main_res[cc]["embodied_carbon_MtCO2e"]["BAU"]["p50"] * 100, 3),
        }
        for cc in COUNTRIES
    }
    out = {"main_results": main_res, "dirichlet_alpha_sensitivity": dirichlet_sens}
    (OUT_DIR / "canonical_dmsa_tea_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("Wrote results/canonical_dmsa_tea_results.json")
