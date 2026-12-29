"""
06_tables_v2.py - Builds manuscript tables (results/v2/summary_tables_v2.xlsx and CSVs)
from results/v2/model_v2_results.json. Every number in the manuscript tables comes from here.
"""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results/v2"
R = json.load(open(RES / "model_v2_results.json"))
H = json.load(open(RES / "harmonisation_log.json"))
RC = json.load(open(RES / "revision_checks.json"))   # written by 08_revision_checks.py
CC = ["ES", "NL", "FR"]
NAME = {"ES": "Spain", "NL": "Netherlands", "FR": "France"}


def iv(x, f="{:,.1f}"):
    return f"{f.format(x['p50'])} ({f.format(x['p05'])}–{f.format(x['p95'])})"


t1 = pd.DataFrame([{
    "Country": NAME[c],
    "NUTS-2 regions (mainland)": H["countries"][c]["regions_mainland"],
    "Buildings (mainland)": f"{H['countries'][c]['buildings_mainland']:,}",
    "EUBUCCO GFA, all regions (km²)": f"{R['settings']['eubucco_gfa_km2_all_regions'][c]:,.0f}",
    "Usable floor area, national statistics (km²)": f"{R['settings']['usable_floor_area_km2'][c]:,.0f}",
    "Anchor factor": iv(R["countries"][c]["anchor_factor"], "{:.2f}"),
    "Modelled GFA (km²)": iv(R["countries"][c]["gfa_modelled_km2"], "{:,.0f}"),
    "Pre-1980 GFA share (%)": f"{100 * H['countries'][c]['pre1980_gfa_share_mainland']:.1f}",
    "Unknown-age GFA rescaled (%)": f"{100 * H['countries'][c]['unknown_age_gfa_share']:.1f}",
    "Observed demolition band (%/yr)": "{:.2f}–{:.2f}".format(*[100 * b for b in R["calibration"][c]["band_per_yr"]]),
    "Calibrated rate 2025 (%/yr)": iv(R["countries"][c]["implied_rate_2025_pct_per_yr"], "{:.3f}"),
    "Uncalibrated prior rate 2025 (%/yr)": iv(R["sensitivity_cases"]["uncalibrated_v1_lifetimes"][c]["implied_rate_2025_pct_per_yr"], "{:.2f}"),
    "Extended prior rate 2025 (%/yr)": iv(RC["countries"][c]["extended_prior_unanchored"]["rate_2025_pct"], "{:.2f}"),
    "Posterior k": iv(R["calibration"][c]["k_posterior"], "{:.2f}"),
    "Posterior L (yr)": iv(R["calibration"][c]["L_posterior"], "{:.0f}"),
} for c in CC])

t2 = []
for c in CC:
    x = R["countries"][c]
    t2.append({"Country": NAME[c],
               "Retired 2025–2050 (% of stock)": iv(x["retired_share_2025_2050_pct"], "{:.1f}"),
               "BAU primary demand (Mt)": iv(x["primary_demand_Mt"]["BAU"], "{:,.0f}"),
               "BAU carbon (MtCO2e)": iv(x["embodied_carbon_MtCO2e"]["BAU"], "{:,.1f}"),
               "S-A refurbishment (MtCO2e)": iv(x["embodied_carbon_MtCO2e"]["S_A_refurbishment"], "{:,.1f}"),
               "S-A net saving (%)": iv(x["saving_pct"]["S_A_net"], "{:.1f}"),
               "S-B saving (%)": iv(x["saving_pct"]["S_B"], "{:.1f}"),
               "P(S-A > S-B)": f"{x['prob_SA_net_exceeds_SB']:.2f}",
               "Break-even S-B reuse rate (%)": iv(x["breakeven_reuse_rate_pct"], "{:.1f}"),
               "Uncalibrated BAU carbon (MtCO2e)": iv(R["sensitivity_cases"]["uncalibrated_v1_lifetimes"][c]["embodied_carbon_BAU_MtCO2e"], "{:,.1f}"),
               "Extended-prior BAU carbon (MtCO2e)": iv(RC["countries"][c]["extended_prior_unanchored"]["ec_bau_MtCO2e"], "{:,.1f}")})
t2 = pd.DataFrame(t2)

t3 = []
for c in CC:
    x, w = R["countries"][c], R["waste_2024"][c]
    t3.append({"Country": NAME[c],
               "Reported headline recovery 2024 (%)": f"{100 * w['headline_share']:.1f}",
               "of which backfilling (%-points of treated waste)": f"{100 * w['rcv_b_share']:.1f}",
               "Mineral outflow 2025–2050 (Mt)": iv(x["mineral_outflow_Mt"], "{:,.0f}"),
               "Counted as recovered (Mt)": f"{x['mineral_headline_recovered_Mt']['p50']:,.0f}",
               "Carbon avoided by mineral recovery (% of BAU)": iv(x["carbon_from_mineral_recovery_pct_of_BAU"], "{:.2f}"),
               "Carbon avoided if recycled share went to cementitious use (% of BAU)": iv(x["carbon_impr_recycled_share_pct_of_BAU"], "{:.1f}"),
               "of which concrete cementitious route (%-points of BAU)": iv(RC["countries"][c]["cementitious_split"]["concrete_pct_of_BAU"], "{:.1f}"),
               "of which brick cementitious route (%-points of BAU)": iv(RC["countries"][c]["cementitious_split"]["brick_pct_of_BAU"], "{:.1f}"),
               "Carbon per tonne demolished (kgCO2e/t)": iv({k: 1000 * v for k, v in x["carbon_per_t_demolished_tCO2e"].items()}, "{:.0f}"),
               "Hazardous treated (kt)": iv(x["haz_treated_kt"], "{:,.0f}"),
               "Hazardous landfilled (kt)": iv(x["haz_disposed_kt"], "{:,.0f}")})
t3 = pd.DataFrame(t3)

t4 = []
for c in CC:
    for m, x in R["economics"][c]["materials"].items():
        t4.append({"Country": NAME[c], "Material": m, "π* 2024-Q4": iv(x["pi_star_2024Q4"], "{:.3f}"),
                   "π* 2026-Q2": iv(x["pi_star_2026Q2"], "{:.3f}"),
                   "Required discount 2026-Q2 (%)": iv(x["required_discount_2026Q2_pct"], "{:.1f}"),
                   "Δπ* (median of paired draws)": f"{x['delta_pi_star']['p50']:+.4f}",
                   "P(π* ≥ 1)": f"{x['prob_parity_2026Q2']:.2f}"})
t4 = pd.DataFrame(t4)

rows = []
for c in CC:
    f = R["first_order_indices"][c]
    for out in ["BAU embodied carbon", "S-A net saving share", "S-A minus S-B saving"]:
        row = {"Country": NAME[c], "Output": out, "Lifetime parameters k, L (joint)": f["joint_k_L"][out]}
        for k in ["Lifetime extension", "Refurbishment share phi", "S-B reuse", "Gross-to-usable factor g",
                  "MI brick RS-M", "MI steel RM-C"]:
            row[k] = f[out][k]
        rows.append(row)
t5 = pd.DataFrame(rows)

t6 = []
for case, v in R["sensitivity_cases"].items():
    for c in CC:
        t6.append({"Case": case, "Country": NAME[c], "BAU carbon (MtCO2e)": v[c]["embodied_carbon_BAU_MtCO2e"]["p50"],
                   "Rate 2025 (%/yr)": v[c]["implied_rate_2025_pct_per_yr"]["p50"],
                   "S-A net saving (%)": v[c]["S_A_net_saving_pct"]["p50"], "P(S-A > S-B)": v[c]["prob_SA_net_exceeds_SB"]})
for c in CC:
    e = RC["countries"][c]["extended_prior_unanchored"]
    t6.append({"Case": "extended_literature_prior", "Country": NAME[c], "BAU carbon (MtCO2e)": e["ec_bau_MtCO2e"]["p50"],
               "Rate 2025 (%/yr)": e["rate_2025_pct"]["p50"], "S-A net saving (%)": e["S_A_net_pct"]["p50"],
               "P(S-A > S-B)": e["prob_SA_net_exceeds_SB"]})
for lab in ["-0.10", "+0.10"]:
    v = RC["spain_subtype_sensitivity"][lab]
    t6.append({"Case": f"spain_apartment_share_{lab}", "Country": "Spain", "BAU carbon (MtCO2e)": v["ec_bau_MtCO2e"]["p50"],
               "Rate 2025 (%/yr)": v["rate_2025_pct"]["p50"], "S-A net saving (%)": v["S_A_net_pct"]["p50"],
               "P(S-A > S-B)": v["prob_SA_net_exceeds_SB"]})
for c in CC:
    v = RC["decarbonisation"][c]
    t6.append({"Case": "decarbonisation_30pct_2050", "Country": NAME[c], "BAU carbon (MtCO2e)": v["ec_bau_MtCO2e"]["p50"],
               "Rate 2025 (%/yr)": R["countries"][c]["implied_rate_2025_pct_per_yr"]["p50"], "S-A net saving (%)": v["S_A_net_pct"]["p50"],
               "P(S-A > S-B)": v["prob_SA_net_exceeds_SB"]})
t6 = pd.DataFrame(t6)

with pd.ExcelWriter(RES / "summary_tables_v2.xlsx") as xw:
    for name, t in [("T1_stock_calibration", t1), ("T2_scenarios", t2), ("T3_circularity", t3),
                    ("T4_economics", t4), ("T5_sensitivity", t5), ("T6_robustness", t6)]:
        t.to_excel(xw, sheet_name=name, index=False)
        t.to_csv(RES / f"{name}.csv", index=False)


def _normalise_xlsx(path):
    """Rewrite the workbook with fixed timestamps so reruns are byte-identical."""
    import re, zipfile, io
    buf = io.BytesIO()
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in sorted(zin.infolist(), key=lambda i: i.filename):
            data = zin.read(item.filename)
            if item.filename == "docProps/core.xml":
                data = re.sub(rb"(<dcterms:(created|modified)[^>]*>)[^<]*", rb"\g<1>2026-12-10T00:00:00Z", data)
            info = zipfile.ZipInfo(item.filename, date_time=(2026, 12, 10, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(info, data)
    path.write_bytes(buf.getvalue())


_normalise_xlsx(RES / "summary_tables_v2.xlsx")
print(t1.T, t2.T, t3.T, sep="\n\n")
