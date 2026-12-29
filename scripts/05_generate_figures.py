"""
05_generate_figures.py - Publication-grade vertical two-panel figures (PNG 300 DPI + PDF)

Generates Figure_1 through Figure_4 directly from processed NUTS-2 cohorts,
Eurostat raw tables, RASMI material-intensity intervals, and canonical Monte Carlo results.
"""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Patch
from scipy.stats import qmc, weibull_min, gaussian_kde

RAW_DIR = Path("data/raw")
PROC_DIR = Path("data/processed")
RES_DIR = Path("results")
FIG_DIR = Path("figures")
FIG_DIR.mkdir(parents=True, exist_ok=True)

cohorts_all = pd.read_csv(PROC_DIR / "nuts2_residential_cohorts_ES_NL_FR.csv")
fr_gt = pd.read_csv(PROC_DIR / "nuts2_cohorts_FR_GT_only_benchmark.csv")
wastrt = pd.read_csv(RAW_DIR / "eurostat_env_wastrt_W121_ES_NL_FR.csv")
copi = pd.read_csv(RAW_DIR / "eurostat_sts_copi_q_I21_ES_NL_FR.csv")
xl_rasmi = pd.ExcelFile(RAW_DIR / "MI_ranges_20230905.xlsx")

with open(RES_DIR / "canonical_dmsa_tea_results.json", "r", encoding="utf-8") as f:
    res = json.load(f)["main_results"]

es_nl = cohorts_all[(cohorts_all["country_code"].isin(["ES", "NL"])) & (cohorts_all["epoch"] != "UNKNOWN")][
    ["country_code", "nuts2_id", "subtype", "epoch", "is_pre_1980", "gfa_m2"]
].copy()
fr_c = fr_gt.rename(columns={"gfa_scaled_m2": "gfa_m2"})[
    ["country_code", "nuts2_id", "subtype", "epoch", "is_pre_1980", "gfa_m2"]
].copy()
cohorts = pd.concat([es_nl, fr_c], ignore_index=True)
cohorts["is_pre_1980"] = cohorts["is_pre_1980"].astype(int)
cohorts["rasmi_func"] = np.where(cohorts["subtype"] == "apartment", "RM", "RS")

n2_raw = cohorts_all.groupby(["country_code", "nuts2_id"]).agg(bldg=("building_count", "sum"), gfa_m2=("gfa_m2", "sum")).reset_index()
n2_known = cohorts.groupby(["country_code", "nuts2_id"]).agg(
    known_gfa=("gfa_m2", "sum"),
    pre80_gfa=("gfa_m2", lambda s: s[cohorts.loc[s.index, "is_pre_1980"] == 1].sum()),
).reset_index()
n2 = n2_raw.merge(n2_known, on=["country_code", "nuts2_id"])
n2["gfa_km2"] = n2["gfa_m2"] / 1e6
n2["mean_gfa_m2"] = n2["gfa_m2"] / n2["bldg"]
n2["pre80_pct"] = 100.0 * n2["pre80_gfa"] / n2["known_gfa"]

COUNTRIES = ["ES", "NL", "FR"]
STRUCTURES = ["C", "M", "T", "S"]
MATERIALS = ["concrete", "brick", "wood", "steel", "glass", "plastics", "aluminum", "copper"]
EC_A1_A3 = {"concrete": 0.14, "brick": 0.24, "wood": 0.31, "steel": 1.85,
            "glass": 1.44, "plastics": 2.53, "aluminum": 6.67, "copper": 2.71}
PRICE_2021 = {"concrete": 65.0, "brick": 110.0, "wood": 420.0, "steel": 950.0}
EPOCH_MID = {"pre_1945": 1925, "1945_1969": 1958, "1970_1979": 1975,
             "1980_1989": 1985, "1990_1999": 1995, "2000_2009": 2005, "2010_plus": 2016}

mi_bounds = {func: {m: {} for m in MATERIALS} for func in ["RM", "RS"]}
for mat in MATERIALS:
    df_m = xl_rasmi.parse(mat)
    for func in ["RM", "RS"]:
        sub = df_m[(df_m["R5_32"] == "OECD_EU15") & (df_m["function"] == func)]
        for s in STRUCTURES:
            s_sub = sub[sub["structure"] == s]
            lo, hi = float(s_sub["p_25"].iloc[0]), float(s_sub["p_75"].iloc[0])
            mi_bounds[func][mat][s] = (lo, max(hi, lo + 1e-6))

def get_prior(cc, ep, sub):
    pre80 = ep in ("pre_1945", "1945_1969", "1970_1979")
    alpha = 10.0 if pre80 else 20.0
    if cc == "ES":
        p = ([0.55, 0.40, 0.02, 0.03] if pre80 else [0.78, 0.16, 0.01, 0.05]) if sub == "apartment" else ([0.30, 0.65, 0.03, 0.02] if pre80 else [0.55, 0.40, 0.02, 0.03])
    elif cc == "NL":
        p = ([0.35, 0.55, 0.08, 0.02] if pre80 else [0.62, 0.30, 0.05, 0.03]) if sub in ("apartment", "terraced", "semi-detached") else ([0.25, 0.60, 0.13, 0.02] if pre80 else [0.45, 0.42, 0.10, 0.03])
    else:
        p = ([0.58, 0.36, 0.04, 0.02] if pre80 else [0.75, 0.17, 0.04, 0.04]) if sub == "apartment" else ([0.28, 0.60, 0.10, 0.02] if pre80 else [0.48, 0.36, 0.13, 0.03])
    return np.array(p, dtype=float), alpha

def outflow_frac(ep, life):
    a25, a50 = max(1.0, 2025 - EPOCH_MID[ep]), 2050 - EPOCH_MID[ep]
    c25 = weibull_min.cdf(a25, c=3.5, scale=life)
    c50 = weibull_min.cdf(a50, c=3.5, scale=life)
    return np.clip((c50 - c25) / np.maximum(1.0 - c25, 1e-6), 0.0, 0.95)

N_SIM = 10_000
rng = np.random.default_rng(20261130)
u = qmc.LatinHypercube(d=8, seed=20261130).random(n=N_SIM)
life_bau, life_ext_sa = 70.0 + u[:, 0] * 30.0, 15.0 + u[:, 1] * 10.0
reuse_bau, reuse_sb = 0.01 + u[:, 2] * 0.04, 0.10 + u[:, 3] * 0.20

mi_draws = {func: {m: np.column_stack([rng.uniform(mi_bounds[func][m][s][0], mi_bounds[func][m][s][1], size=N_SIM) for s in STRUCTURES]) for m in MATERIALS} for func in ["RM", "RS"]}

ec_per_m2 = {cc: {} for cc in COUNTRIES}
mat_mass_tot = {m: 0.0 for m in MATERIALS}
mat_ec_tot = {m: 0.0 for m in MATERIALS}
total_ec_bau_3c = np.zeros(N_SIM)

for cc in COUNTRIES:
    c_df = cohorts[cohorts["country_code"] == cc]
    tot_gfa = c_df["gfa_m2"].sum()
    ec_bau, ec_sa, ec_sb = np.zeros(N_SIM), np.zeros(N_SIM), np.zeros(N_SIM)
    agg = c_df.groupby(["epoch", "subtype", "rasmi_func", "is_pre_1980"], as_index=False)["gfa_m2"].sum()
    for _, row in agg.iterrows():
        gfa, ep, sub, func = float(row["gfa_m2"]), row["epoch"], row["subtype"], row["rasmi_func"]
        prior_p, alpha = get_prior(cc, ep, sub)
        p_st = rng.dirichlet(alpha * prior_p, size=N_SIM)
        fb, fa = outflow_frac(ep, life_bau), outflow_frac(ep, life_bau + life_ext_sa)
        c_ec = np.zeros(N_SIM)
        for m in MATERIALS:
            mi_v = np.sum(p_st * mi_draws[func][m], axis=1)
            mt = (gfa * mi_v) / 1000.0
            c_ec += mt * EC_A1_A3[m]
            mat_mass_tot[m] += float(np.median(mt * fb))
            mat_ec_tot[m] += float(np.median(mt * fb * EC_A1_A3[m]))
        ec_bau += c_ec * fb * (1.0 - reuse_bau)
        ec_sa += c_ec * fa * (1.0 - reuse_bau)
        ec_sb += c_ec * fb * (1.0 - reuse_sb)
    total_ec_bau_3c += ec_bau / 1e6
    ec_per_m2[cc]["BAU"] = (ec_bau * 1000.0) / tot_gfa
    ec_per_m2[cc]["S_A"] = (ec_sa * 1000.0) / tot_gfa
    ec_per_m2[cc]["S_B"] = (ec_sb * 1000.0) / tot_gfa

med_life = float(np.median(life_bau))
n2_out_rows = []
for (cc, nid), grp in cohorts.groupby(["country_code", "nuts2_id"]):
    out_mt = 0.0
    for _, r in grp.iterrows():
        prior_p, _ = get_prior(cc, r["epoch"], r["subtype"])
        fb = float(outflow_frac(r["epoch"], med_life))
        mi_sum = sum(float(np.sum(prior_p * [0.5*(mi_bounds[r["rasmi_func"]][m][s][0]+mi_bounds[r["rasmi_func"]][m][s][1]) for s in STRUCTURES])) for m in MATERIALS)
        out_mt += (float(r["gfa_m2"]) * mi_sum) / 1e9 * fb
    n2_out_rows.append({"country_code": cc, "nuts2_id": nid, "bau_outflow_Mt": out_mt})
n2_out = pd.DataFrame(n2_out_rows).merge(n2, on=["country_code", "nuts2_id"])

tot_m, tot_e = sum(mat_mass_tot.values()), sum(mat_ec_tot.values())
mat_df = pd.DataFrame([{"material": m.capitalize(), "mass_pct": 100*mat_mass_tot[m]/tot_m, "ec_pct": 100*mat_ec_tot[m]/tot_e} for m in MATERIALS]).sort_values("ec_pct", ascending=True)

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9.2,
    "axes.edgecolor": "#333333", "axes.linewidth": 0.7,
    "axes.spines.top": False, "axes.spines.right": False,
    "xtick.color": "#333333", "ytick.color": "#333333",
    "text.color": "#1A1A1A", "figure.dpi": 300, "savefig.dpi": 300, "savefig.bbox": "tight",
})
PAL = {"ES": "#2B5B84", "NL": "#D47A2A", "FR": "#1B7A68"}
NAMES = {"ES": "Spain (ES)", "NL": "Netherlands (NL)", "FR": "France (FR)"}

def save_dual(fig, stem):
    fig.savefig(FIG_DIR / f"{stem}.png", dpi=300)
    fig.savefig(FIG_DIR / f"{stem}.pdf")
    plt.close(fig)

# Figure 1
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 8.2))
for cc in COUNTRIES:
    sub = n2[n2["country_code"] == cc]
    ax1.scatter(sub["mean_gfa_m2"], sub["pre80_pct"], s=sub["gfa_km2"]*0.65+25,
                color=PAL[cc], alpha=0.72, edgecolors="#1A1A1A", linewidths=0.6, label=NAMES[cc])
for nid, lbl, dx, dy in [("FR10", "Île-de-France (FR10)", 14, 3.0), ("ES51", "Cataluña (ES51)", -15, -6.5),
                         ("ES30", "Madrid (ES30)", -55, 4.5), ("NL33", "Zuid-Holland (NL33)", 16, -4.5)]:
    row = n2[n2["nuts2_id"] == nid]
    rx, ry = float(row["mean_gfa_m2"].iloc[0]), float(row["pre80_pct"].iloc[0])
    ax1.annotate(lbl, xy=(rx, ry), xytext=(rx+dx, ry+dy), fontsize=7.8, arrowprops=dict(arrowstyle="-", color="#666666", lw=0.6))
ax1.set_xlabel("Regional Mean Building Gross Floor Area (m² / building)")
ax1.set_ylabel("Pre-1980 GFA Share (%)")
ax1.text(-0.10, 1.04, "A", transform=ax1.transAxes, fontsize=12, fontweight="bold")
ax1.grid(True, linestyle=":", linewidth=0.5, color="#CCCCCC", alpha=0.8); ax1.set_axisbelow(True)
ax1.legend(frameon=False, loc="lower right", ncol=3, fontsize=8.3, markerscale=0.75)

w_t = wastrt[wastrt["unit"] == "T"]
yrs = ["2010", "2012", "2014", "2016", "2018", "2020", "2022", "2024"]
yrs_int = [int(y) for y in yrs]
for cc in COUNTRIES:
    sub = w_t[(w_t["geo"] == cc) & (w_t["hazard"] == "HAZ_NHAZ")]
    trt = sub[sub["wst_oper"] == "TRT"][yrs].iloc[0].astype(float)
    rcy = 100.0 * sub[sub["wst_oper"] == "RCV_R"][yrs].iloc[0].astype(float) / trt
    bfl = 100.0 * sub[sub["wst_oper"] == "RCV_B"][yrs].iloc[0].astype(float) / trt
    ax2.plot(yrs_int, rcy, marker="o", markersize=4.6, linewidth=2.0, color=PAL[cc], label=f"{NAMES[cc]} — RCV_R")
    ax2.plot(yrs_int, bfl, marker="s", markersize=4.0, linewidth=1.6, linestyle="--", color=PAL[cc], alpha=0.85, label=f"{NAMES[cc]} — RCV_B")
    if cc == "FR":
        ax2.fill_between(yrs_int, rcy, rcy + bfl, color=PAL[cc], alpha=0.12)
ax2.annotate("France RCV_B wedge\n(16.3% in 2024)", xy=(2022, 16.1), xytext=(2015.2, 27.0),
             fontsize=8, color=PAL["FR"], fontweight="bold", arrowprops=dict(arrowstyle="->", color=PAL["FR"], lw=0.9))
ax2.set_xticks(yrs_int); ax2.set_ylim(-3, 106)
ax2.set_xlabel("Eurostat Biennial Reporting Year")
ax2.set_ylabel("Share of Treated W121 Waste (%)")
ax2.text(-0.10, 1.04, "B", transform=ax2.transAxes, fontsize=12, fontweight="bold")
ax2.grid(True, linestyle=":", linewidth=0.5, color="#CCCCCC", alpha=0.8); ax2.set_axisbelow(True)
ax2.legend(frameon=False, loc="center left", bbox_to_anchor=(0.01, 0.48), ncol=2, fontsize=7.6)
fig.tight_layout(h_pad=2.0)
save_dual(fig, "Figure_1")

# Figure 2
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 8.2))
sc_order = ["BAU", "S_B", "S_A"]
sc_lbls = {"BAU": "BAU (Demolition–Rebuild)", "S_B": "S-B (Selective Reuse)", "S_A": "S-A (Lifetime Extension)"}
sc_cols = {"BAU": "#4A4A4A", "S_B": "#D47A2A", "S_A": "#1B7A68"}
x_grid = np.linspace(30, 260, 400)
y_positions, y_labels, y_cursor = [], [], 0.0
for cc in ["FR", "NL", "ES"]:
    for sc in sc_order:
        data = ec_per_m2[cc][sc]
        kde = gaussian_kde(data)
        dens = kde(x_grid)
        dens_norm = dens / dens.max() * 0.72
        ax1.fill_between(x_grid, y_cursor, y_cursor + dens_norm, color=sc_cols[sc], alpha=0.55)
        ax1.plot(x_grid, y_cursor + dens_norm, color=sc_cols[sc], linewidth=1.2)
        med = float(np.median(data))
        ax1.vlines(med, y_cursor, y_cursor + kde(med)[0]/dens.max()*0.72, color="#111111", linewidth=1.4)
        y_positions.append(y_cursor + 0.25); y_labels.append(f"{cc} — {sc.replace('_', '-')}")
        y_cursor += 0.95
    y_cursor += 0.55
ax1.set_yticks(y_positions); ax1.set_yticklabels(y_labels, fontsize=8.3); ax1.set_xlim(35, 255)
ax1.set_xlabel("Cumulative 2025–2050 Embodied Carbon Intensity (kg CO₂e / m² Standing GFA)")
ax1.text(-0.10, 1.04, "A", transform=ax1.transAxes, fontsize=12, fontweight="bold")
ax1.grid(True, axis="x", linestyle=":", linewidth=0.5, color="#CCCCCC", alpha=0.8)
ax1.legend(handles=[Patch(facecolor=sc_cols[s], alpha=0.65, label=sc_lbls[s]) for s in ["BAU", "S_B", "S_A"]], frameon=False, loc="upper right", fontsize=8.0)

y_m = np.arange(len(mat_df))
for idx, (_, r) in enumerate(mat_df.iterrows()):
    ax2.plot([r["mass_pct"], r["ec_pct"]], [idx, idx], color="#888888", linewidth=1.6, zorder=1)
ax2.scatter(mat_df["mass_pct"], y_m, s=55, color="#2B5B84", zorder=3, label="Cumulative Outflow Mass Share (%)")
ax2.scatter(mat_df["ec_pct"], y_m, s=55, color="#B83B3B", marker="D", zorder=3, label="Cumulative Embodied Carbon Share (%)")
for idx, (_, r) in enumerate(mat_df.iterrows()):
    ax2.text(max(r["mass_pct"], r["ec_pct"]) + 1.4, idx, f"Mass {r['mass_pct']:.1f}% | EC {r['ec_pct']:.1f}%", va="center", fontsize=7.6)
ax2.set_yticks(y_m); ax2.set_yticklabels(mat_df["material"], fontsize=8.6); ax2.set_xlim(-2, 92)
ax2.set_xlabel("Share of Combined Three-Country BAU Outflow (%)")
ax2.text(-0.10, 1.04, "B", transform=ax2.transAxes, fontsize=12, fontweight="bold")
ax2.grid(True, axis="x", linestyle=":", linewidth=0.5, color="#CCCCCC", alpha=0.8)
ax2.legend(frameon=False, loc="lower right", fontsize=8.0)
fig.tight_layout(h_pad=2.0)
save_dual(fig, "Figure_2")

# Figure 3
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 8.2))
q_cols = [c for c in copi.columns if c[:4].isdigit() and c >= "2015-Q1"]
q_idx = np.arange(len(q_cols))
for cc in COUNTRIES:
    row_p = copi[(copi["geo"] == cc) & (copi["indic_bt"] == "PRC_PRR")][q_cols].iloc[0].astype(float)
    ax1.plot(q_idx, row_p.values, linewidth=2.0, color=PAL[cc], label=f"{NAMES[cc]} — PRC_PRR")
    if cc == "NL":
        row_c = copi[(copi["geo"] == cc) & (copi["indic_bt"] == "COST")][q_cols].iloc[0].astype(float)
        ax1.plot(q_idx, row_c.values, linewidth=1.4, linestyle="--", color=PAL[cc], alpha=0.75, label="Netherlands (NL) — COST")
i_21, i_24, i_26 = q_cols.index("2021-Q1"), q_cols.index("2024-Q4"), q_cols.index("2026-Q2")
ax1.axvspan(i_21, i_24, color="#E8DFD1", alpha=0.35, label="Post-2021 Inflation Window")
ax1.axvline(i_24, color="#444444", linestyle=":", linewidth=1.0); ax1.axvline(i_26, color="#8C3B3B", linestyle=":", linewidth=1.0)
ax1.text(i_24 - 0.5, 134.2, "2024-Q4\n(Sync)", ha="right", fontsize=7.5); ax1.text(i_26 - 0.5, 134.2, "2026-Q2\n(Post)", ha="right", fontsize=7.5, color="#8C3B3B")
tick_pos = [i for i, q in enumerate(q_cols) if q.endswith("-Q1") and int(q[:4]) % 2 == 1]
ax1.set_xticks(tick_pos); ax1.set_xticklabels([q_cols[i] for i in tick_pos], fontsize=8.3)
ax1.set_ylabel("Construction Price / Cost Index (2021 = 100)")
ax1.text(-0.10, 1.04, "A", transform=ax1.transAxes, fontsize=12, fontweight="bold")
ax1.grid(True, linestyle=":", linewidth=0.5, color="#CCCCCC", alpha=0.8)
ax1.legend(frameon=False, loc="upper left", ncol=2, fontsize=7.6)

c_grid, d_grid = np.linspace(60, 180, 120), np.linspace(0.15, 0.40, 120)
CC_g, DD_g = np.meshgrid(c_grid, d_grid)
p_steel_nl26 = PRICE_2021["steel"] * (res["NL"]["price_anchors_PRC_PRR"]["I21_2026Q2"] / 100.0)
p_conc_nl26 = PRICE_2021["concrete"] * (res["NL"]["price_anchors_PRC_PRR"]["I21_2026Q2"] / 100.0)
PI_steel = 1.0 - DD_g + (CC_g * EC_A1_A3["steel"]) / p_steel_nl26
PI_conc = 1.0 - DD_g + (CC_g * EC_A1_A3["concrete"]) / p_conc_nl26
cmap = LinearSegmentedColormap.from_list("div_pal", ["#8C3B3B", "#E6B88A", "#F4F4F0", "#7BB3A4", "#1B6B5C"])
cf = ax2.contourf(CC_g, DD_g * 100.0, PI_steel, levels=np.linspace(0.65, 1.15, 21), cmap=cmap, extend="both")
cs_s = ax2.contour(CC_g, DD_g * 100.0, PI_steel, levels=[0.80, 0.90, 1.00, 1.05], colors="#1A1A1A", linewidths=[0.8, 0.8, 1.8, 0.8])
ax2.clabel(cs_s, inline=True, fontsize=8, fmt="Steel π*=%.2f")
cs_c = ax2.contour(CC_g, DD_g * 100.0, PI_conc, levels=[1.00], colors="#2B5B84", linestyles="--", linewidths=1.8)
ax2.clabel(cs_c, inline=True, fontsize=8, fmt="Concrete π*=%.2f")
cbar = fig.colorbar(cf, ax=ax2, pad=0.02, aspect=22)
cbar.set_label("Break-Even Price Ratio π* (Steel, NL 2026-Q2)", fontsize=8.2)
ax2.set_xlabel("Carbon Shadow Price (EUR / tCO₂e)")
ax2.set_ylabel("Selective-Deconstruction Labor Premium (%)")
ax2.text(-0.10, 1.04, "B", transform=ax2.transAxes, fontsize=12, fontweight="bold")
fig.tight_layout(h_pad=2.0)
save_dual(fig, "Figure_3")

# Figure 4
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 8.2))
top15 = n2_out.sort_values("bau_outflow_Mt", ascending=False).head(15).iloc[::-1]
yt = np.arange(len(top15))
ax1.hlines(yt, 0, top15["bau_outflow_Mt"], color="#CCCCCC", linewidth=1.8, zorder=1)
for idx, (_, r) in enumerate(top15.iterrows()):
    ax1.scatter(r["bau_outflow_Mt"], idx, s=r["pre80_pct"]*1.45, color=PAL[r["country_code"]], edgecolors="#1A1A1A", linewidths=0.6, zorder=3)
    ax1.text(r["bau_outflow_Mt"] + 12, idx, f"{r['bau_outflow_Mt']:.0f} Mt ({r['pre80_pct']:.0f}% pre-1980)", va="center", fontsize=7.6)
ax1.set_yticks(yt); ax1.set_yticklabels([f"{r['nuts2_id']} ({r['country_code']})" for _, r in top15.iterrows()], fontsize=8.3)
ax1.set_xlim(0, top15["bau_outflow_Mt"].max() * 1.34)
ax1.set_xlabel("Regional Cumulative 2025–2050 BAU Demolition Outflow (Mt, Median)")
ax1.text(-0.10, 1.04, "A", transform=ax1.transAxes, fontsize=12, fontweight="bold")
ax1.grid(True, axis="x", linestyle=":", linewidth=0.5, color="#CCCCCC", alpha=0.8)
ax1.legend(handles=[Patch(facecolor=PAL[c], label=NAMES[c]) for c in COUNTRIES], frameon=False, loc="lower right", fontsize=8.0)

hb = ax2.hexbin(life_bau, total_ec_bau_3c, gridsize=36, cmap="YlGnBu", mincnt=1)
bins = np.linspace(70, 100, 16)
bin_c = 0.5 * (bins[:-1] + bins[1:])
meds = [np.median(total_ec_bau_3c[(life_bau >= b0) & (life_bau < b1)]) for b0, b1 in zip(bins[:-1], bins[1:])]
lo5 = [np.percentile(total_ec_bau_3c[(life_bau >= b0) & (life_bau < b1)], 5) for b0, b1 in zip(bins[:-1], bins[1:])]
hi95 = [np.percentile(total_ec_bau_3c[(life_bau >= b0) & (life_bau < b1)], 95) for b0, b1 in zip(bins[:-1], bins[1:])]
ax2.plot(bin_c, meds, color="#B83B3B", linewidth=2.2, label="Conditional Median")
ax2.plot(bin_c, lo5, color="#B83B3B", linewidth=1.1, linestyle="--", label="Conditional 5th–95th Envelope")
ax2.plot(bin_c, hi95, color="#B83B3B", linewidth=1.1, linestyle="--")
cbar2 = fig.colorbar(hb, ax=ax2, pad=0.02, aspect=22)
cbar2.set_label("Monte Carlo Draw Density (Count)", fontsize=8.2)
ax2.set_xlabel("Weibull Characteristic Building Service Lifetime, L_BAU (Years)")
ax2.set_ylabel("Combined ES + NL + FR BAU Embodied Carbon (MtCO₂e)")
ax2.text(-0.10, 1.04, "B", transform=ax2.transAxes, fontsize=12, fontweight="bold")
ax2.legend(frameon=False, loc="upper right", fontsize=8.0)
fig.tight_layout(h_pad=2.0)
save_dual(fig, "Figure_4")
print("Generated Figure_1..4 (PNG + PDF) in figures/")
