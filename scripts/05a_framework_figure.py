"""
05a_framework_figure.py - Conceptual framework diagram (Figure 1 of the v2 manuscript).
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "figures/v2"
FIG.mkdir(parents=True, exist_ok=True)
INK, INK2, FILL, ACC, ACC_FILL = "#191919", "#666666", "#f2f2f2", "#257de0", "#e3effc"
plt.rcParams.update({"font.family": "DejaVu Sans", "savefig.dpi": 300, "pdf.fonttype": 42})

fig, ax = plt.subplots(figsize=(7.6, 4.6))
ax.set_xlim(0, 100); ax.set_ylim(0, 62); ax.axis("off")


def box(x, y, w, h, text, fill=FILL, edge=INK2, bold=False, size=7.2):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.2",
                                fc=fill, ec=edge, lw=0.9))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size, color=INK,
            fontweight="bold" if bold else "normal", linespacing=1.25)


def arrow(x0, y0, x1, y1, col=INK2):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="-|>", color=col, lw=0.9, shrinkA=0, shrinkB=0, mutation_scale=9))


def tag(x, y, text):
    ax.text(x, y, text, ha="center", va="center", fontsize=7.2, color="white", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.25,rounding_size=0.8", fc=ACC, ec=ACC))


# column headers
for x, t in [(11, "Stock"), (34.5, "Turnover"), (61.5, "End-of-life routes"), (89.5, "Indicators")]:
    ax.text(x, 60.5, t, ha="center", va="center", fontsize=8, color=INK2, fontweight="bold")

# Stock column
box(1, 47, 20, 8, "Floor area (EUBUCCO,\nanchored to dwelling\nstatistics)", size=6.9)
box(1, 35, 20, 8, "Material intensities\n(RASMI quantiles)")
box(1, 23, 20, 8, "Structural shares\n(typology priors)")
box(1, 6, 20, 10, "Standing stock and\nembodied carbon,\n2025", bold=True)
for y in (47, 35, 23):
    arrow(11, y, 11, y - 3.6 if y != 23 else 16.4)
arrow(11, 47, 11, 43.4); arrow(11, 35, 11, 31.4)

# Turnover column
box(26, 40, 17, 13, "Demolition hazard\nh(age; k, L)\ncalibrated to\nobserved national\ndemolition rates", fill=ACC_FILL, edge=ACC, size=6.9)
box(26, 6, 19, 10, "Demolition outflow\n2025–2050", bold=True)
arrow(21, 11, 26, 11)
arrow(34.5, 40, 34.5, 16.4, col=ACC)
tag(34.5, 28, "RQ1")

# Routes column
routes = [(50, "Lifetime extension (S-A)", "delays demolition"),
          (41, "Selective reuse (S-B)", "components reused"),
          (32, "Recycling", "aggregate or cementitious"),
          (23, "Backfilling", "quarry and earthwork fill"),
          (14, "Landfill", "")]
for y, t, sub in routes:
    ax.add_patch(FancyBboxPatch((50, y), 23, 6.4, boxstyle="round,pad=0.4,rounding_size=1.2", fc=FILL, ec=INK2, lw=0.9))
    ax.text(61.5, y + (4.2 if sub else 3.2), t, ha="center", va="center", fontsize=7.0, color=INK, fontweight="bold")
    if sub:
        ax.text(61.5, y + 1.8, sub, ha="center", va="center", fontsize=6.2, color=INK2)
    if y == 50:
        arrow(43.4, 50.5, 49.4, y + 3.2)   # lifetime extension acts on the hazard, not on the outflow
    else:
        arrow(45, 11, 49.4, y + 3.2)
# RQ3 bracket on S-A and S-B
ax.plot([49.3, 48.6, 48.6, 49.3], [56.4, 56.4, 41, 41], color=ACC, lw=1.0)
tag(46.25, 46.2, "RQ3")

# Indicators column
box(80, 38, 19, 12, "Mass indicator\nreported recovery =\nrecycling + backfilling", size=6.5)
box(80, 12, 19, 14, "Carbon indicator\nA1–A3 carbon of\nreplacement\nconstruction avoided\n(% of BAU)", fill=ACC_FILL, edge=ACC, size=6.5)
arrow(73.6, 35.2, 79.4, 45); arrow(73.6, 26.2, 79.4, 43)
# bus from S-A, S-B, recycling, backfilling to carbon indicator
for y in (53.2, 44.2, 35.2, 26.2):
    ax.plot([73.6, 76.5], [y, y], color=ACC, lw=0.9)
ax.plot([76.5, 76.5], [26.2, 53.2], color=ACC, lw=0.9)
ax.plot([76.5, 76.5], [26.2, 19], color=ACC, lw=0.9)
arrow(76.5, 19, 79.4, 19, col=ACC)
tag(89.5, 31.5, "RQ2")
ax.text(89.5, 28.4, "same tonnes,\ndifferent signals", ha="center", va="center", fontsize=6.4, color=INK2, style="italic")

fig.savefig(FIG / "Figure_1.png", bbox_inches="tight")
fig.savefig(FIG / "Figure_1.pdf", bbox_inches="tight")
print("Wrote Figure_1")
