import hashlib
import json
import logging
import platform
import time
from datetime import datetime, timezone
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path

import requests
import pandas as pd
import eurostat

# ==============================================================================
# CONFIGURATION (Pipeline Configuration)
# ==============================================================================
TARGET_COUNTRIES = ["ES", "NL", "FR"]
RAW_DIR = Path("data/raw")
LOG_DIR = Path("results")
RAW_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

RASMI_URL = "https://zenodo.org/records/10782341/files/MI_ranges_20230905.xlsx?download=1"
RASMI_FILE = RAW_DIR / "MI_ranges_20230905.xlsx"
RASMI_EXPECTED_MD5 = "7545b40c91df28ba2f4125d2e44e2864"

ENDPOINTS_TO_PING = {
    "EUBUCCO_v0.2_Docs": "https://docs.eubucco.com/v0.2/",
    "JRC_DBSM_R2025_Catalogue": "https://data.jrc.ec.europa.eu/dataset/a601a4a8-9289-4fc4-983a-25d54f957f3a",
}


CD_WASTE_CODE = "W121"          # Mineral waste from construction and demolition


STS_UNIT = "I21"                # Index, 2021 = 100
STS_REQUIRED_INDICATORS = ["PRC_PRR"]   # Output-price proxy; must be present for EVERY target country
                                     # (COST unavailable for FR in sts_copi_q)


HTTP_TIMEOUT = 120
HTTP_RETRIES = 3

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("RCR_Ingest_Audit")


# ==============================================================================
# HELPER FUNCTIONS
# ==============================================================================
def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def pkg_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "unknown"


def compute_md5(file_path: Path, chunk_size: int = 8192) -> str:
    hasher = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def check_reachability(name: str, url: str) -> dict:
    """Verify endpoint reachability via HEAD with streamed GET fallback."""
    try:
        resp = requests.head(url, allow_redirects=True, timeout=15)
        method = "HEAD"
        if resp.status_code in (403, 405):
            head_status = resp.status_code
            resp = requests.get(url, allow_redirects=True, timeout=15, stream=True)
            resp.close()
            method = f"GET (HEAD returned {head_status})"
        status = resp.status_code
        passed = 200 <= status < 400
        logger.info(f"[PING] {name}: HTTP {status} via {method} ({'PASS' if passed else 'FAIL'})")
        return {"url": url, "method": method, "http_status": status, "pass": passed,
                "checked_utc": utc_now()}
    except Exception as e:
        logger.error(f"[PING] {name} FAILED: {e}")
        return {"url": url, "http_status": None, "pass": False, "error": str(e),
                "checked_utc": utc_now()}


def download_with_retry(url: str, dest: Path) -> None:
    """Download file with exponential backoff and atomic rename."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    last_err = None
    for attempt in range(1, HTTP_RETRIES + 1):
        try:
            with requests.get(url, timeout=HTTP_TIMEOUT, stream=True) as resp:
                resp.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=1 << 16):
                        f.write(chunk)
            tmp.replace(dest)
            return
        except Exception as e:
            last_err = e
            logger.warning(f"Download attempt {attempt}/{HTTP_RETRIES} failed: {e}")
            time.sleep(2 ** attempt)
    if tmp.exists():
        tmp.unlink()
    raise RuntimeError(f"Download failed after {HTTP_RETRIES} attempts: {last_err}")


def latest_period_by_country(df: pd.DataFrame, time_cols: list) -> dict:
    """Identify latest non-null reporting period per country."""
    out = {}
    for g in TARGET_COUNTRIES:
        sub = df[df["geo"] == g]
        if sub.empty or not time_cols:
            out[g] = None
            continue
        has_data = sub[time_cols].notna().any()
        periods = has_data[has_data].index
        out[g] = max(periods) if len(periods) else None
    return out


# ==============================================================================
# 1. RASMI DOWNLOAD & MD5 VERIFICATION
# ==============================================================================
def ingest_and_audit_rasmi() -> dict:
    logger.info("Starting RASMI v20230905-B ingestion and MD5 verification...")
    result = {"dataset": "RASMI_v20230905-B", "source_url": RASMI_URL, "pass": False}

    if not RASMI_FILE.exists():
        download_with_retry(RASMI_URL, RASMI_FILE)
        result["retrieved_utc"] = utc_now()
        logger.info(f"Downloaded RASMI to {RASMI_FILE}")
    else:
        result["retrieved_utc"] = "cached (pre-existing local file)"
        logger.info(f"RASMI already exists locally at {RASMI_FILE}")

    actual_md5 = compute_md5(RASMI_FILE)
    md5_match = actual_md5.lower() == RASMI_EXPECTED_MD5.lower()
    result.update({"expected_md5": RASMI_EXPECTED_MD5, "actual_md5": actual_md5,
                   "md5_match": md5_match, "file_bytes": RASMI_FILE.stat().st_size})

    if not md5_match:
        logger.warning(f"RASMI MD5 MISMATCH! Expected {RASMI_EXPECTED_MD5}, got {actual_md5}")
    else:
        logger.info("RASMI MD5 checksum verified (PASS).")

    try:
        xl = pd.ExcelFile(RASMI_FILE)
        result["sheet_names"] = xl.sheet_names
        result["pass"] = md5_match and len(xl.sheet_names) > 0
    except Exception as e:
        result["error"] = str(e)
        logger.error(f"Failed to parse RASMI Excel workbook: {e}")

    return result


# ==============================================================================
# 2. EUROSTAT SDMX INGESTION & FILTERING (ES, NL, FR)
# ==============================================================================
def ingest_eurostat_table(code: str, filter_nace_f: bool = False) -> dict:
    logger.info(f"Fetching Eurostat table '{code}' via official SDMX client...")
    result = {"dataset": f"Eurostat_{code}", "countries": TARGET_COUNTRIES, "pass": False}

    try:
        df = eurostat.get_data_df(code, flags=False)
        result["retrieved_utc"] = utc_now()
        if df is None or df.empty:
            raise ValueError(f"Empty dataframe returned for {code}")

        geo_col = [c for c in df.columns if c.startswith("geo")][0]
        df = df.rename(columns={geo_col: "geo"})
        time_cols = [c for c in df.columns if c[:4].isdigit()]

        # Locked 3-country scope (full raw extract kept for provenance)
        df_sub = df[df["geo"].isin(TARGET_COUNTRIES)].copy()
        if filter_nace_f and "nace_r2" in df_sub.columns:
            df_sub = df_sub[df_sub["nace_r2"] == "F"].copy()

        raw_path = RAW_DIR / f"eurostat_{code}_ES_NL_FR.parquet"
        df_sub.to_parquet(raw_path, index=False)
        df_sub.to_csv(raw_path.with_suffix('.csv'), index=False, encoding='utf-8')
        result["raw_file"] = str(raw_path)
        result["raw_rows"] = len(df_sub)

        checks = {}

        
        if code in ("env_wasgen", "env_wastrt"):
            cd = df_sub[df_sub["waste"] == CD_WASTE_CODE].copy()
            cd_path = RAW_DIR / f"eurostat_{code}_{CD_WASTE_CODE}_ES_NL_FR.parquet"
            cd.to_parquet(cd_path, index=False)
            cd.to_csv(cd_path.with_suffix('.csv'), index=False, encoding='utf-8')
            result["analysis_selection"] = {"waste": CD_WASTE_CODE}
            if filter_nace_f:
                result["analysis_selection"]["nace_r2"] = "F"
            checks["cd_waste_all_countries"] = set(TARGET_COUNTRIES).issubset(set(cd["geo"]))
            analysis = cd
            result["analysis_file"] = str(cd_path)

        
        elif code == "sts_copi_q":
            locked = df_sub[df_sub["unit"] == STS_UNIT].copy()
            lock_path = RAW_DIR / f"eurostat_{code}_{STS_UNIT}_ES_NL_FR.parquet"
            locked.to_parquet(lock_path, index=False)
            locked.to_csv(lock_path.with_suffix('.csv'), index=False, encoding='utf-8')
            result["analysis_selection"] = {"unit": STS_UNIT}
            result["analysis_file"] = str(lock_path)

            coverage = {}
            for g in TARGET_COUNTRIES:
                gsub = locked[locked["geo"] == g]
                present = sorted(gsub.loc[gsub[time_cols].notna().any(axis=1), "indic_bt"].unique())
                coverage[g] = present
            result["indicator_coverage"] = coverage
            result["required_indicators"] = STS_REQUIRED_INDICATORS
            missing = {g: [i for i in STS_REQUIRED_INDICATORS if i not in coverage[g]]
                       for g in TARGET_COUNTRIES}
            missing = {g: m for g, m in missing.items() if m}
            result["missing_required_indicators"] = missing
            checks["required_indicators_all_countries"] = not missing
            if missing:
                logger.warning(f"[EUROSTAT] {code}: missing required indicators {missing}")
            analysis = locked
        else:
            analysis = df_sub

        if code == "env_wastrt" and "wst_oper" in df_sub.columns:
            result["has_RCV_B_backfilling"] = "RCV_B" in set(df_sub["wst_oper"])
            result["has_HAZ_split"] = "HAZ" in set(df_sub.get("hazard", []))

        
        present_countries = sorted(analysis["geo"].unique().tolist())
        result.update({
            "analysis_rows": len(analysis),
            "present_countries": present_countries,
            "all_target_countries_present": set(TARGET_COUNTRIES).issubset(set(present_countries)),
            "latest_period_by_country": latest_period_by_country(analysis, time_cols),
            "checks": checks,
        })
        result["pass"] = (len(analysis) > 0
                          and result["all_target_countries_present"]
                          and all(checks.values()))

        logger.info(
            f"[EUROSTAT] {code}: {len(analysis)} analysis rows | "
            f"Latest by country: {result['latest_period_by_country']} | "
            f"{'PASS' if result['pass'] else 'FAIL'}"
        )
    except Exception as e:
        result["error"] = str(e)
        logger.error(f"[EUROSTAT] {code} FAILED: {e}")

    return result


# ==============================================================================
# MAIN EXECUTION
# ==============================================================================
def main():
    logger.info("=== STARTING INGESTION: 01_ingest_audit.py ===")
    report = {
        "run_started_utc": utc_now(),
        "environment": {   
            "python": platform.python_version(),
            "eurostat": pkg_version("eurostat"),
            "pandas": pkg_version("pandas"),
            "requests": pkg_version("requests"),
            "pyarrow": pkg_version("pyarrow"),
        },
        "target_countries": TARGET_COUNTRIES,
        "locked_selections": {
            "cd_waste_code": CD_WASTE_CODE,
            "sts_unit": STS_UNIT,
            "sts_required_indicators": STS_REQUIRED_INDICATORS,
        },
        "reachability_pings": {},
        "datasets": {},
    }

    for name, url in ENDPOINTS_TO_PING.items():
        report["reachability_pings"][name] = check_reachability(name, url)

    try:
        report["datasets"]["rasmi"] = ingest_and_audit_rasmi()
    except Exception as e:
        logger.error(f"RASMI ingestion FAILED: {e}")
        report["datasets"]["rasmi"] = {"dataset": "RASMI_v20230905-B", "pass": False, "error": str(e)}

    report["datasets"]["env_wasgen"] = ingest_eurostat_table("env_wasgen", filter_nace_f=True)
    report["datasets"]["env_wastrt"] = ingest_eurostat_table("env_wastrt", filter_nace_f=False)
    report["datasets"]["sts_copi_q"] = ingest_eurostat_table("sts_copi_q", filter_nace_f=False)

    all_pings_pass = all(v["pass"] for v in report["reachability_pings"].values())
    all_data_pass = all(v["pass"] for v in report["datasets"].values())
    report["failed_components"] = (
        [k for k, v in report["reachability_pings"].items() if not v["pass"]]
        + [k for k, v in report["datasets"].items() if not v["pass"]]
    )
    report["overall_smoke_test_pass"] = all_pings_pass and all_data_pass
    report["run_finished_utc"] = utc_now()

    report_path = LOG_DIR / "ingest_verification_log.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    logger.info(f"=== AUDIT COMPLETE | OVERALL PASS: {report['overall_smoke_test_pass']} ===")
    if report["failed_components"]:
        logger.info(f"Failed components: {report['failed_components']}")
    logger.info(f"Full audit log written to: {report_path}")


if __name__ == "__main__":
    main()
