# Beyond the backfilling illusion: demolition-calibrated material stock projections and carbon circularity of European residential buildings

Code and data for a building-level dynamic material stock model of **39.9 million residential buildings in 48 mainland NUTS-2 regions** of Spain (ES), the Netherlands (NL), and France (FR), covering 2025-2050. Version 2 calibrates demolition to observed national rates and anchors floor area to national dwelling statistics.

## Main results (v2, medians)

| Result | Spain | Netherlands | France |
|---|---:|---:|---:|
| Calibrated retirement rate 2025 (%/yr) | 0.055 | 0.125 | 0.091 |
| Rate implied by v1 lifetimes (%/yr) | 1.75 | 2.52 | 3.51 |
| BAU replacement carbon 2025-2050 (MtCO2e) | 20.4 | 16.3 | 42.7 |
| v1 value (MtCO2e) | 460.7 | 141.5 | 810.9 |
| Lifetime extension, net saving (%) | 10.6 | 14.1 | 11.8 |
| Selective reuse 10-30% saving (%) | 17.5 | 17.5 | 17.5 |
| Mineral recovery reported 2024 (%) | 81.3 | 99.5 | 81.9 |
| Carbon avoided by mineral recovery, current routes (% of BAU) | -0.56 | -0.71 | -0.58 |
| Carbon avoided if recycled share went to cementitious use (% of BAU) | 49.4 | 69.9 | 44.4 |

Full uncertainty intervals: `results/v2/summary_tables_v2.xlsx`.

## Repository structure

| Path | Contents |
|---|---|
| `data/raw/` | Immutable RASMI v20230905 and Eurostat `env_wastrt`, `env_wasgen`, and `sts_copi_q` extracts. |
| `data/processed/` | NUTS-2 cohorts from EUBUCCO v0.2 (v1) and harmonised v2 cohorts (mainland and all regions). |
| `data/calibration/` | `calibration_targets.csv`: national demolition, dwelling, and floor-area targets with sources. |
| `scripts/` | Scripts `01`-`03` for ingestion and EUBUCCO cohort extraction (v1); `03b`-`07` for the v2 model, tables, and figures. |
| `results/v2/` | v2 results (JSON, CSV, XLSX); `results/v1_original/` retains the v1 outputs. |
| `figures/v2/` | Figures 1-4, Figure S1, and graphical abstract (PNG 300 dpi and PDF); `figures/v1_original/` retains v1 figures. |
| `docs/` | `REVISION_NOTES.md`: v1 audit findings and how v2 addresses them. |

## Reproduce v2 (about 1 minute)

```bash
pip install -r requirements.txt

python scripts/03b_harmonise_cohorts.py  # harmonised cohorts and scope
python scripts/04_run_model_v2.py        # calibration, 10,000-draw ensemble, sensitivity cases
python scripts/05a_framework_figure.py   # Figure 1 (conceptual framework)
python scripts/05_figures_v2.py          # Figures 2-4 and S1
python scripts/06_tables_v2.py           # tables T1-T6 and summary_tables_v2.xlsx
python scripts/07_graphical_abstract.py  # graphical abstract
```

Scripts resolve paths from the repository root, so they can be run from any directory. Seed: `20261130`. Expected run time is about one minute on a laptop. A clean rerun reproduces every CSV, JSON, XLSX, gzip, and PNG file byte for byte; PDF figures differ only in their embedded creation date.

Re-extracting cohorts from EUBUCCO (`scripts/01`-`03`) requires network access to the EUBUCCO S3 bucket and Eurostat. The processed cohort file is included, so this step is optional.

## Mapping to the manuscript

| Repository output | Manuscript |
|---|---|
| `figures/v2/Figure_1` | Figure 1, conceptual framework |
| `figures/v2/Figure_2` | Figure 2 (A floor area, B retirement rate, C replacement carbon, D share retired) |
| `figures/v2/Figure_3` | Figure 3, mass vs carbon of mineral recovery |
| `figures/v2/Figure_4` | Figure 4, lifetime extension vs reuse by Weibull shape |
| `figures/v2/Figure_S1` | Supplementary Figure S1, regional outflows |
| `figures/v2/Graphical_Abstract` | Graphical abstract |
| `results/v2/T1`, `T2`, `T3` | Table 1, Panels A, B, and C |
| `results/v2/T4_economics.csv` | Table 2 |
| `data/calibration/calibration_targets.csv` | Supplementary Table S1 |
| `scripts/model_v2.py` (parameter ranges) | Supplementary Table S2 |
| `results/v2/T6_robustness.csv` | Supplementary Table S3 |
| `results/v2/T5_sensitivity.csv` | Supplementary Table S4 |

`scripts/01`-`03`, `04_dmsa_tea_lhs.py`, and `05_generate_figures.py` are the version 1 pipeline, kept for transparency. They are not needed to reproduce version 2.

## Method in brief

1. **Harmonise cohorts:** Rescale known-age floor area to NUTS-2 totals in every country; exclude island and enclave regions.
2. **Anchor floor area:** Dwellings x mean usable area x gross-to-usable factor U(1.10, 1.30), per country.
3. **Calibrate demolition:** Rejection-sampling ABC on Weibull (k, L) so the modelled 2025 retirement rate matches the observed national band.
4. **Propagate uncertainty:** Propagate RASMI quantile functions, Dirichlet structural shares, reuse rates, refurbishment burden, prices, and carbon prices through 10,000 Latin Hypercube draws.
5. **Report outcomes:** Scenario savings, break-even reuse rate, mineral-recovery carbon, hazardous fractions, secondary-material price parity, haulage break-even distances, first-order and joint sensitivity indices, and robustness cases.

Assumptions that are not data-derived (gross-to-usable factor range, refurbishment share range, the French upper and Spanish demolition bounds) are labelled as such in `calibration_targets.csv`, `model_v2.py`, and the manuscript.

## Data sources

EUBUCCO v0.2 ([docs.eubucco.com/v0.2](https://docs.eubucco.com/v0.2/)); RASMI v20230905 ([doi:10.5281/zenodo.10782341](https://doi.org/10.5281/zenodo.10782341)); Eurostat `env_wasgen`, `env_wastrt`, and `sts_copi_q`; CBS StatLine 82550NED, 83704NED, and the CBS levensloop analysis (2025); INSEE and SDES housing statistics; INE Censos 2021 and Cifras INE 01/2026; Ministerio de Vivienda y Agenda Urbana, Observatorio de vivienda y suelo (licensed demolitions); ICE v3 aggregate factors. Full citations and URLs are in `data/calibration/calibration_targets.csv`.

## Licence

Code: MIT. Processed data, results, and figures: CC-BY-4.0. Raw inputs retain their original ([licences](https://github.com/aghiliarash/european-residential-circularity?tab=MIT-1-ov-file)).

## Citation

```bash
@article{aghili_2026,
  author = {Aghili, Seyedarash and Aygörmez, Yurdakul},
  title = {Beyond the backfilling illusion: Demolition-calibrated projections and carbon circularity in European housing},
  year = {2026},
  journal = { },
  url = {https://github.com/aghiliarash/circular-housing-renewal-inflation}
}
```
See `CITATION.cff`. Archived on Zenodo: DOI to be added after the v2.1.0 release ([Zenodo DOI](https://doi.org/10.5281/zenodo.25068298)).
