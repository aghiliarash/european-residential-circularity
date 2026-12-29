# Changelog

## 2.2.4 (2026-12-27) - Journal of Cleaner Production submission

### Changed
- README, CITATION.cff, .zenodo.json and licence files updated; table mapping follows the submitted manuscript (Table 1 parameters, Table 2 results, Table 3 prices).
- Version 2.1.0 is identified as the release behind DOI 10.5281/zenodo.25068298.
- Figures regenerated from the unchanged scripts. No model code, input or numerical result changed from 2.2.0.

## 2.2.0 (2026-12-16) - Journal of Cleaner Production revision

### Added
- `scripts/08_revision_checks.py` and `results/v2/revision_checks.json`, `T7_revision_checks.csv`: extended literature prior (k = 2.95, L ~ U(120, 150) yr), concrete vs clay-brick split of the cementitious potential, Module B6 break-even operational penalty, probability that selective reuse beats lifetime extension by Weibull-shape bin, Spanish apartment-share +/-0.10 sensitivity, and a linear 30% decarbonisation of concrete and steel factors by 2050. Main results in `model_v2_results.json` are unchanged.

### Changed
- Table 1 and Figure 2C now report the uncalibrated-prior BAU carbon from the v2 pipeline (536.8, 173.4, 915.7 MtCO2e) instead of hard-coded v1 values (460.7, 141.5, 810.9), so the comparison isolates the lifetime prior. Fold difference: 11-26 (was 9-23).
- Graphical abstract reads all values from the results JSON; panel 2 labels the small negative carbon balance.
- Figure 3A labels shares to one decimal, including Spain's 4.0% backfilling.
- Table 1 gains extended-prior rows and concrete/brick cementitious sub-rows.
- README: removed the reference to the deleted `docs/` folder; reproducibility statement now distinguishes byte-identical (CSV, JSON, XLSX) from value-identical outputs (gzip, figures).
- Title in CITATION.cff and .zenodo.json updated to the revised manuscript title.

## 2.1.0 (2026-12-10) - manuscript-aligned release
Added
- `scripts/05a_framework_figure.py`: conceptual framework diagram (Figure 1).
- `scripts/07_graphical_abstract.py`: graphical abstract.
- README section mapping repository outputs to manuscript figures and tables (main text and Supplementary Material).
- Improved-recycling (cementitious) route from Caro et al. (2024) as a sensitivity case: concrete 26 and brick 431 kgCO2e/t applied to the recycled share.

Changed
- Aggregate credit widened to U(-9, +5) kgCO2e/t (net burden of concrete-to-aggregate per Caro et al., 2024, to virgin-aggregate factor).
- Figures renumbered to match the manuscript: Figures 1-4 in the main text and Figure S1 in the Supplementary Material; Figure 2 combines the former floor-area/calibration and replacement-carbon figures in four panels.
- Figure 1 routes lifetime extension from the demolition hazard; label overlaps removed in Figures 2 and 4.
- Table T3 gains the cementitious-route row.
- Gzip outputs are written with a fixed timestamp.
- LICENSE-DATA.md states the CC BY 4.0 licence for data, results and figures.
- Spanish demolition targets now cite the primary ministry series (Observatorio de vivienda y suelo, Boletín anual 2024): 6,090-8,781 dwellings/yr in 2019-2022 and 32,287 at the 2006 peak. The earlier 15,101 figure was Andalucía only; the calibration band (0.03-0.12 %/yr) is unchanged, so results are unchanged.

## 2.0.0 (2026-12-10) - calibrated model

Data
- Missing construction years: known-age cohorts are rescaled to NUTS-2 totals in all three countries (v1 did this for France only and dropped 7.1% of Spanish and 1.1% of Dutch floor area). `scripts/03b_harmonise_cohorts.py`.
- Scope: the main analysis is mainland only. ES53 Illes Balears, ES63 Ceuta, ES64 Melilla, ES70 Canarias and FRM0 Corse are excluded (48 regions, 39.94 M buildings). All 53 regions are kept as a sensitivity case.
- Floor area is anchored to national dwelling statistics (dwellings x mean usable area x gross-to-usable factor 1.10-1.30). EUBUCCO floor area was 1.17x (NL), 1.45x (FR) and 1.69x (ES) usable floor area.
- Netherlands: the floor-area share mapped to RASMI multi-family intensities is drawn from 0.243-0.357 (CBS 83704NED) instead of EUBUCCO's 75.6% estimated apartment share.
- New `data/calibration/calibration_targets.csv` with every target, derivation and source URL.

Model (`scripts/model_v2.py`, `scripts/04_run_model_v2.py`)
- Demolition: Weibull shape k and scale L are calibrated per country by rejection-sampling ABC against observed demolition-rate bands (v1 fixed k = 3.5 and L = 70-100 years, which implied 1.75-3.51% retirement per year against 0.03-0.20% observed).
- Construction years are spread across each epoch (nine points) instead of one midpoint year.
- Material intensities are sampled from RASMI's full quantile function (p0-p100) by Latin Hypercube Sampling instead of U(p25, p75).
- Structural shares are drawn once per country x epoch x subtype and shared across regions (v1 drew independent shares per cohort, so the alpha robustness test could not fail).
- Lifetime extension (S-A) carries a refurbishment burden phi x new-build A1-A3 carbon per m2 of avoided demolition (phi ~ U(0.05, 0.35)); break-even phi* and break-even reuse rate r* are reported.
- Mineral recovery (RCV_R, RCV_B) is now carried through to avoided carbon via aggregate substitution (credit -1 to +5 kgCO2e/t, ICE v3).
- Regions are modelled explicitly (NUTS-2 matrices sharing all draws). The 'regional price dispersion' factor of v1 was removed because no regional price data exist.
- pi* is reported with the required discount (1 - pi*) and the probability of parity; d* is reported for component reuse (upper bound) and aggregate recycling.
- Sensitivity: first-order correlation ratios for all inputs against named outputs, plus a joint (k, L) index because k and L are correlated in the posterior.

Outputs
- `results/v2/`: model_v2_results.json, regional_results.csv, draws_summary.csv.gz, calibration_posterior.csv.gz, harmonisation_log.json, summary_tables_v2.xlsx and table CSVs.
- `figures/v2/`: Figures 1-5 (300 dpi PNG and vector PDF), colour-blind-checked palette with marker shapes and direct labels.
- v1 results and figures are kept unchanged in `results/v1_original/` and `figures/v1_original/`.

## 1.0.0 (2026-12-10)
- First release (uncalibrated lifetimes).
