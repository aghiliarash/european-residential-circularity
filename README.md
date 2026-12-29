# European Residential Building Material Stocks & Carbon Circularity (`v2.2.4`)

Reproducible data, model code, calibration targets, and figure-generation pipeline for:

> **Preventing demolition waste vs. downcycling mineral flows: Demolition-calibrated stock projections and carbon circularity in European housing**  
> Seyedarash Aghili\*, Yurdakul Aygörmez  
> Department of Civil Engineering, Yıldız Technical University, Davutpaşa Campus, 34220 Istanbul, Türkiye  
> \*Corresponding author: `seyedarash.aghili@std.yildiz.edu.tr`

[![Code License: MIT](https://img.shields.io/badge/Code%20License-MIT-green.svg)](LICENSE)
[![Data License: CC BY 4.0](https://img.shields.io/badge/Data%20License-CC%20BY%204.0-lightgrey.svg)](LICENSE-DATA.md)

---

## Overview

This repository implements an offline, deterministic (`seed = 20261130`) dynamic material stock-flow and carbon-circularity model covering **39.94 million residential buildings across 48 mainland NUTS-2 regions** in Spain, the Netherlands, and France over **2025–2050**:

1. **Spatial Stock Assembly & Register Anchoring:** EUBUCCO v0.2 residential footprints and heights anchored to official national dwelling registers (CBS, INSEE, INE) via a gross-to-usable factor $g \sim U(1.10, 1.30)$.
2. **Probabilistic Material & Carbon Accounting:** Latin Hypercube Sampling (10,000 draws) over complete RASMI v20230905 OECD_EU15 quantile functions ($p_0$–$p_{100}$) and TABULA/EPISCOPE Dirichlet structural priors.
3. **Empirical Bayesian Demolition Calibration:** Rejection-sampling Approximate Bayesian Computation (ABC; 400,000 prior draws) constraining two-parameter Weibull survival hazards $(k, L)$ to observed national demolition bands.
4. **Circularity Scenarios, Mineral Recovery & Economics:** Evaluates BAU, lifetime extension (S-A: $+15$–$25$ yr, refurbishment burden $\varphi \sim U(0.05, 0.35)$), selective component reuse (S-B: $r_{\text{S-B}} \sim U(0.10, 0.30)$), Eurostat W121 mineral recovery (current aggregate/backfill vs. disaggregated concrete/brick cementitious upcycling), Module B6 operational-energy break-even ($\Delta e_{\text{op}}^*$), and 2026-Q2 secondary-to-primary price parity ($\pi_m^*$).

---

## Headline Results (medians of 10,000 Draws)

| Metric | Spain | Netherlands | France |
| :--- | :---: | :---: | :---: |
| Mainland residential buildings | 11,143,471 | 6,344,356 | 22,455,632 |
| Standing stock mass (Gt) | 4.2 | 1.6 | 5.9 |
| Calibrated 2025 retirement rate (% yr⁻¹) | 0.055 | 0.125 | 0.091 |
| Uncalibrated 70–100 yr prior rate (% yr⁻¹) | 1.75 | 2.52 | 3.51 |
| Extended 120–150 yr prior rate (% yr⁻¹) | 0.39 | 0.54 | 0.71 |
| Calibrated BAU replacement carbon, 2025–2050 (MtCO₂e) | 20.4 | 16.3 | 42.7 |
| Uncalibrated 70–100 yr BAU carbon, unanchored (MtCO₂e) | 536.8 | 173.4 | 915.7 |
| Extended 120–150 yr BAU carbon, unanchored (MtCO₂e) | 187.9 | 62.1 | 345.4 |
| Reported 2024 mineral recovery, Eurostat W121 (%) | 81.3 (4.0 backfill) | 99.5 (0.0 backfill) | 81.9 (16.3 backfill) |
| Carbon avoided under current aggregate/backfill routes (% of BAU) | −0.56 | −0.71 | −0.58 |
| Cementitious upcycling ceiling: concrete + brick (% of BAU) | 49.4 (4.4 + 44.9) | 69.9 (5.5 + 64.1) | 44.4 (3.7 + 40.5) |
| Lifetime extension (S-A) net carbon saving (%) | 10.6 | 14.1 | 11.8 |
| Selective component reuse (S-B) carbon saving (%) | 17.5 | 17.5 | 17.5 |
| Operational-energy break-even penalty, ΔT = 20 yr (kgCO₂e m⁻² yr⁻¹) | 14.4 | 14.3 | 14.5 |
| Required discount for cost parity: mineral / steel / wood (%) | 6.2–6.5 / 8.5 / 20.3 | 7.7–8.0 / 9.9 / 20.8 | 4.2–4.5 / 6.7 / 19.7 |

---

## Manuscript Table & Figure Mapping

| Manuscript Item | Repository Output |
| :--- | :--- |
| **Table 1** (Monte Carlo parameter summary) | `scripts/model_v2.py` |
| **Table 2** (Stock, calibration, flows, mineral recovery) | `results/v2/T1_stock_calibration.csv`, `T2_scenarios.csv`, `T3_circularity.csv`, `T7_revision_checks.csv` |
| **Table 3** (Secondary-material price parity) | `results/v2/T4_economics.csv` |
| **Table S1** (Calibration targets) | `data/calibration/calibration_targets.csv` |
| **Table S2** (Parameters) | `scripts/model_v2.py` |
| **Table S3** (Robustness) | `results/v2/T6_robustness.csv` |
| **Table S4** (Sensitivity) | `results/v2/T5_sensitivity.csv` |
| **Figures 1–4, S1 & Graphical Abstract** | `figures/v2/` |

---

## Quick start (offline reproduction)

Tested on Python 3.13 with NumPy 2.5, SciPy 1.18, pandas 3.0-3.1 and Matplotlib 3.11. All inputs are in `data/`, so no network access is needed once the packages are installed. A full run takes about 30 seconds.

```bash
pip install -r requirements.txt
python scripts/03b_harmonise_cohorts.py  # harmonised cohorts and scope
python scripts/04_run_model_v2.py        # calibration, 10,000-draw ensemble, sensitivity cases
python scripts/05a_framework_figure.py   # Figure 1
python scripts/05_figures_v2.py          # Figures 2-4 and S1
python scripts/08_revision_checks.py     # extended prior, concrete/brick split, Module B6, decarbonisation, ES subtype
python scripts/06_tables_v2.py           # tables T1-T6 and summary_tables_v2.xlsx (reads the output of 08)
python scripts/07_graphical_abstract.py  # graphical abstract (reads the model results)
```

Seed: `20261130`. A clean run reproduces every reported value. File bytes can differ in the last floating-point digits, compression or PDF dates, depending on the package builds.

`scripts/01`-`03`, `04_dmsa_tea_lhs.py` and `05_generate_figures.py` belong to version 1 and to the optional re-extraction of source data. They need network access and are not required to reproduce the article.

---

## Data Sources & Licensing

- **Code (`scripts/`):** Released under the [MIT License](LICENSE).
- **Processed cohorts, results, and figures (`data/processed/`, `results/`, `figures/`):** Released under [CC BY 4.0](LICENSE-DATA.md).
- **Third-party open datasets:** EUBUCCO v0.2 (`https://docs.eubucco.com/v0.2/`), RASMI v20230905 (`https://doi.org/10.5281/zenodo.10782341`), Eurostat (`env_wasgen`, `env_wastrt`, `sts_copi_q`), CBS StatLine (`82550NED`, `83704NED`, CBS 2025), INSEE/SDES (2024–2026), INE (2023, 2026), and Ministerio de Vivienda y Agenda Urbana (2025).

---

## Citation

If you use this code or processed dataset, please cite `CITATION.cff` or:

> Aghili, S., & Aygörmez, Y. (2026). *Preventing demolition waste vs. downcycling mineral flows: Demolition-calibrated stock projections and carbon circularity in European housing* (Version 2.2.4) [Software and data]. https://github.com/aghiliarash/european-residential-circularity

The earlier release, version 2.1.0, is archived at https://doi.org/10.5281/zenodo.25068298. Add the DOI of version 2.2.4 here once Zenodo has issued it.
