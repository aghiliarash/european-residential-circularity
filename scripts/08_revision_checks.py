"""
08_revision_checks.py - Additional analyses for the Journal of Cleaner Production revision.

Re-uses the v2 ensemble (same seed, draws and posteriors as 04_run_model_v2.py) and adds:
  1. Extended literature lifetime prior: k = 2.95, L ~ U(120, 150) yr (cf. Yang et al., 2022),
     without floor-area anchoring (as the conventional prior) and with anchoring.
  2. Concrete vs clay-brick split of the cementitious (improved recycling) potential.
  3. Break-even operational carbon penalty (EN 15978 Module B6) for lifetime extension:
     de*_op = (1 - phi) * e_emb / dT.
  4. Probability that selective reuse (S-B) beats lifetime extension (S-A) by Weibull-shape bin.
  5. Spanish subtype uncertainty: apartment floor-area share shifted by +/-0.10.
  6. Dynamic decarbonisation: linear 30% reduction of concrete and steel A1-A3 factors by 2050.
  7. Like-for-like comparison of the conventional uncalibrated prior (v2 pipeline) with the
     hard-coded v1 values used in Table 1.

The main results in results/v2/ are not changed. Output: results/v2/revision_checks.json and
results/v2/T7_revision_checks.csv. Deterministic: SEED = 20261130.
"""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import qmc

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model_v2 as M  # noqa: E402

spec = importlib.util.spec_from_file_location("run_v2", HERE / "04_run_model_v2.py")
R4 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R4)

ROOT = HERE.parent
OUT = ROOT / "results/v2"
SEED, N, N_PRIOR = R4.SEED, R4.N, R4.N_PRIOR
EXT_PRIOR = (2.95, (120.0, 150.0))
CONV_PRIOR = (3.5, (70.0, 100.0))
V1_BAU = {"ES": 460.7, "NL": 141.5, "FR": 810.9}      # hard-coded in 06_tables_v2.py
DECARB_2050 = 0.30


def q(a, s=1.0, d=3):
    a = np.asarray(a, dtype=float) / s
    return {"p05": round(float(np.percentile(a, 5)), d), "p50": round(float(np.median(a)), d),
            "p95": round(float(np.percentile(a, 95)), d)}


def demolished_area(coh, k, L, anchor):
    """m2 of 2025 floor area retired in 2025-2050 per draw (anchored)."""
    area = np.zeros(len(k))
    for e, a in coh.groupby("epoch")["gfa_m2"].sum().items():
        area += a * M.retirement_fraction(e, k, L)
    return area * anchor


def weighted_retirement_fraction(epoch, k, L, rate=DECARB_2050):
    """Retirement fraction 2025-2050 weighted by a linearly declining emission factor."""
    ys = M._year_points(epoch)[:, None]
    tot = np.zeros((ys.shape[0], len(np.atleast_1d(k))))
    for t in range(M.START, M.END):
        a0, a1 = t - ys, t + 1 - ys
        s0 = np.exp(-(M._cum_hazard(a0, k, L) - M._cum_hazard(M.START - ys, k, L)))
        s1 = np.exp(-(M._cum_hazard(a1, k, L) - M._cum_hazard(M.START - ys, k, L)))
        factor = 1.0 - rate * (t + 0.5 - M.START) / (M.END - M.START)
        tot += (s0 - s1) * factor
    return tot.mean(axis=0)


def main():
    bands, usable_km2 = R4.load_targets()
    waste = R4.load_waste()
    coh_main = pd.read_csv(ROOT / "data/processed/cohorts_v2_mainland.csv")
    coh_all = pd.read_csv(ROOT / "data/processed/cohorts_v2_all_regions.csv")
    raw_gfa_km2 = {cc: coh_all[coh_all.country_code == cc].gfa_m2.sum() / 1e6 for cc in M.COUNTRIES}
    rasmi = M.load_rasmi(ROOT / "data/raw/MI_ranges_20230905.xlsx")
    mi = M.sample_mi(rasmi, N, SEED + 7)
    u = qmc.LatinHypercube(d=11, seed=SEED).random(N)

    posteriors = {}
    for i, cc in enumerate(M.COUNTRIES):
        es = R4.epoch_shares(coh_main[coh_main.country_code == cc])
        k, L, _, _ = M.calibrate(es, bands[cc], N_PRIOR, SEED + i)
        posteriors[cc] = (k, L)

    args = (mi, waste, posteriors, usable_km2, raw_gfa_km2, u)
    main_res, main_draws = R4.run_case(coh_main, *args)
    conv = R4.run_case(coh_main, *args, anchored=False, fixed_prior=CONV_PRIOR)[0]
    ext = R4.run_case(coh_main, *args, anchored=False, fixed_prior=EXT_PRIOR)[0]
    ext_anch = R4.run_case(coh_main, *args, anchored=True, fixed_prior=EXT_PRIOR)[0]

    out = {"settings": {"seed": SEED, "n_draws": N, "extended_prior": {"k": EXT_PRIOR[0], "L": EXT_PRIOR[1]},
                        "conventional_prior": {"k": CONV_PRIOR[0], "L": CONV_PRIOR[1]},
                        "decarbonisation_2050": DECARB_2050},
           "countries": {}}
    rows = []

    for cc in M.COUNTRIES:
        r, d = main_res[cc], main_draws[cc]
        coh = coh_main[coh_main.country_code == cc]
        cal_rate = np.median(r["rate_2025"]); cal_ec = np.median(r["ec_bau"])
        band = bands[cc]
        res = {}

        # 1 + 7. Literature priors
        for name, case in [("conventional_prior_unanchored", conv), ("extended_prior_unanchored", ext),
                           ("extended_prior_anchored", ext_anch)]:
            c = case[cc]
            res[name] = {
                "rate_2025_pct": q(100 * c["rate_2025"], d=3),
                "rate_ratio_to_calibrated_median": round(float(np.median(c["rate_2025"]) / cal_rate), 1),
                "rate_ratio_to_band_upper": round(float(np.median(c["rate_2025"]) / band[1]), 1),
                "rate_ratio_to_band_lower": round(float(np.median(c["rate_2025"]) / band[0]), 1),
                "ec_bau_MtCO2e": q(c["ec_bau"], 1e6, 1),
                "ec_ratio_to_calibrated_median": round(float(np.median(c["ec_bau"]) / cal_ec), 1),
                "retired_share_pct": q(100 * c["retired_share"], d=1),
                "S_A_net_pct": q(100 * c["gap_sa_net"], d=1),
                "prob_SA_net_exceeds_SB": round(float(np.mean(c["gap_sa_net"] > c["gap_sb"])), 3)}
        res["v1_hardcoded_BAU_MtCO2e"] = V1_BAU[cc]
        res["v1_ratio_to_calibrated_median"] = round(V1_BAU[cc] / (cal_ec / 1e6), 1)

        # 2. Concrete vs brick cementitious split (recycled share, % of BAU carbon)
        rs = waste[cc]["rcv_r_share"]
        con = r["out_con"] * M.IMPR_CREDIT["concrete"] / 1000 * rs
        brk = r["out_brk"] * M.IMPR_CREDIT["brick"] / 1000 * rs
        res["cementitious_split"] = {
            "combined_pct_of_BAU": q(100 * (con + brk) / r["ec_bau"], d=1),
            "concrete_pct_of_BAU": q(100 * con / r["ec_bau"], d=2),
            "brick_pct_of_BAU": q(100 * brk / r["ec_bau"], d=1),
            "brick_share_of_combined_potential_pct": q(100 * brk / (con + brk), d=1),
            "brick_share_of_mineral_outflow_mass_pct": q(100 * r["out_brk"] / r["out_min"], d=1),
            "concrete_share_of_mineral_outflow_mass_pct": q(100 * r["out_con"] / r["out_min"], d=1),
            "recycled_share_of_treated": round(rs, 4)}

        # 3. Module B6 break-even operational penalty
        area_b = demolished_area(coh, d["k"], d["L"], r["anchor"])
        area_a = demolished_area(coh, d["k"], d["L"] + d["dL"], r["anchor"])
        ec_new = r["ec_bau"] / (1 - d["r_bau"])                 # A1-A3 of replacement, before reuse
        e_emb = ec_new / area_b * 1000                            # kg CO2e per m2 GFA rebuilt
        avoided_new = ec_new - r["ec_sa_gross"] / (1 - d["r_bau"])
        e_emb_avoided = avoided_new / np.maximum(area_b - area_a, 1e-9) * 1000
        b6_dL = (1 - d["phi"]) * e_emb_avoided / d["dL"]
        b6_20 = (1 - d["phi"]) * e_emb_avoided / 20.0
        res["module_B6"] = {
            "e_emb_replacement_kg_per_m2": q(e_emb, d=0),
            "e_emb_avoided_by_SA_kg_per_m2": q(e_emb_avoided, d=0),
            "breakeven_penalty_dT_eq_dL_kg_per_m2_yr": q(b6_dL, d=1),
            "breakeven_penalty_dT_20yr_kg_per_m2_yr": q(b6_20, d=1)}

        # 4. Ranking by Weibull shape
        sb_wins = r["gap_sb"] > r["gap_sa_net"]
        res["SB_beats_SA_by_k"] = {}
        for lab, (a, b) in {"k<2.5": (0, 2.5), "k<3.0": (0, 3.0), "k 3.0-4.0": (3.0, 4.0), "k>4.0": (4.0, 99)}.items():
            sel = (d["k"] >= a) & (d["k"] < b)
            res["SB_beats_SA_by_k"][lab] = {"share_of_draws": round(float(sel.mean()), 3),
                                            "prob_SB_beats_SA": round(float(sb_wins[sel].mean()), 3),
                                            "S_A_net_pct": q(100 * r["gap_sa_net"][sel], d=1)}
        res["joint_kL_index"] = {
            "S_A_net_saving": round(M.joint_index(d["k"], d["L"], r["gap_sa_net"]), 3),
            "S_A_minus_S_B": round(M.joint_index(d["k"], d["L"], r["gap_sa_net"] - r["gap_sb"]), 3),
            "S_B_reuse_first_order_on_S_A_minus_S_B": round(M.first_order_index(d["r_sb"], r["gap_sa_net"] - r["gap_sb"]), 3)}
        out["countries"][cc] = res

    # 5. Spanish subtype +/-0.10 (apartment floor-area share, national)
    es = coh_main[coh_main.country_code == "ES"]
    s_apt = es.loc[es.subtype == "apartment", "gfa_m2"].sum() / es.gfa_m2.sum()
    sub = {"apartment_gfa_share_base": round(float(s_apt), 4)}
    base = main_res["ES"]
    for dlt in (-0.10, 0.10):
        c2 = coh_main.copy()
        m_es = c2.country_code == "ES"
        apt = m_es & (c2.subtype == "apartment")
        c2.loc[apt, "gfa_m2"] *= (s_apt + dlt) / s_apt
        c2.loc[m_es & ~apt, "gfa_m2"] *= (1 - s_apt - dlt) / (1 - s_apt)
        rr = R4.run_case(c2, *args)[0]["ES"]
        sub[f"{dlt:+.2f}"] = {
            "ec_bau_MtCO2e": q(rr["ec_bau"], 1e6, 2),
            "ec_bau_change_pct_median": round(100 * (np.median(rr["ec_bau"]) / np.median(base["ec_bau"]) - 1), 2),
            "S_A_net_pct": q(100 * rr["gap_sa_net"], d=1),
            "rate_2025_pct": q(100 * rr["rate_2025"], d=3),
            "prob_SA_net_exceeds_SB": round(float(np.mean(rr["gap_sa_net"] > rr["gap_sb"])), 3),
            "cementitious_pct_of_BAU": q(100 * rr["carbon_impr_reported_share"] / rr["ec_bau"], d=1)}
    for shift in ("concrete", "masonry"):
        rr = R4.run_case(coh_main, *args, prior_shift=shift)[0]["ES"]
        sub[f"structural_prior_shift_{shift}"] = {
            "ec_bau_change_pct_median": round(100 * (np.median(rr["ec_bau"]) / np.median(base["ec_bau"]) - 1), 2)}
    out["spain_subtype_sensitivity"] = sub

    # 6. Dynamic decarbonisation of concrete and steel
    ef0, rf0 = dict(M.EF), M.retirement_fraction
    try:
        M.EF.update({m: (ef0[m] if m in ("concrete", "steel") else 0.0) for m in M.MATERIALS})
        M.retirement_fraction = weighted_retirement_fraction
        dec_cs = R4.run_case(coh_main, *args)[0]
        M.retirement_fraction = rf0
        M.EF.update({m: (0.0 if m in ("concrete", "steel") else ef0[m]) for m in M.MATERIALS})
        oth = R4.run_case(coh_main, *args)[0]
    finally:
        M.EF.update(ef0); M.retirement_fraction = rf0
    out["decarbonisation"] = {}
    for cc in M.COUNTRIES:
        r = main_res[cc]
        ec_bau = dec_cs[cc]["ec_bau"] + oth[cc]["ec_bau"]
        ec_sa = dec_cs[cc]["ec_sa_net"] + oth[cc]["ec_sa_net"]
        ec_sb = dec_cs[cc]["ec_sb"] + oth[cc]["ec_sb"]
        g_sa, g_sb = (ec_bau - ec_sa) / ec_bau, (ec_bau - ec_sb) / ec_bau
        out["decarbonisation"][cc] = {
            "ec_bau_MtCO2e": q(ec_bau, 1e6, 2),
            "ec_bau_change_pct_median_of_ratio": round(float(100 * (np.median(ec_bau / r["ec_bau"]) - 1)), 1),
            "S_A_net_pct": q(100 * g_sa, d=1), "S_A_net_pct_static": q(100 * r["gap_sa_net"], d=1),
            "S_B_pct": q(100 * g_sb, d=1),
            "prob_SA_net_exceeds_SB": round(float(np.mean(g_sa > g_sb)), 3),
            "prob_SA_net_exceeds_SB_static": round(float(np.mean(r["gap_sa_net"] > r["gap_sb"])), 3)}

    (OUT / "revision_checks.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    for cc in M.COUNTRIES:
        x = out["countries"][cc]
        e, cs = x["extended_prior_unanchored"], x["cementitious_split"]
        fmt = lambda v, f="{:.1f}": f"{f.format(v['p50'])} ({f.format(v['p05'])}–{f.format(v['p95'])})"
        rows.append({"Country": cc,
                     "Extended prior rate 2025 (%/yr)": fmt(e["rate_2025_pct"], "{:.2f}"),
                     "Extended prior BAU carbon (MtCO2e)": fmt(e["ec_bau_MtCO2e"]),
                     "Extended / calibrated carbon (x)": e["ec_ratio_to_calibrated_median"],
                     "Conventional prior BAU carbon, v2 (MtCO2e)": fmt(x["conventional_prior_unanchored"]["ec_bau_MtCO2e"]),
                     "Cementitious, concrete (%-pts of BAU)": fmt(cs["concrete_pct_of_BAU"]),
                     "Cementitious, brick (%-pts of BAU)": fmt(cs["brick_pct_of_BAU"]),
                     "Brick share of cementitious potential (%)": fmt(cs["brick_share_of_combined_potential_pct"]),
                     "B6 break-even (kgCO2e/m2/yr, dT=20)": fmt(x["module_B6"]["breakeven_penalty_dT_20yr_kg_per_m2_yr"]),
                     "P(S-B > S-A | k<3)": x["SB_beats_SA_by_k"]["k<3.0"]["prob_SB_beats_SA"]})
    pd.DataFrame(rows).to_csv(OUT / "T7_revision_checks.csv", index=False)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
