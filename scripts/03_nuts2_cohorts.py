"""
03_nuts2_cohorts.py  -  NUTS-2 residential cohort aggregation (ES, NL, FR)

Builds NUTS-2 x subtype x construction-epoch cohorts of residential floor area
from EUBUCCO v0.2, with optional France age backfill from JRC DBSM R2025.

Data assumptions (checked against the published schemas):
  EUBUCCO v0.2  Hive-partitioned Parquet: buildings/parquet/nuts_id=<NUTS2>/<NUTS2>.parquet
                geometry = native GEOMETRY in EPSG:3035 (metres); age column = construction_year;
                per-attribute provenance in *_source ('gov-*', 'osm', 'msft', 'estimated').
                NUTS-2 assignment is the partition key nuts_id (NUTS 2016 codes).
  DBSM R2025    Per-country GeoPackage dbsm-<country>-R2025.gpkg, EPSG:3035, layer geom.
                epoch is a CLASS CODE from GHS-AGE, not a year:
                0 no data | 1 before 1980 | 2 1980-1990 | 3 1990-2000 | 4 2000-2010 | 5 2010-2020
                use: 0 unknown | 1 residential | 2 non-residential

Usage:
  python 03_nuts2_cohorts.py                       # ES, NL, FR; EUBUCCO from local copy or S3
  python 03_nuts2_cohorts.py --countries MT --dbsm MT=data/raw/dbsm/dbsm-malta-R2025.gpkg
"""
import argparse
import json
import logging
from datetime import datetime, timezone
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path

import duckdb
import requests

# ==============================================================================
# CONFIGURATION (Configuration)
# ==============================================================================
TARGET_COUNTRIES = ["ES", "NL", "FR"]

RAW_DIR = Path("data/raw")
EUBUCCO_LOCAL_DIR = RAW_DIR / "eubucco"          # optional local mirror: eubucco/nuts_id=XX11/XX11.parquet
DBSM_DIR = RAW_DIR / "dbsm"
GISCO_DIR = RAW_DIR / "gisco"
PROC_DIR = Path("data/processed")
LOG_DIR = Path("logs")
WORK_DB = PROC_DIR / "_work_nuts2.duckdb"
for d in [EUBUCCO_LOCAL_DIR, DBSM_DIR, GISCO_DIR, PROC_DIR, LOG_DIR]:
    d.mkdir(parents=True, exist_ok=True)

EUBUCCO_S3 = "s3://eubucco/v0.2/buildings/parquet"
EUBUCCO_S3_SETTINGS = [
    "SET s3_endpoint='s3.eubucco.com';", "SET s3_url_style='path';", "SET s3_region='eu';",
    "SET s3_access_key_id='';", "SET s3_secret_access_key='';",
]

# NUTS-2 code list used only to verify EUBUCCO nuts_id values (no spatial join needed)
GISCO_NUTS2_URL = ("https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/"
                   "NUTS_RG_01M_2021_4326_LEVL_2.geojson")
GISCO_NUTS2_FILE = GISCO_DIR / "NUTS_RG_01M_2021_4326_LEVL_2.geojson"

# DBSM R2025 per-country files (JRC FTP naming)
DBSM_BACKFILL = {"FR": DBSM_DIR / "dbsm-france-R2025.gpkg"}
DBSM_EPOCH_MAP = {1: "pre_1980", 2: "1980_1989", 3: "1990_1999", 4: "2000_2009", 5: "2010_plus"}

# Optional exclusions (e.g. ["ES63", "ES64", "ES70"] for a continental-only scope)
EXCLUDE_NUTS2: list = []

DEFAULT_FLOOR_HEIGHT_M = 3.0
MIN_VALID_AREA_M2 = 15.0
MAX_VALID_HEIGHT_M = 120.0
MAX_VALID_YEAR = 2025            # later years are treated as missing
DUCKDB_MEMORY_LIMIT = "4GB"
DUCKDB_THREADS = 4

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("RCR_NUTS2_Cohorts")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def pkg_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "unknown"


# ==============================================================================
# EPOCH DEFINITIONS
# ==============================================================================
def epoch_sql(year_expr: str) -> str:
    """Fine epochs (TABULA/EPISCOPE-aligned) from a construction year."""
    return f"""CASE
        WHEN {year_expr} IS NULL THEN 'UNKNOWN'
        WHEN {year_expr} < 1945 THEN 'pre_1945'
        WHEN {year_expr} < 1970 THEN '1945_1969'
        WHEN {year_expr} < 1980 THEN '1970_1979'
        WHEN {year_expr} < 1990 THEN '1980_1989'
        WHEN {year_expr} < 2000 THEN '1990_1999'
        WHEN {year_expr} < 2010 THEN '2000_2009'
        ELSE '2010_plus' END"""


def coarse_epoch_sql(year_expr: str) -> str:
    """Coarse epochs shared with DBSM R2025 (pre-1980 not subdivided)."""
    return f"""CASE
        WHEN {year_expr} IS NULL THEN 'UNKNOWN'
        WHEN {year_expr} < 1980 THEN 'pre_1980'
        WHEN {year_expr} < 1990 THEN '1980_1989'
        WHEN {year_expr} < 2000 THEN '1990_1999'
        WHEN {year_expr} < 2010 THEN '2000_2009'
        ELSE '2010_plus' END"""


def dbsm_epoch_sql(code_expr: str) -> str:
    whens = " ".join(f"WHEN {k} THEN '{v}'" for k, v in DBSM_EPOCH_MAP.items())
    return f"CASE {code_expr} {whens} ELSE NULL END"


# ==============================================================================
# HELPERS
# ==============================================================================
def ensure_gisco_nuts2() -> Path:
    if not GISCO_NUTS2_FILE.exists():
        logger.info("Downloading Eurostat GISCO NUTS-2 (2021) boundaries...")
        resp = requests.get(GISCO_NUTS2_URL, timeout=120)
        resp.raise_for_status()
        GISCO_NUTS2_FILE.write_bytes(resp.content)
    return GISCO_NUTS2_FILE


def eubucco_glob(cc: str) -> str:
    local = sorted(EUBUCCO_LOCAL_DIR.glob(f"nuts_id={cc}*/*.parquet"))
    if local:
        return (EUBUCCO_LOCAL_DIR / f"nuts_id={cc}*" / "*.parquet").as_posix()
    return f"{EUBUCCO_S3}/nuts_id={cc}*/*.parquet"


def connect() -> duckdb.DuckDBPyConnection:
    if WORK_DB.exists():
        WORK_DB.unlink()
    con = duckdb.connect(WORK_DB.as_posix())
    for s in ["INSTALL spatial;", "LOAD spatial;", "INSTALL httpfs;", "LOAD httpfs;",
              f"SET memory_limit = '{DUCKDB_MEMORY_LIMIT}';", f"SET threads = {DUCKDB_THREADS};",
              f"SET temp_directory = '{(PROC_DIR / '_duckdb_tmp').as_posix()}';",
              "SET preserve_insertion_order = false;"] + EUBUCCO_S3_SETTINGS:
        con.execute(s)
    return con


def shares(con, table: str, col: str) -> dict:
    rows = con.execute(f"""SELECT COALESCE(CAST({col} AS VARCHAR), '<null>') k, COUNT(*) n
                           FROM {table} GROUP BY 1 ORDER BY 2 DESC""").fetchall()
    tot = sum(n for _, n in rows) or 1
    return {k: round(n / tot, 4) for k, n in rows}


# ==============================================================================
# STEP 1: BUILDING-LEVEL RESIDENTIAL TABLE PER COUNTRY
# ==============================================================================
def build_country_table(con, cc: str) -> dict:
    src = eubucco_glob(cc)
    excl = ", ".join(f"'{x}'" for x in EXCLUDE_NUTS2) or "''"
    logger.info(f"[{cc}] Reading EUBUCCO v0.2 residential stock from {src}")
    con.execute(f"""
        CREATE OR REPLACE TABLE raw_{cc} AS
        SELECT
            id AS bldg_id,
            nuts_id AS nuts2_id,
            LOWER(COALESCE(subtype, 'unknown')) AS subtype,
            subtype_source,
            type_source,
            CASE WHEN construction_year_source = 'estimated' THEN NULL
                 WHEN construction_year > {MAX_VALID_YEAR} THEN NULL
                 ELSE construction_year END::INTEGER AS age_gt,
            construction_year::INTEGER AS age_reported,
            construction_year_source AS age_source_raw,
            TRY_CAST(height AS DOUBLE) AS height_m,
            TRY_CAST(floors AS DOUBLE) AS floors_reported,
            floors_source,
            ST_Area(geometry) AS footprint_m2,
            ST_X(ST_Centroid(geometry)) AS cx,
            ST_Y(ST_Centroid(geometry)) AS cy
        FROM read_parquet('{src}', hive_partitioning = true)
        WHERE type = 'residential' AND nuts_id NOT IN ({excl});
    """)
    n_raw = con.execute(f"SELECT COUNT(*) FROM raw_{cc}").fetchone()[0]

    excl_counts = con.execute(f"""
        SELECT
            SUM((footprint_m2 < {MIN_VALID_AREA_M2})::INT),
            SUM((height_m IS NULL)::INT),
            SUM((height_m <= 0)::INT),
            SUM((height_m > {MAX_VALID_HEIGHT_M})::INT),
            SUM((age_reported > {MAX_VALID_YEAR})::INT),
            SUM((age_gt < 1800)::INT)
        FROM raw_{cc}""").fetchone()

    con.execute(f"""
        CREATE OR REPLACE TABLE bldg_{cc} AS
        SELECT
            '{cc}' AS country_code, nuts2_id, bldg_id, subtype, subtype_source, age_gt,
            footprint_m2,
            CASE WHEN floors_reported IS NOT NULL AND floors_reported > 0 THEN floors_reported
                 ELSE GREATEST(1.0, ROUND(height_m / {DEFAULT_FLOOR_HEIGHT_M})) END AS floors_est,
            (floors_reported IS NULL OR floors_reported <= 0) AS floors_from_height,
            floors_source, type_source, cx, cy
        FROM raw_{cc}
        WHERE footprint_m2 >= {MIN_VALID_AREA_M2}
          AND height_m > 0 AND height_m <= {MAX_VALID_HEIGHT_M};
        ALTER TABLE bldg_{cc} ADD COLUMN gfa_m2 DOUBLE;
        UPDATE bldg_{cc} SET gfa_m2 = footprint_m2 * floors_est;
    """)

    s = con.execute(f"""SELECT COUNT(*), SUM(gfa_m2), AVG((age_gt IS NOT NULL)::DOUBLE),
                               SUM(CASE WHEN age_gt IS NOT NULL THEN gfa_m2 END) / SUM(gfa_m2),
                               AVG(floors_from_height::DOUBLE)
                        FROM bldg_{cc}""").fetchone()
    info = {
        "status": "PROCESSED",
        "source": src,
        "residential_buildings_read": int(n_raw),
        "excluded": {
            "footprint_below_min_m2": int(excl_counts[0] or 0),
            "height_missing": int(excl_counts[1] or 0),
            "height_nonpositive": int(excl_counts[2] or 0),
            "height_above_max_m": int(excl_counts[3] or 0),
        },
        "age_set_missing_after_max_year": int(excl_counts[4] or 0),
        "age_before_1800_kept_in_pre_1945": int(excl_counts[5] or 0),
        "valid_residential_buildings": int(s[0]),
        "total_gfa_m2": float(s[1] or 0),
        "gt_age_coverage_share_buildings": round(float(s[2] or 0), 4),
        "gt_age_coverage_share_gfa": round(float(s[3] or 0), 4),
        "floors_imputed_from_height_share": round(float(s[4] or 0), 4),
        "attribute_source_shares": {
            "type": shares(con, f"bldg_{cc}", "type_source"),
            "subtype": shares(con, f"bldg_{cc}", "subtype_source"),
            "floors": shares(con, f"bldg_{cc}", "floors_source"),
        },
        "nuts2_regions": [r[0] for r in con.execute(
            f"SELECT DISTINCT nuts2_id FROM bldg_{cc} ORDER BY 1").fetchall()],
    }
    con.execute(f"DROP TABLE raw_{cc}")
    logger.info(f"[{cc}] {s[0]:,} valid residential buildings | GFA {s[1]/1e6:,.1f} km2 | "
                f"construction-year coverage {s[2]*100:.1f}% of buildings, {s[3]*100:.1f}% of GFA")
    return info


# ==============================================================================
# STEP 2: GT-ONLY BENCHMARK (GFA rescaled to NUTS-2 totals)
# ==============================================================================
def export_gt_only_benchmark(con, cc: str) -> str:
    con.execute(f"""
        CREATE OR REPLACE TABLE cohorts_{cc}_GT_only AS
        WITH nuts_totals AS (SELECT nuts2_id, SUM(gfa_m2) AS nuts_total_gfa FROM bldg_{cc} GROUP BY 1),
        gt_sub AS (
            SELECT country_code, nuts2_id, subtype, {epoch_sql('age_gt')} AS epoch,
                   (age_gt < 1980)::INT AS is_pre_1980,
                   COUNT(*) AS building_count_gt, SUM(gfa_m2) AS gfa_gt_raw_m2
            FROM bldg_{cc} WHERE age_gt IS NOT NULL GROUP BY 1, 2, 3, 4, 5),
        gt_nuts_totals AS (SELECT nuts2_id, SUM(gfa_gt_raw_m2) AS gt_nuts_gfa FROM gt_sub GROUP BY 1)
        SELECT g.*, g.gfa_gt_raw_m2 * (nt.nuts_total_gfa / NULLIF(gn.gt_nuts_gfa, 0)) AS gfa_scaled_m2
        FROM gt_sub g JOIN nuts_totals nt USING (nuts2_id) JOIN gt_nuts_totals gn USING (nuts2_id);
    """)
    out = PROC_DIR / f"nuts2_cohorts_{cc}_GT_only_benchmark"
    con.execute(f"COPY cohorts_{cc}_GT_only TO '{out}.parquet' (FORMAT PARQUET);")
    con.execute(f"COPY cohorts_{cc}_GT_only TO '{out}.csv' (HEADER, DELIMITER ',');")
    logger.info(f"[{cc}] Exported GT-only benchmark to {out}.parquet/.csv")
    return f"{out}.parquet"


# ==============================================================================
# STEP 3: DBSM R2025 AGE BACKFILL + COMPARISON ON GT SUBSET
# ==============================================================================
def dbsm_backfill(con, cc: str, gpkg: Path) -> dict:
    logger.info(f"[{cc}] Loading DBSM R2025 epochs from {gpkg} ...")
    con.execute(f"""
        CREATE OR REPLACE TABLE dbsm_{cc} AS
        SELECT epoch AS dbsm_epoch_code, use AS dbsm_use, area AS dbsm_area, geom
        FROM ST_Read('{gpkg.as_posix()}');
    """)
    n_dbsm = con.execute(f"SELECT COUNT(*) FROM dbsm_{cc}").fetchone()[0]

    # Point-in-polygon on EUBUCCO centroids; one DBSM polygon per building
    # (prefer a known epoch, then residential use, then the largest polygon).
    con.execute(f"""
        CREATE OR REPLACE TABLE dbsm_match_{cc} AS
        SELECT b.bldg_id, d.dbsm_epoch_code, d.dbsm_use,
               COUNT(*) OVER (PARTITION BY b.bldg_id) AS n_candidates
        FROM bldg_{cc} b
        JOIN dbsm_{cc} d ON ST_Contains(d.geom, ST_Point(b.cx, b.cy))
        QUALIFY ROW_NUMBER() OVER (
            PARTITION BY b.bldg_id
            ORDER BY (d.dbsm_epoch_code > 0) DESC, (d.dbsm_use = 1) DESC, d.dbsm_area DESC) = 1;
    """)

    con.execute(f"""
        CREATE OR REPLACE TABLE bldg_{cc}_enriched AS
        SELECT b.*,
               m.dbsm_epoch_code,
               {dbsm_epoch_sql('m.dbsm_epoch_code')} AS dbsm_epoch,
               CASE WHEN b.age_gt IS NOT NULL THEN {epoch_sql('b.age_gt')}
                    WHEN m.dbsm_epoch_code = 1 THEN 'pre_1980_unresolved'
                    WHEN m.dbsm_epoch_code BETWEEN 2 AND 5 THEN {dbsm_epoch_sql('m.dbsm_epoch_code')}
                    ELSE 'UNKNOWN' END AS epoch,
               CASE WHEN b.age_gt IS NOT NULL THEN {coarse_epoch_sql('b.age_gt')}
                    ELSE COALESCE({dbsm_epoch_sql('m.dbsm_epoch_code')}, 'UNKNOWN') END AS epoch_coarse,
               CASE WHEN b.age_gt IS NOT NULL THEN 'EUBUCCO_v0.2'
                    WHEN m.dbsm_epoch_code BETWEEN 1 AND 5 THEN 'DBSM_R2025_GHS-AGE'
                    ELSE 'UNMATCHED' END AS age_source
        FROM bldg_{cc} b LEFT JOIN dbsm_match_{cc} m USING (bldg_id);
    """)

    match = con.execute(f"""
        SELECT COUNT(*), AVG((dbsm_epoch_code IS NOT NULL)::DOUBLE),
               AVG((dbsm_epoch_code BETWEEN 1 AND 5)::DOUBLE),
               AVG(CASE WHEN age_gt IS NULL THEN (dbsm_epoch_code BETWEEN 1 AND 5)::DOUBLE END),
               AVG((epoch_coarse <> 'UNKNOWN')::DOUBLE),
               SUM(CASE WHEN epoch_coarse <> 'UNKNOWN' THEN gfa_m2 END) / SUM(gfa_m2)
        FROM bldg_{cc}_enriched""").fetchone()
    multi = con.execute(f"SELECT AVG((n_candidates > 1)::DOUBLE) FROM dbsm_match_{cc}").fetchone()[0]

    # Agreement on buildings with both a EUBUCCO year and a DBSM epoch (coarse classes only)
    val = con.execute(f"""
        SELECT COUNT(*),
               AVG(({coarse_epoch_sql('age_gt')} = dbsm_epoch)::DOUBLE),
               AVG(((age_gt < 1980) = (dbsm_epoch_code = 1))::DOUBLE)
        FROM bldg_{cc}_enriched
        WHERE age_gt IS NOT NULL AND dbsm_epoch_code BETWEEN 1 AND 5""").fetchone()
    conf_path = LOG_DIR / f"dbsm_epoch_confusion_{cc}.csv"
    con.execute(f"""
        COPY (SELECT {coarse_epoch_sql('age_gt')} AS eubucco_epoch, dbsm_epoch, COUNT(*) AS n
              FROM bldg_{cc}_enriched
              WHERE age_gt IS NOT NULL AND dbsm_epoch_code BETWEEN 1 AND 5
              GROUP BY 1, 2 ORDER BY 1, 2)
        TO '{conf_path.as_posix()}' (HEADER, DELIMITER ',');""")

    result = {
        "status": "PROCESSED",
        "dbsm_file": str(gpkg),
        "dbsm_polygons_read": int(n_dbsm),
        "eubucco_buildings": int(match[0]),
        "centroid_in_dbsm_polygon_share": round(float(match[1] or 0), 4),
        "dbsm_known_epoch_share": round(float(match[2] or 0), 4),
        "dbsm_known_epoch_share_among_missing_age": round(float(match[3] or 0), 4),
        "multiple_dbsm_candidates_share": round(float(multi or 0), 4),
        "post_backfill_coarse_epoch_coverage_buildings": round(float(match[4] or 0), 4),
        "post_backfill_coarse_epoch_coverage_gfa": round(float(match[5] or 0), 4),
        "comparison_buildings": int(val[0]),
        "coarse_epoch_agreement": round(float(val[1] or 0), 4),
        "pre1980_flag_agreement": round(float(val[2] or 0), 4),
        "confusion_matrix_file": str(conf_path),
        "note": ("DBSM epochs come from the gridded GHS-AGE layer; backfilled pre-1980 buildings "
                 "are labelled 'pre_1980_unresolved' because DBSM does not split pre-1980."),
    }
    logger.info(f"[{cc}] DBSM backfill: coarse-epoch coverage {result['post_backfill_coarse_epoch_coverage_buildings']*100:.1f}% "
                f"| agreement on {val[0]:,} GT buildings: coarse epoch {result['coarse_epoch_agreement']*100:.1f}%, "
                f"pre-1980 flag {result['pre1980_flag_agreement']*100:.1f}%")
    return result


# ==============================================================================
# STEP 4: COHORT AGGREGATION
# ==============================================================================
def aggregate_cohorts(con, cc: str, enriched: bool) -> None:
    if enriched:
        src, epoch, coarse, age_src = (f"bldg_{cc}_enriched", "epoch", "epoch_coarse", "age_source")
    else:
        src = f"bldg_{cc}"
        epoch, coarse = epoch_sql("age_gt"), coarse_epoch_sql("age_gt")
        age_src = "CASE WHEN age_gt IS NOT NULL THEN 'EUBUCCO_v0.2' ELSE 'UNMATCHED' END"
    con.execute(f"""
        CREATE OR REPLACE TABLE cohorts_{cc} AS
        SELECT country_code, nuts2_id, subtype,
               {epoch} AS epoch, {coarse} AS epoch_coarse,
               CASE WHEN {coarse} = 'UNKNOWN' THEN NULL WHEN {coarse} = 'pre_1980' THEN 1 ELSE 0 END AS is_pre_1980,
               {age_src} AS age_source,
               COUNT(*) AS building_count,
               SUM((subtype_source = 'estimated')::INT) AS building_count_subtype_estimated,
               SUM(footprint_m2) AS footprint_m2,
               SUM(gfa_m2) AS gfa_m2
        FROM {src}
        GROUP BY ALL;
    """)


# ==============================================================================
# MAIN
# ==============================================================================
def run(countries: list, dbsm_files: dict) -> dict:
    logger.info("=== STARTING COHORT AGGREGATION: 03_nuts2_cohorts.py ===")
    audit = {
        "run_started_utc": utc_now(),
        "environment": {"duckdb": duckdb.__version__, "requests": pkg_version("requests")},
        "config": {
            "countries": countries, "eubucco_release": "v0.2", "crs": "EPSG:3035",
            "nuts2_assignment": "EUBUCCO partition key nuts_id (NUTS 2016 codes)",
            "exclude_nuts2": EXCLUDE_NUTS2, "min_footprint_m2": MIN_VALID_AREA_M2,
            "max_height_m": MAX_VALID_HEIGHT_M, "default_floor_height_m": DEFAULT_FLOOR_HEIGHT_M,
            "max_valid_year": MAX_VALID_YEAR,
            "dbsm_backfill_files": {k: str(v) for k, v in dbsm_files.items()},
        },
        "countries": {}, "dbsm_backfill": {}, "checks": {},
    }
    con = connect()

    gisco_ids = set()
    try:
        con.execute(f"CREATE TABLE gisco AS SELECT NUTS_ID FROM ST_Read('{ensure_gisco_nuts2().as_posix()}')")
        gisco_ids = {r[0] for r in con.execute("SELECT NUTS_ID FROM gisco").fetchall()}
    except Exception as e:
        logger.warning(f"GISCO NUTS-2 list unavailable: {e}")

    tables = []
    for cc in countries:
        try:
            info = build_country_table(con, cc)
        except Exception as e:
            logger.error(f"[{cc}] FAILED: {e}")
            audit["countries"][cc] = {"status": "FAILED", "error": str(e)}
            continue
        if gisco_ids:
            info["nuts2_not_in_gisco_2021"] = sorted(set(info["nuts2_regions"]) - gisco_ids)
        audit["countries"][cc] = info

        enriched = False
        if cc in dbsm_files:
            info["gt_only_benchmark_file"] = export_gt_only_benchmark(con, cc)
            gpkg = Path(dbsm_files[cc])
            if gpkg.exists():
                audit["dbsm_backfill"][cc] = dbsm_backfill(con, cc, gpkg)
                enriched = True
            else:
                logger.warning(f"[{cc}] DBSM file not found at {gpkg}; cohorts use EUBUCCO ages only.")
                audit["dbsm_backfill"][cc] = {"status": "DBSM_FILE_MISSING", "dbsm_file": str(gpkg)}
        aggregate_cohorts(con, cc, enriched)
        tables.append(f"cohorts_{cc}")

    if tables:
        con.execute("CREATE OR REPLACE TABLE canonical AS " +
                    " UNION ALL BY NAME ".join(f"SELECT * FROM {t}" for t in tables) +
                    " ORDER BY country_code, nuts2_id, subtype, epoch")
        tag = "_".join(countries)
        out = PROC_DIR / f"nuts2_residential_cohorts_{tag}"
        con.execute(f"COPY canonical TO '{out}.parquet' (FORMAT PARQUET);")
        con.execute(f"COPY canonical TO '{out}.csv' (HEADER, DELIMITER ',');")
        audit["output_files"] = [f"{out}.parquet", f"{out}.csv"]
        logger.info(f"Saved canonical NUTS-2 cohorts to {out}.parquet and .csv")

        # Reconciliation: cohort totals must equal building-level totals
        for cc in [t.split("_")[1] for t in tables]:
            b = con.execute(f"SELECT COUNT(*), SUM(gfa_m2) FROM bldg_{cc}").fetchone()
            c = con.execute(f"SELECT SUM(building_count), SUM(gfa_m2) FROM canonical WHERE country_code='{cc}'").fetchone()
            audit["checks"][f"{cc}_totals_reconcile"] = bool(b[0] == c[0] and abs((b[1] or 0) - (c[1] or 0)) < 1e-3 * max(b[1] or 1, 1))
            audit["checks"][f"{cc}_nuts2_codes_valid"] = not audit["countries"][cc].get("nuts2_not_in_gisco_2021")

    audit["checks"]["all_countries_processed"] = all(
        audit["countries"].get(cc, {}).get("status") == "PROCESSED" for cc in countries)
    audit["checks"]["dbsm_backfill_applied"] = all(
        v.get("status") == "PROCESSED" for v in audit["dbsm_backfill"].values()) if dbsm_files else None
    hard = [k for k, v in audit["checks"].items() if v is False and k != "dbsm_backfill_applied"]
    audit["overall_status"] = ("FAIL" if hard else
                               "PASS_WITH_WARNINGS" if audit["checks"]["dbsm_backfill_applied"] is False else "PASS")
    audit["run_finished_utc"] = utc_now()
    con.close()
    if WORK_DB.exists():
        WORK_DB.unlink()

    audit_path = LOG_DIR / f"nuts2_cohort_audit_{'_'.join(countries)}.json"
    audit_path.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    logger.info(f"=== COMPLETE | {audit['overall_status']} | Audit log: {audit_path} ===")
    return audit


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--countries", nargs="+", default=TARGET_COUNTRIES)
    ap.add_argument("--dbsm", nargs="*", default=None,
                    help="Override DBSM backfill files as CC=path (default: France only)")
    a = ap.parse_args()
    dbsm = DBSM_BACKFILL if a.dbsm is None else dict(x.split("=", 1) for x in a.dbsm)
    dbsm = {k: Path(v) for k, v in dbsm.items() if k in a.countries}
    run(a.countries, dbsm)
