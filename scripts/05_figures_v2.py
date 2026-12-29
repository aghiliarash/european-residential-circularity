"""
05_figures_v2.py - Figures 2-4 and Supplementary Figure S1 (300 dpi PNG + vector PDF).
Figure 1 (conceptual framework) is drawn by 05a_framework_figure.py.

Reads results/v2/*.json|csv written by 04_run_model_v2.py. Country identity is encoded by
colour AND marker shape AND direct labels, so no reading depends on colour alone.
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results/v2"
FIG = ROOT / "figures/v2"
FIG.mkdir(parents=True, exist_ok=True)

C = {"ES": "#257de0", "NL": "#f47230", "FR": "#00b894"}       # validated categorical slots 1-3
MK = {"ES": "o", "NL": "s", "FR": "^"}
NAME = {"ES": "Spain", "NL": "Netherlands", "FR": "France"}
INK, INK2, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#9c9c9c"
CC = ["ES", "NL", "FR"]

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8.5, "axes.titlesize": 9, "axes.labelsize": 8.5,
    "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.6,
    "xtick.major.width": 0.6, "ytick.major.width": 0.6, "legend.frameon": False,
    "savefig.dpi": 300, "pdf.fonttype": 42,
})

R = json.load(open(RES / "model_v2_results.json"))
D = pd.read_csv(RES / "draws_summary.csv.gz")
REG = pd.read_csv(RES / "regional_results.csv")


def panel(ax, letter):
    ax.text(-0.14, 1.06, letter, transform=ax.transAxes, fontsize=11, fontweight="bold", color=INK)


def save(fig, stem):
    fig.savefig(FIG / f"{stem}.png", bbox_inches="tight")
    fig.savefig(FIG / f"{stem}.pdf", bbox_inches="tight")
    plt.close(fig)


def grid(ax, axis="x"):
    ax.grid(True, axis=axis, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


# ---------------------------------------------------------------- Figure 2 (RQ1: four panels)
fig, axs = plt.subplots(2, 2, figsize=(7.4, 6.4), gridspec_kw={"hspace": 0.62, "wspace": 0.42})
(a1, a2), (a3, a4) = axs
s = R["settings"]
y = np.arange(3)
for i, cc in enumerate(CC):
    eub = s["eubucco_gfa_km2_all_regions"][cc]
    us = s["usable_floor_area_km2"][cc]
    lo, hi = us * 1.10, us * 1.30
    a1.plot([lo, hi], [i, i], color=NEUTRAL, lw=6, solid_capstyle="round", zorder=1)
    a1.plot(us, i, marker="|", color=INK2, ms=12, mew=1.5, zorder=2)
    a1.plot(eub, i, marker=MK[cc], color=C[cc], ms=8, mec="white", mew=1.2, zorder=3)
    a1.text(eub, i + 0.33, f"{eub / us:.2f}× usable", ha="center", va="top", fontsize=7.2, color=INK)
a1.set_yticks(y); a1.set_yticklabels([NAME[c] for c in CC]); a1.invert_yaxis(); a1.set_ylim(2.6, -0.5)
a1.set_xlim(0, 6000); a1.set_xlabel("Residential floor area (km²)")
a1.set_title("Floor area vs dwelling statistics", loc="left", color=INK)
grid(a1); panel(a1, "A")

targets = pd.read_csv(ROOT / "data/calibration/calibration_targets.csv")
for i, cc in enumerate(CC):
    bnd = targets[(targets.parameter == "annual_demolition_rate_band") & (targets.country == cc)].iloc[0]
    a2.fill_betweenx([i - 0.32, i + 0.32], bnd.low * 100, bnd.high * 100, color=NEUTRAL, alpha=0.45, lw=0, zorder=1)
    cal = R["countries"][cc]["implied_rate_2025_pct_per_yr"]
    unc = R["sensitivity_cases"]["uncalibrated_v1_lifetimes"][cc]["implied_rate_2025_pct_per_yr"]
    for val, yy, filled in [(cal, i - 0.12, True), (unc, i + 0.14, False)]:
        a2.plot([val["p05"], val["p95"]], [yy, yy], color=C[cc], lw=1.6, zorder=2)
        a2.plot(val["p50"], yy, marker=MK[cc], ms=7, color=C[cc] if filled else "white", mec=C[cc], mew=1.4, zorder=3)
    a2.text(unc["p95"] * 1.2, i + 0.14, f"{unc['p50']:.2f}%", va="center", fontsize=7.2, color=INK)
    a2.text(cal["p95"] * 1.2, i - 0.12, f"{cal['p50']:.2f}%", va="center", fontsize=7.2, color=INK)
a2.set_xscale("log"); a2.set_xlim(0.02, 30)
a2.set_yticks(y); a2.set_yticklabels([NAME[c] for c in CC]); a2.invert_yaxis()
a2.set_xlabel("Retirement rate in 2025 (%/yr, log)")
a2.set_title("2025 retirement rate vs observed band", loc="left", color=INK)
grid(a2); panel(a2, "B")

for i, cc in enumerate(CC):
    cal = R["countries"][cc]["embodied_carbon_MtCO2e"]["BAU"]
    unc = R["sensitivity_cases"]["uncalibrated_v1_lifetimes"][cc]["embodied_carbon_BAU_MtCO2e"]
    v1 = unc["p50"]
    a3.plot([cal["p05"], cal["p95"]], [i - 0.12, i - 0.12], color=C[cc], lw=1.6)
    a3.plot(cal["p50"], i - 0.12, marker=MK[cc], color=C[cc], ms=7, mec="white", mew=1)
    a3.plot([unc["p05"], unc["p95"]], [i + 0.14, i + 0.14], color=C[cc], lw=1.6)
    a3.plot(v1, i + 0.14, marker=MK[cc], color="white", mec=C[cc], ms=7, mew=1.4)
    a3.text(unc["p95"] * 1.15, i + 0.14, f"{v1:,.0f}", va="center", fontsize=7.2, color=INK)
    a3.text(cal["p05"] / 1.3, i - 0.12, f"{cal['p50']:.0f}", va="center", ha="right", fontsize=7.2, color=INK)
a3.set_xscale("log"); a3.set_xlim(4, 4000)
a3.set_yticks(range(3)); a3.set_yticklabels([NAME[c] for c in CC]); a3.invert_yaxis()
a3.set_xlabel("BAU replacement carbon 2025–2050 (MtCO₂e, log)")
a3.set_title("Replacement carbon", loc="left", color=INK)
grid(a3); panel(a3, "C")

for i, cc in enumerate(CC):
    cal = R["countries"][cc]["retired_share_2025_2050_pct"]
    a4.plot([cal["p05"], cal["p95"]], [i, i], color=C[cc], lw=1.6)
    a4.plot(cal["p50"], i, marker=MK[cc], color=C[cc], ms=7, mec="white", mew=1)
    a4.text(cal["p95"] + 0.3, i, f"{cal['p50']:.1f}%", va="center", fontsize=7.2, color=INK)
a4.set_xlim(0, 8)
a4.set_yticks(range(3)); a4.set_yticklabels([NAME[c] for c in CC]); a4.invert_yaxis()
a4.set_xlabel("Stock retired 2025–2050 (% of 2025 mass)")
a4.set_title("Calibrated retirement 2025–2050", loc="left", color=INK)
grid(a4); panel(a4, "D")
save(fig, "Figure_2")

# ---------------------------------------------------------------- Figure 4 (RQ3)
fig, ax = plt.subplots(figsize=(6.4, 3.6))
sb = R["countries"]["ES"]["saving_pct"]["S_B"]
ax.axhspan(sb["p05"], sb["p95"], color=NEUTRAL, alpha=0.25, lw=0)
ax.axhline(sb["p50"], color=INK2, lw=1.0, ls=(0, (4, 3)))
ax.text(5.9, 1.0, f"Selective reuse (S-B): median {sb['p50']:.1f}%,\nband = 5th–95th percentile", fontsize=7.2, color=INK2, va="bottom", ha="right")
edges = np.linspace(1.5, 6.0, 10)
mids = 0.5 * (edges[:-1] + edges[1:])
for cc in CC:
    d = D[D.country == cc]
    med, lo, hi = [], [], []
    for a, b in zip(edges[:-1], edges[1:]):
        g = 100 * d.loc[(d.k >= a) & (d.k < b), "gap_sa_net"]
        med.append(g.median()); lo.append(g.quantile(0.05)); hi.append(g.quantile(0.95))
    ax.plot(mids, lo, color=C[cc], lw=0.8, ls=(0, (2, 2)))
    ax.plot(mids, hi, color=C[cc], lw=0.8, ls=(0, (2, 2)))
    ax.plot(mids, med, color=C[cc], lw=2, marker=MK[cc], ms=5, mec="white", mew=0.8, label=NAME[cc])
ax.legend(loc="upper left", fontsize=7.6)
ax.set_xlim(1.4, 6.1); ax.set_ylim(0, 45)
ax.set_xlabel("Weibull shape k (higher = demolition concentrated at old age)")
ax.set_ylabel("Net carbon saving vs BAU (%)")
ax.set_title("Lifetime extension (S-A, net of refurbishment) by demolition-hazard shape", loc="left", color=INK)
grid(ax, "y")
save(fig, "Figure_4")

# ---------------------------------------------------------------- Figure 3 (RQ2)
fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.4, 3.2), gridspec_kw={"wspace": 0.75, "width_ratios": [1.15, 1]})
w = R["waste_2024"]
segs = [("rcv_r_share", "Recycled", "#257de0"), ("rcv_b_share", "Backfilled", "#f2a600"), ("dsp_share", "Landfilled", NEUTRAL)]
for i, cc in enumerate(CC):
    left = 0
    for key, lab, col in segs:
        v = 100 * w[cc][key]
        a1.barh(i, v, left=left, color=col, height=0.55, edgecolor="white", linewidth=2)
        if v > 7:
            a1.text(left + v / 2, i, f"{v:.1f}", ha="center", va="center", fontsize=7.4, color="white" if col != NEUTRAL else INK)
        elif v > 0.05:
            a1.annotate(f"{v:.1f}", xy=(left + v / 2, i - 0.28), xytext=(left + v / 2, i - 0.52),
                        ha="center", va="bottom", fontsize=7.0, color=INK,
                        arrowprops=dict(arrowstyle="-", color=INK2, lw=0.6))
        left += v
a1.set_yticks(range(3)); a1.set_yticklabels([NAME[c] for c in CC]); a1.set_ylim(2.45, -0.85)
a1.set_xlim(0, 105); a1.set_xlabel("Share of treated mineral C&D waste, 2024 (%)")
a1.set_title("Reported fate of mineral C&D waste", loc="left", color=INK)
a1.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for _, _, c in segs], labels=[l for _, l, _ in segs],
          ncol=3, loc="upper left", bbox_to_anchor=(0, -0.25), fontsize=7.4)
panel(a1, "A")

kept = float(np.mean([R["countries"][c]["carbon_per_t_demolished_tCO2e"]["p50"] for c in CC]) * 1000)
rows = [("Kept in service\n(structure A1–A3 carbon)", kept, kept, INK2),
        ("Brick to cementitious\nmaterial (low TRL)", 431.0, 431.0, "#257de0"),
        ("Concrete to cementitious\nmaterial (low TRL)", 26.0, 26.0, "#257de0"),
        ("Recycled to aggregate\n(current practice)", -9.0, 5.0, "#257de0")]
for j, (lab, lo, hi, col) in enumerate(rows):
    if lo == hi:
        low_trl = "low TRL" in lab
        a2.barh(j, hi, color="white" if low_trl else col, edgecolor=col, hatch="////" if low_trl else None, linewidth=1.0, height=0.55)
        a2.text(hi + 8, j, f"{hi:,.0f}", va="center", fontsize=7.4, color=INK)
    else:
        a2.barh(j, hi - lo, left=lo, color=col, height=0.55)
        a2.text(hi + 8, j, f"{lo:,.0f} to +{hi:,.0f}", va="center", fontsize=7.4, color=INK)
a2.set_yticks(range(len(rows))); a2.set_yticklabels([r[0] for r in rows], fontsize=7.2); a2.invert_yaxis()
a2.set_xlim(-20, 520); a2.axvline(0, color=INK2, lw=0.6)
a2.set_xlabel("Carbon avoided per tonne (kg CO₂e/t)")
a2.set_title("Carbon value of a tonne of demolition mass", loc="left", color=INK)
grid(a2); panel(a2, "B")
save(fig, "Figure_3")

# ---------------------------------------------------------------- Figure S1 (Supplementary)
top = REG.sort_values("outflow_Mt_p50", ascending=False).head(15).iloc[::-1].reset_index(drop=True)
fig, ax = plt.subplots(figsize=(6.4, 4.4))
for i, r in top.iterrows():
    ax.plot([r.outflow_Mt_p05, r.outflow_Mt_p95], [i, i], color=C[r.country], lw=1.6)
    ax.plot(r.outflow_Mt_p50, i, marker=MK[r.country], color=C[r.country], ms=7, mec="white", mew=1)
    ax.text(r.outflow_Mt_p95 + 0.8, i, f"{r.outflow_kg_per_m2_p50:.0f} kg/m²", va="center", fontsize=7.2, color=INK2)
ax.set_yticks(range(len(top))); ax.set_yticklabels([f"{n} ({c})" for n, c in zip(top.nuts2_id, top.country)], fontsize=7.6)
ax.set_xlabel("Demolition outflow 2025–2050 (Mt; median and 5th–95th percentile)")
ax.set_title("Fifteen NUTS-2 regions with the largest calibrated outflow", loc="left", color=INK)
ax.legend(handles=[plt.Line2D([], [], marker=MK[c], color=C[c], ls="", ms=7) for c in CC],
          labels=[NAME[c] for c in CC], loc="lower right", fontsize=7.6)
grid(ax)
save(fig, "Figure_S1")
print("Wrote Figure_2-4 and Figure_S1 to", FIG)
