"""Fetch live mutual fund NAV history from mfapi.in for target large-cap schemes.

Queries `https://api.mfapi.in/mf/{scheme_code}` for 6 specified AMFI scheme codes,
parses `meta` + `data` into standardized DataFrames (`amfi_code`, `scheme_name`,
`fund_house`, `scheme_category`, `date`, `nav`), writes individual CSVs plus a
combined `all_live_nav.csv` inside `data/raw/live_nav/`, and prints a summary table.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd
import requests


API_BASE_URL = "https://api.mfapi.in/mf"
REQUEST_TIMEOUT_SECONDS = 15
POLITE_DELAY_SECONDS = 0.5

TARGET_SCHEMES: dict[int, str] = {
    125497: "HDFC Top 100 Direct",
    119551: "SBI Bluechip",
    120503: "ICICI Bluechip",
    118632: "Nippon Large Cap",
    119092: "Axis Bluechip",
    120841: "Kotak Bluechip",
}

OUTPUT_COLUMNS: list[str] = [
    "amfi_code",
    "scheme_name",
    "fund_house",
    "scheme_category",
    "date",
    "nav",
]


def get_project_root() -> Path:
    """Resolve the project root directory dynamically using pathlib.Path."""
    return Path(__file__).resolve().parent.parent


def fetch_scheme_payload(
    scheme_code: int,
    session: requests.Session | None = None,
    timeout: int = REQUEST_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Fetch JSON payload from mfapi.in for a single AMFI scheme code.

    Args:
        scheme_code: Numeric AMFI scheme code.
        session: Optional `requests.Session` for connection reuse.
        timeout: HTTP timeout in seconds (default 15s).

    Returns:
        Parsed JSON dictionary containing `meta` and `data`.

    Raises:
        requests.RequestException: On network, timeout, or non-2xx HTTP status errors.
        ValueError: If response payload is invalid or missing expected keys.
    """
    url = f"{API_BASE_URL}/{scheme_code}"
    client = session if session is not None else requests

    response = client.get(
        url,
        timeout=timeout,
        headers={"Accept": "application/json", "User-Agent": "Bluestock-MF-Capstone/1.0"},
    )
    response.raise_for_status()

    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError(f"Unexpected JSON structure for scheme {scheme_code}: expected dict.")

    if "meta" not in payload or "data" not in payload:
        raise ValueError(f"Missing 'meta' or 'data' keys in response for scheme {scheme_code}.")

    return payload


def parse_scheme_payload(scheme_code: int, payload: dict[str, Any]) -> pd.DataFrame:
    """Parse mfapi.in `meta` and `data` JSON payload into a clean, typed DataFrame.

    Args:
        scheme_code: Requested AMFI scheme code (used as fallback if missing in `meta`).
        payload: Parsed JSON dictionary from `fetch_scheme_payload`.

    Returns:
        Clean pandas DataFrame with columns:
        `amfi_code`, `scheme_name`, `fund_house`, `scheme_category`, `date`, `nav`
        sorted chronologically by date.

    Raises:
        ValueError: If no valid NAV rows are returned for the scheme.
    """
    meta = payload.get("meta") or {}
    records = payload.get("data") or []

    if not records:
        raise ValueError(f"API returned 0 NAV data points for scheme {scheme_code}.")

    raw_df = pd.DataFrame(records)
    if "date" not in raw_df.columns or "nav" not in raw_df.columns:
        raise ValueError(f"Scheme {scheme_code} 'data' items missing 'date' or 'nav' keys.")

    # mfapi.in returns dates in DD-MM-YYYY format; convert cleanly to ISO YYYY-MM-DD
    parsed_dates = pd.to_datetime(raw_df["date"], format="%d-%m-%Y", errors="coerce")
    # Fallback parse if format ever varies
    fallback_mask = parsed_dates.isna() & raw_df["date"].notna()
    if fallback_mask.any():
        parsed_dates.loc[fallback_mask] = pd.to_datetime(
            raw_df.loc[fallback_mask, "date"], dayfirst=True, errors="coerce"
        )

    parsed_nav = pd.to_numeric(raw_df["nav"], errors="coerce")

    amfi_val = int(meta.get("scheme_code") or scheme_code)
    scheme_name = str(meta.get("scheme_name") or TARGET_SCHEMES.get(scheme_code, "")).strip()
    fund_house = str(meta.get("fund_house") or "").strip()
    scheme_category = str(meta.get("scheme_category") or "").strip()

    clean_df = pd.DataFrame(
        {
            "amfi_code": amfi_val,
            "scheme_name": scheme_name,
            "fund_house": fund_house,
            "scheme_category": scheme_category,
            "_parsed_date": parsed_dates,
            "nav": parsed_nav,
        }
    )

    # Drop malformed rows with unparseable dates or non-numeric/non-positive NAVs
    clean_df = clean_df.dropna(subset=["_parsed_date", "nav"]).copy()
    clean_df = clean_df[clean_df["nav"] > 0].copy()

    if clean_df.empty:
        raise ValueError(f"No valid positive NAV rows remained after parsing scheme {scheme_code}.")

    clean_df = clean_df.sort_values("_parsed_date", ascending=True).drop_duplicates(
        subset=["amfi_code", "_parsed_date"], keep="last"
    )
    clean_df["date"] = clean_df["_parsed_date"].dt.strftime("%Y-%m-%d")

    return clean_df[OUTPUT_COLUMNS].reset_index(drop=True)


def fetch_and_save_all_live_navs(
    scheme_map: dict[int, str] | None = None,
    output_dir: Path | None = None,
    delay_seconds: float = POLITE_DELAY_SECONDS,
    verbose: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fetch live NAVs for all target schemes, save per-scheme & combined CSVs, and summarize.

    Args:
        scheme_map: Mapping of `{amfi_code: label}`. Defaults to `TARGET_SCHEMES`.
        output_dir: Directory to save CSV outputs. Defaults to `<project_root>/data/raw/live_nav`.
        delay_seconds: Polite delay (in seconds) between consecutive API requests.
        verbose: Whether to print progress and final summary table to stdout.

    Returns:
        Tuple of `(combined_nav_df, summary_df)`.
    """
    schemes = scheme_map if scheme_map is not None else TARGET_SCHEMES
    root = get_project_root()
    target_dir = output_dir if output_dir is not None else (root / "data" / "raw" / "live_nav")
    target_dir.mkdir(parents=True, exist_ok=True)

    fetched_frames: list[pd.DataFrame] = []
    summary_rows: list[dict[str, Any]] = []

    if verbose:
        print("=" * 96)
        print(f"FETCHING LIVE NAV DATA FROM {API_BASE_URL} ({len(schemes)} SCHEMES)")
        print("=" * 96)

    scheme_items = list(schemes.items())
    with requests.Session() as session:
        for idx, (code, label) in enumerate(scheme_items, start=1):
            if verbose:
                print(f"[{idx}/{len(scheme_items)}] Fetching AMFI {code} ({label})...", end=" ", flush=True)

            try:
                payload = fetch_scheme_payload(code, session=session, timeout=REQUEST_TIMEOUT_SECONDS)
                scheme_df = parse_scheme_payload(code, payload)

                scheme_csv_path = target_dir / f"live_nav_{code}.csv"
                scheme_df.to_csv(scheme_csv_path, index=False)
                fetched_frames.append(scheme_df)

                earliest_date = str(scheme_df["date"].min())
                latest_date = str(scheme_df["date"].max())
                official_name = str(scheme_df["scheme_name"].iloc[0])

                summary_rows.append(
                    {
                        "scheme_code": code,
                        "scheme_name": official_name,
                        "total_rows_fetched": int(len(scheme_df)),
                        "earliest_date": earliest_date,
                        "latest_nav_date": latest_date,
                        "status": "OK",
                    }
                )

                if verbose:
                    print(f"OK ({len(scheme_df):,} rows -> {scheme_csv_path.relative_to(root)})")

            except requests.exceptions.Timeout:
                err_msg = f"Timeout after {REQUEST_TIMEOUT_SECONDS}s"
                if verbose:
                    print(f"FAILED ({err_msg})")
                summary_rows.append(
                    {
                        "scheme_code": code,
                        "scheme_name": label,
                        "total_rows_fetched": 0,
                        "earliest_date": "N/A",
                        "latest_nav_date": "N/A",
                        "status": f"ERROR: {err_msg}",
                    }
                )
            except requests.exceptions.HTTPError as exc:
                status_code = exc.response.status_code if exc.response is not None else "Unknown"
                err_msg = f"HTTP {status_code}"
                if verbose:
                    print(f"FAILED ({err_msg})")
                summary_rows.append(
                    {
                        "scheme_code": code,
                        "scheme_name": label,
                        "total_rows_fetched": 0,
                        "earliest_date": "N/A",
                        "latest_nav_date": "N/A",
                        "status": f"ERROR: {err_msg}",
                    }
                )
            except (requests.exceptions.RequestException, ValueError, OSError) as exc:
                if verbose:
                    print(f"FAILED ({exc})")
                summary_rows.append(
                    {
                        "scheme_code": code,
                        "scheme_name": label,
                        "total_rows_fetched": 0,
                        "earliest_date": "N/A",
                        "latest_nav_date": "N/A",
                        "status": f"ERROR: {exc}",
                    }
                )

            # Polite delay between API calls (skip after the final scheme)
            if idx < len(scheme_items) and delay_seconds > 0:
                time.sleep(delay_seconds)

    summary_df = pd.DataFrame(summary_rows)

    if fetched_frames:
        combined_df = pd.concat(fetched_frames, ignore_index=True)
        combined_csv_path = target_dir / "all_live_nav.csv"
        combined_df.to_csv(combined_csv_path, index=False)
        if verbose:
            print("-" * 96)
            print(
                f"Saved combined dataset ({len(combined_df):,} total rows across "
                f"{len(fetched_frames)}/{len(scheme_items)} schemes) -> {combined_csv_path.relative_to(root)}"
            )
    else:
        combined_df = pd.DataFrame(columns=OUTPUT_COLUMNS)
        if verbose:
            print("-" * 96)
            print("[WARNING] No schemes succeeded; combined CSV was not written.")

    if verbose:
        print("\n" + "=" * 96)
        print("LIVE NAV FETCH SUMMARY")
        print("=" * 96)
        display_cols = [
            "scheme_code",
            "scheme_name",
            "total_rows_fetched",
            "earliest_date",
            "latest_nav_date",
        ]
        if (summary_df["status"] != "OK").any():
            display_cols.append("status")
        print(summary_df[display_cols].to_string(index=False))
        print("=" * 96)

    return combined_df, summary_df


def main() -> int:
    """CLI entry point for live NAV fetching."""
    try:
        combined_df, summary_df = fetch_and_save_all_live_navs(verbose=True)
        if combined_df.empty or (summary_df["total_rows_fetched"] == 0).all():
            return 1
        return 0
    except Exception as exc:
        print(f"[ERROR] Unexpected error in live NAV fetch pipeline: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
