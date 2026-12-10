"""
07_graphical_abstract.py - Graphical abstract (3984 x 1593 px at 300 dpi; Elsevier minimum 1328 x 531 px).

Panel 1 replacement carbon under assumed vs calibrated lifetimes (uncalibrated values from results/v1_original),
panel 2 reported mineral recovery by mass vs carbon avoided, panel 3 net lifetime-extension saving by Weibull shape.
Reads results/v2/model_v2_results.json written by 04_run_model_v2.py.
"""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "figures" / "v2"
import json, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt, numpy as np
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":11,"axes.spines.top":False,"axes.spines.right":False})
d=json.load(open(ROOT / "results/v2/model_v2_results.json"))
C={"ES":"#257de0","NL":"#f47230","FR":"#00b894"}; N={"ES":"Spain","NL":"Netherlands","FR":"France"}
fig,ax=plt.subplots(1,3,figsize=(13.28,5.31),gridspec_kw={"wspace":0.42})
fig.subplots_adjust(left=0.06,right=0.985,top=0.80,bottom=0.17)
x=np.arange(3); cs=["ES","NL","FR"]
# A
unc=[460.7,141.5,810.9]; cal=[20.4,16.3,42.7]
a=ax[0]; a.bar(x-0.19,unc,0.36,color="#bdbdbd",label="Assumed lifetimes"); a.bar(x+0.19,cal,0.36,color=[C[c] for c in cs],label="Calibrated to observed demolition")
a.set_yscale("log"); a.set_xticks(x,[N[c] for c in cs]); a.set_ylabel("MtCO₂e, 2025–2050")
for i in range(3): a.text(x[i]-0.19,unc[i]*1.12,f"{unc[i]:.0f}",ha="center",fontsize=10); a.text(x[i]+0.19,cal[i]*1.12,f"{cal[i]:.0f}",ha="center",fontsize=10)
a.set_ylim(5,6000); a.legend(frameon=False,fontsize=9,loc="upper left")
a.set_title("1  Calibration shrinks replacement\n    emissions 9–23-fold",loc="left",fontsize=12,fontweight="bold")
# B
rec=[81.3,99.5,81.9]; cur=[-0.56,-0.71,-0.58]; cem=[49.4,69.9,44.4]
b=ax[1]; w=0.26
b.bar(x-w,rec,w,color="#bdbdbd",label="Recovered by mass (reported)")
b.bar(x,cur,w,color=[C[c] for c in cs],label="Carbon avoided, current routes")
b.bar(x+w,cem,w,color="white",edgecolor=[C[c] for c in cs],hatch="///",label="Carbon avoided, cementitious (low TRL)")
for i in range(3): b.text(x[i],1.5,f"{cur[i]:.1f}",ha="center",fontsize=9)
b.axhline(0,color="black",lw=0.8); b.set_xticks(x,[N[c] for c in cs]); b.set_ylabel("% (mass) or % of replacement carbon"); b.set_ylim(-5,145)
b.legend(frameon=False,fontsize=8.5,loc="upper left",bbox_to_anchor=(0,1.02))
b.set_title("2  Recovered by mass ≠ carbon avoided",loc="left",fontsize=12,fontweight="bold")
# C
bins=["k 1.5-2.5","k 2.5-4.0","k 4.0-6.0"]; lab=["k < 2.5\nspread","k 2.5–4","k > 4\nat old age"]
c=ax[2]
c.axhspan(8.1,26.8,color="#eeeeee",zorder=0); c.axhline(17.5,ls="--",color="#555555",lw=1,zorder=1)
c.text(2.55,33.5,"grey band: component\nreuse 10–30%",ha="right",va="bottom",fontsize=8.5,color="#444444")
for j,cc in enumerate(cs):
    v=[d["countries"][cc]["by_weibull_shape"][bb]["S_A_net_pct"]["p50"] for bb in bins]
    c.bar(np.arange(3)+(j-1)*0.25,v,0.24,color=C[cc],label=N[cc],zorder=2)
c.set_xticks(np.arange(3),lab,fontsize=9.5); c.set_ylabel("Net saving, % of replacement carbon"); c.set_ylim(0,40)
c.set_xlabel("Age profile of demolition (Weibull shape)",fontsize=10)
c.legend(frameon=False,fontsize=9,loc="upper left",title="Lifetime extension +15–25 yr",title_fontsize=9)
c.set_title("3  Retention vs reuse depends on\n    who gets demolished",loc="left",fontsize=12,fontweight="bold")
fig.text(0.06,0.94,"39.9 million residential buildings · Spain, Netherlands, France · 2025–2050 · 10,000 Monte Carlo draws",fontsize=11,color="#333333")
OUT.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT / "Graphical_Abstract.png", dpi=300)
fig.savefig(OUT / "Graphical_Abstract.pdf")
print("Wrote Graphical_Abstract to", OUT)
