"""Compare sts_copi_q PRC_PRR (output price) with COST for countries reporting both."""
import pandas as pd, numpy as np
from pathlib import Path
d = pd.read_parquet("data/raw/eurostat_sts_copi_q_ES_NL_FR.parquet")
t = [c for c in d.columns if c[:4].isdigit()]
def ser(g, i, u):
    s = d[(d.geo == g) & (d.indic_bt == i) & (d.unit == u)][t]
    return s.iloc[0].astype(float).dropna()
rows = []
for g in ["ES", "NL"]:
    lv = pd.concat([ser(g,"COST","I21"), ser(g,"PRC_PRR","I21")], axis=1, keys=["cost","price"]).dropna()
    yy = pd.concat([ser(g,"COST","PCH_SM"), ser(g,"PRC_PRR","PCH_SM")], axis=1, keys=["cost","price"]).dropna()
    qq = pd.concat([ser(g,"COST","PCH_PRE"), ser(g,"PRC_PRR","PCH_PRE")], axis=1, keys=["cost","price"]).dropna()
    for label, a, b in [("full", "0000", "9999"), ("2015-Q1..", "2015-Q1", "9999"), ("2021-Q1..", "2021-Q1", "9999")]:
        L = lv[(lv.index >= a) & (lv.index <= b)]; Y = yy[(yy.index >= a)]; Q = qq[(qq.index >= a)]
        rows.append({
            "geo": g, "window": label, "start": L.index[0], "end": L.index[-1], "n_quarters": len(L),
            "identical_series": bool((L.cost == L.price).all()),
            "cum_change_cost_pct": round(100*(L.cost.iloc[-1]/L.cost.iloc[0]-1), 1),
            "cum_change_price_pct": round(100*(L.price.iloc[-1]/L.price.iloc[0]-1), 1),
            "r_yoy": round(Y.cost.corr(Y.price), 3), "mad_yoy_pp": round((Y.price-Y.cost).abs().mean(), 2),
            "r_qoq": round(Q.cost.corr(Q.price), 3), "mad_qoq_pp": round((Q.price-Q.cost).abs().mean(), 2),
            "yoy_sign_agreement_pct": round(100*(np.sign(Y.cost) == np.sign(Y.price)).mean(), 0),
        })
    lag = {k: round(yy.cost.corr(yy.price.shift(-k)), 3) for k in range(0, 5)}
    print(g, "YoY r with price lagged k quarters behind cost:", lag)
out = pd.DataFrame(rows); Path("results").mkdir(exist_ok=True)
out.to_csv("results/price_proxy_check.csv", index=False); print(out.to_string(index=False))
