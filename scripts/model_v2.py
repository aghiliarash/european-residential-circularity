"""
model_v2.py - Calibrated dynamic material stock-flow and carbon-circularity model (v2)

Library used by 04_run_model_v2.py. All quantities are in tonnes, tCO2e and m2 unless noted.

Changes against v1 (see CHANGELOG.md):
  * Retirement: Weibull shape k and scale L are not fixed. They are drawn from a prior and
    kept only where the modelled 2025 annual retirement rate matches observed national
    demolition rates (approximate Bayesian computation, rejection sampling).
  * Cohort ages are spread uniformly across construction years inside each epoch instead of
    a single midpoint year.
  * Floor area is anchored to national dwelling statistics (dwellings x mean usable area x
    gross-to-usable factor g).
  * Netherlands: share of floor area mapped to RASMI multi-family intensities is drawn from a
    range derived from CBS dwelling-type statistics instead of EUBUCCO's estimated subtype.
  * Material intensities are sampled from RASMI's full empirical quantile function
    (p0...p100), not uniformly between p25 and p75.
  * Structural-class shares are drawn once per country x epoch x subtype and shared by all
    regions (v1 drew them independently per cohort, so uncertainty averaged out).
  * Lifetime extension (S-A) carries a refurbishment burden phi x new-build A1-A3 carbon for
    every m2 whose demolition it avoids.
  * Mineral recovery reported by Eurostat (recycling, backfilling) is carried through to
    avoided carbon via aggregate substitution, so the 'backfilling illusion' is quantified.
  * Regions are modelled explicitly (NUTS-2), sharing all epistemic draws.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import qmc

MATERIALS = ["concrete", "brick", "wood", "steel", "glass", "plastics", "aluminum", "copper"]
MINERAL = ["concrete", "brick"]          # materials reported under Eurostat W121
STRUCTURES = ["C", "M", "T", "S"]
COUNTRIES = ["ES", "NL", "FR"]
START, END = 2025, 2050

EPOCH_YEARS = {
    "pre_1945": (1880, 1944), "1945_1969": (1945, 1969), "1970_1979": (1970, 1979),
    "1980_1989": (1980, 1989), "1990_1999": (1990, 1999), "2000_2009": (2000, 2009),
    "2010_plus": (2010, 2024),
}
N_YEAR_POINTS = 9

# A1-A3 factors and 2021 primary prices (unchanged from v1; ICE v3.0 / OEKOBAUDAT benchmarks)
EF = {"concrete": 0.14, "brick": 0.24, "wood": 0.31, "steel": 1.85,
      "glass": 1.44, "plastics": 2.53, "aluminum": 6.67, "copper": 2.71}
PRICE_2021 = {"concrete": 65.0, "brick": 110.0, "wood": 420.0, "steel": 950.0}
FREIGHT_EF = 0.085      # kg CO2e / t.km
SORT_EF = 18.0          # kg CO2e / t
EF_AGG_VIRGIN = 5.0     # kg CO2e / t, ICE v3 virgin aggregate
EF_AGG_RECYCLED = 6.0   # kg CO2e / t, ICE v3 recycled aggregate, no heat treatment

# Uncertain parameters: (low, high) of uniform distributions
PRIOR_K = (1.5, 6.0)
PRIOR_L = (60.0, 800.0)
DELTA_L = (15.0, 25.0)
REUSE_BAU = (0.01, 0.05)
REUSE_SB = (0.10, 0.30)
CARBON_PRICE = (60.0, 180.0)
DECON_PREMIUM = (0.15, 0.40)
PROXY_ERR = (0.96, 1.04)
GROSS_TO_USABLE = (1.10, 1.30)          # assumption, see manuscript Section 3.3
REFURB_PHI = (0.05, 0.35)               # assumption: refurbishment carbon / new-build carbon
NL_MULTIFAMILY_SHARE = (0.243, 0.357)   # derived from CBS 83704NED, see calibration_targets.csv
AGG_CREDIT = (-9.0, EF_AGG_VIRGIN)     # kg/t: -9 (Caro et al., 2024, concrete to aggregate incl. transport) to +5 (ICE virgin aggregate, zero processing)
# Improved recycling to cementitious material (Caro et al., 2024, Fig. 2; low technology readiness)
IMPR_CREDIT = {"concrete": 26.0, "brick": 431.0}   # kg CO2e per t of waste fraction

DIRICHLET_ALPHA = {True: 10.0, False: 20.0}   # pre-1980: True


def dirichlet_prior(country: str, epoch: str, subtype: str, shift: str | None = None) -> np.ndarray:
    pre80 = epoch in ("pre_1945", "1945_1969", "1970_1979")
    if country == "ES":
        p = ([0.55, 0.40, 0.02, 0.03] if pre80 else [0.78, 0.16, 0.01, 0.05]) if subtype == "apartment" \
            else ([0.30, 0.65, 0.03, 0.02] if pre80 else [0.55, 0.40, 0.02, 0.03])
    elif country == "NL":
        p = ([0.35, 0.55, 0.08, 0.02] if pre80 else [0.62, 0.30, 0.05, 0.03]) \
            if subtype in ("apartment", "terraced", "semi-detached") \
            else ([0.25, 0.60, 0.13, 0.02] if pre80 else [0.45, 0.42, 0.10, 0.03])
    else:
        p = ([0.58, 0.36, 0.04, 0.02] if pre80 else [0.75, 0.17, 0.04, 0.04]) if subtype == "apartment" \
            else ([0.28, 0.60, 0.10, 0.02] if pre80 else [0.48, 0.36, 0.13, 0.03])
    p = np.array(p, dtype=float)
    if shift == "concrete":
        p = p + np.array([0.10, 0, 0, 0])
    elif shift == "masonry":
        p = p + np.array([0, 0.10, 0, 0])
    return p / p.sum()


# ----------------------------------------------------------------------------------------
# Retirement
# ----------------------------------------------------------------------------------------
def _year_points(epoch: str) -> np.ndarray:
    lo, hi = EPOCH_YEARS[epoch]
    edges = np.linspace(lo, hi + 1, N_YEAR_POINTS + 1)
    return 0.5 * (edges[:-1] + edges[1:])


def _cum_hazard(age, k, L):
    return (np.maximum(age, 0.0) / L) ** k


def retirement_fraction(epoch: str, k: np.ndarray, L: np.ndarray) -> np.ndarray:
    """Share of the 2025 floor area of an epoch retired during 2025-2050 (conditional on survival)."""
    ys = _year_points(epoch)[:, None]
    a0, a1 = START - ys, END - ys
    frac = 1.0 - np.exp(-(_cum_hazard(a1, k, L) - _cum_hazard(a0, k, L)))
    return frac.mean(axis=0)


def annual_rate_2025(epoch: str, k: np.ndarray, L: np.ndarray) -> np.ndarray:
    ys = _year_points(epoch)[:, None]
    a0 = START - ys
    h = 1.0 - np.exp(-(_cum_hazard(a0 + 1.0, k, L) - _cum_hazard(a0, k, L)))
    return h.mean(axis=0)


def stock_annual_rate(epoch_shares: dict, k, L):
    return sum(w * annual_rate_2025(e, k, L) for e, w in epoch_shares.items())


def calibrate(epoch_shares: dict, band: tuple, n_prior: int, seed: int):
    """Rejection-sampling ABC: keep (k, L) pairs whose 2025 rate lies inside the observed band."""
    s = qmc.LatinHypercube(d=2, seed=seed).random(n_prior)
    k = PRIOR_K[0] + s[:, 0] * (PRIOR_K[1] - PRIOR_K[0])
    L = PRIOR_L[0] + s[:, 1] * (PRIOR_L[1] - PRIOR_L[0])
    rate = stock_annual_rate(epoch_shares, k, L)
    keep = (rate >= band[0]) & (rate <= band[1])
    return k[keep], L[keep], rate[keep], {"n_prior": int(n_prior), "n_accepted": int(keep.sum()),
                                          "acceptance_rate": float(keep.mean())}


# ----------------------------------------------------------------------------------------
# Material intensities
# ----------------------------------------------------------------------------------------
Q_LEVELS = np.array([0, 5, 25, 50, 75, 95, 100]) / 100.0
Q_COLS = ["p_0", "p_5", "p_25", "p_50", "p_75", "p_95", "p_100"]


def load_rasmi(path) -> dict:
    xl = pd.ExcelFile(path)
    out = {f: {m: {} for m in MATERIALS} for f in ("RM", "RS")}
    for m in MATERIALS:
        d = xl.parse(m)
        d = d[d["R5_32"] == "OECD_EU15"]
        for f in ("RM", "RS"):
            for s in STRUCTURES:
                row = d[(d["function"] == f) & (d["structure"] == s)]
                out[f][m][s] = np.maximum.accumulate(row[Q_COLS].iloc[0].to_numpy(float)) if len(row) else np.zeros(7)
    return out


def sample_mi(rasmi: dict, n: int, seed: int) -> dict:
    """Inverse-CDF sampling of RASMI ranges (piecewise linear between published percentiles)."""
    keys = [(f, m, s) for f in ("RM", "RS") for m in MATERIALS for s in STRUCTURES]
    u = qmc.LatinHypercube(d=len(keys), seed=seed).random(n)
    out = {f: {m: np.zeros((n, 4)) for m in MATERIALS} for f in ("RM", "RS")}
    for j, (f, m, s) in enumerate(keys):
        out[f][m][:, STRUCTURES.index(s)] = np.interp(u[:, j], Q_LEVELS, rasmi[f][m][s])
    return out


# ----------------------------------------------------------------------------------------
# Main ensemble for one country
# ----------------------------------------------------------------------------------------
def country_ensemble(cc: str, coh: pd.DataFrame, draws: dict, mi: dict, waste: dict,
                     anchor: np.ndarray, rng: np.random.Generator, prior_shift: str | None = None) -> dict:
    """coh: harmonised cohorts of one country with columns nuts2_id, epoch, subtype, gfa_m2, is_pre_1980."""
    n = len(anchor)
    k, L, dL = draws["k"], draws["L"], draws["dL"]
    r_bau, r_sb, phi = draws["r_bau"], draws["r_sb"], draws["phi"]

    combos = coh.groupby(["epoch", "subtype"], as_index=False)["gfa_m2"].sum()
    apt_share = coh.loc[coh.subtype == "apartment", "gfa_m2"].sum() / coh["gfa_m2"].sum()
    if cc == "NL":
        lam = np.clip(draws["theta_nl"] / apt_share, 0.0, 1.0)   # fraction of 'apartment' area treated as RM
    else:
        lam = np.ones(n)

    I_mass, I_ec, I_min, f_bau, f_sa, pre80 = {}, {}, {}, {}, {}, {}
    I_con, I_brk = {}, {}
    frac_cache_b, frac_cache_a = {}, {}
    for _, row in combos.iterrows():
        e, sub = row["epoch"], row["subtype"]
        p = rng.dirichlet(DIRICHLET_ALPHA[e in ("pre_1945", "1945_1969", "1970_1979")]
                          * dirichlet_prior(cc, e, sub, prior_shift), size=n)
        w_rm = lam if sub == "apartment" else np.zeros(n)
        mass = np.zeros(n); ec = np.zeros(n); mn = np.zeros(n); con = np.zeros(n); brk = np.zeros(n)
        for m in MATERIALS:
            mi_m = w_rm * np.sum(p * mi["RM"][m], axis=1) + (1 - w_rm) * np.sum(p * mi["RS"][m], axis=1)
            mass += mi_m / 1000.0
            ec += mi_m / 1000.0 * EF[m]
            if m in MINERAL:
                mn += mi_m / 1000.0
            if m == "concrete":
                con += mi_m / 1000.0
            if m == "brick":
                brk += mi_m / 1000.0
        I_mass[(e, sub)], I_ec[(e, sub)], I_min[(e, sub)] = mass, ec, mn
        I_con[(e, sub)], I_brk[(e, sub)] = con, brk
        if e not in frac_cache_b:
            frac_cache_b[e] = retirement_fraction(e, k, L)
            frac_cache_a[e] = retirement_fraction(e, k, L + dL)
        f_bau[(e, sub)], f_sa[(e, sub)] = frac_cache_b[e], frac_cache_a[e]
        pre80[(e, sub)] = e in ("pre_1945", "1945_1969", "1970_1979")

    regions = sorted(coh.nuts2_id.unique())
    keys = list(I_mass.keys())
    G = np.zeros((len(regions), len(keys)))
    piv = coh.groupby(["nuts2_id", "epoch", "subtype"])["gfa_m2"].sum()
    for (r, e, s), v in piv.items():
        G[regions.index(r), keys.index((e, s))] = v
    G_anch = G  # anchoring applied per draw below
    stack = lambda d: np.vstack([d[kk] for kk in keys])             # J x N
    Im, Ie, In = stack(I_mass), stack(I_ec), stack(I_min)
    Fb, Fa = stack(f_bau), stack(f_sa)
    P80 = np.array([pre80[kk] for kk in keys], dtype=float)[:, None]

    # regional (R x N) quantities, then anchor per draw
    stock_mass_r = (G_anch @ Im) * anchor
    out_mass_r = (G_anch @ (Im * Fb)) * anchor
    ec_new_r = (G_anch @ (Ie * Fb)) * anchor                     # new-build carbon to replace BAU demolition
    ec_new_sa_r = (G_anch @ (Ie * Fa)) * anchor
    out_min = (G_anch @ (In * Fb)).sum(0) * anchor
    out_con = (G_anch @ (stack(I_con) * Fb)).sum(0) * anchor
    out_brk = (G_anch @ (stack(I_brk) * Fb)).sum(0) * anchor
    out_pre80 = (G_anch @ (Im * Fb * P80)).sum(0) * anchor
    gfa_total = G.sum() * anchor

    ec_bau = ec_new_r.sum(0) * (1 - r_bau)
    ec_sa_gross = ec_new_sa_r.sum(0) * (1 - r_bau)
    avoided_new = ec_new_r.sum(0) - ec_new_sa_r.sum(0)
    refurb = phi * avoided_new
    ec_sa_net = ec_sa_gross + refurb
    ec_sb = ec_new_r.sum(0) * (1 - r_sb)
    mass_bau = out_mass_r.sum(0) * (1 - r_bau)
    mass_sa = (G_anch @ (Im * Fa)).sum(0) * anchor * (1 - r_bau)
    mass_sb = out_mass_r.sum(0) * (1 - r_sb)

    sav_sa_gross = ec_bau - ec_sa_gross
    sav_sa_net = ec_bau - ec_sa_net
    sav_sb = ec_bau - ec_sb
    gap_sa_net = sav_sa_net / ec_bau
    gap_sb = sav_sb / ec_bau
    r_star = r_bau + gap_sa_net * (1 - r_bau)                       # S-B reuse rate matching S-A
    phi_star = (sav_sa_gross - sav_sb) / avoided_new                # refurbishment share equalising S-A and S-B

    # Mineral circularity accounting under reported 2024 national splits
    min_rcy = out_min * waste["rcv_r_share"]
    min_bf = out_min * waste["rcv_b_share"]
    agg_credit = draws["agg_credit"] / 1000.0                        # t CO2e per t
    carbon_from_recycling = min_rcy * agg_credit
    carbon_from_backfill = min_bf * agg_credit
    impr_unit = (out_con * IMPR_CREDIT["concrete"] + out_brk * IMPR_CREDIT["brick"]) / 1000.0   # t CO2e if all mineral outflow
    carbon_impr_reported_share = impr_unit * waste["rcv_r_share"]                                 # recycled share routed to cement
    carbon_impr_full = impr_unit

    rate_2025 = sum((coh.groupby("epoch")["gfa_m2"].sum() / coh.gfa_m2.sum()).get(e, 0.0)
                    * annual_rate_2025(e, k, L) for e in EPOCH_YEARS)

    return {
        "regions": regions,
        "stock_mass_r": stock_mass_r, "out_mass_r": out_mass_r, "ec_new_r": ec_new_r * (1 - r_bau),
        "gfa_r": G.sum(1)[:, None] * anchor,
        "gfa_total": gfa_total, "stock_mass": stock_mass_r.sum(0), "out_mass": out_mass_r.sum(0),
        "mass_bau": mass_bau, "mass_sa": mass_sa, "mass_sb": mass_sb,
        "ec_bau": ec_bau, "ec_sa_gross": ec_sa_gross, "ec_sa_net": ec_sa_net, "ec_sb": ec_sb,
        "refurb": refurb, "gap_sa_gross": sav_sa_gross / ec_bau, "gap_sa_net": gap_sa_net, "gap_sb": gap_sb,
        "r_star": r_star, "phi_star": phi_star,
        "out_min": out_min, "min_rcy": min_rcy, "min_bf": min_bf,
        "carbon_from_recycling": carbon_from_recycling, "carbon_from_backfill": carbon_from_backfill,
        "carbon_impr_reported_share": carbon_impr_reported_share, "carbon_impr_full": carbon_impr_full,
        "out_con": out_con, "out_brk": out_brk,
        "haz_trt": out_pre80 * waste["haz_trt_share"], "haz_dsp": out_pre80 * waste["haz_dsp_share"],
        "rate_2025": rate_2025, "retired_share": out_mass_r.sum(0) / stock_mass_r.sum(0),
        "ec_per_t_structure": ec_new_r.sum(0) / out_mass_r.sum(0),
    }


def first_order_index(x: np.ndarray, y: np.ndarray, bins: int = 20) -> float:
    """First-order sensitivity (correlation ratio) estimated by quantile binning."""
    q = np.quantile(x, np.linspace(0, 1, bins + 1))
    idx = np.clip(np.searchsorted(q, x, side="right") - 1, 0, bins - 1)
    means = np.array([y[idx == b].mean() for b in range(bins) if np.any(idx == b)])
    counts = np.array([np.sum(idx == b) for b in range(bins) if np.any(idx == b)])
    return float(np.sum(counts * (means - y.mean()) ** 2) / np.sum((y - y.mean()) ** 2))


def joint_index(x1: np.ndarray, x2: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    """Closed second-order index of two (possibly correlated) inputs by 2-D quantile binning."""
    def cut(x):
        qq = np.quantile(x, np.linspace(0, 1, bins + 1))
        return np.clip(np.searchsorted(qq, x, side="right") - 1, 0, bins - 1)
    cell = cut(x1) * bins + cut(x2)
    ybar = y.mean(); tot = np.sum((y - ybar) ** 2); acc = 0.0
    for c in np.unique(cell):
        sel = cell == c
        acc += sel.sum() * (y[sel].mean() - ybar) ** 2
    return float(acc / tot)
