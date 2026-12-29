"""
Load Statistics Canada table 46-10-0092-01 unchanged into DuckDB (bronze layer).

    python -m pipeline.ingest_statcan                                # download the current table
    python -m pipeline.ingest_statcan --file raw_data/46100092.csv   # offline

Every source column is kept as text in raw.statcan_rents, plus _loaded_at (UTC) and _source_file.
Each StatCan download is a full snapshot, so a load replaces the whole table in one transaction:
re-running adds no duplicates, and a failed load leaves the previous data in place.
"""

from __future__ import annotations

import argparse
import io
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import httpx

from rentinel.config import Settings

PRODUCT_ID = "46100092"
WDS_URL = f"https://www150.statcan.gc.ca/t1/wds/rest/getFullTableDownloadCSV/{PRODUCT_ID}/en"
DOWNLOAD_DIR = Path("raw_data") / "statcan"
TABLE = "raw.statcan_rents"
REQUIRED_COLUMNS = {"REF_DATE", "GEO", "Rental unit type", "Estimates", "VALUE"}


def download(dest_dir: Path = DOWNLOAD_DIR, client: httpx.Client | None = None) -> Path:
    """Fetch the full-table zip through StatCan's Web Data Service and extract the data CSV."""
    own_client = client is None
    client = client or httpx.Client(timeout=60, follow_redirects=True)
    try:
        meta = client.get(WDS_URL).raise_for_status().json()
        if meta.get("status") != "SUCCESS":
            raise RuntimeError(f"StatCan did not return a download link: {meta}")
        content = client.get(meta["object"]).raise_for_status().content
    finally:
        if own_client:
            client.close()
    name = f"{PRODUCT_ID}.csv"
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        data = z.read(name)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / name
    dest.write_bytes(data)
    return dest


def load(csv_path: Path, db_path: str | Path) -> int:
    """Replace raw.statcan_rents with the contents of csv_path. Returns the number of rows loaded."""
    if not csv_path.is_file():
        raise FileNotFoundError(csv_path)
    with duckdb.connect(str(db_path)) as con:
        con.execute("BEGIN")
        try:
            con.execute("CREATE SCHEMA IF NOT EXISTS raw")
            con.execute(
                f"""CREATE OR REPLACE TABLE {TABLE} AS
                    SELECT *, ?::TIMESTAMPTZ AS _loaded_at, ?::VARCHAR AS _source_file
                    FROM read_csv(?, header = true, all_varchar = true, delim = ',', quote = '"')""",
                [datetime.now(timezone.utc), csv_path.name, str(csv_path)],
            )
            columns = {c[0] for c in con.execute(f"SELECT * FROM {TABLE} LIMIT 0").description}
            missing = REQUIRED_COLUMNS - columns
            if missing:
                raise ValueError(f"{csv_path} is not table 46-10-0092-01: missing columns {sorted(missing)}")
            rows = con.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]
            if not rows:
                raise ValueError(f"{csv_path} has no data rows")
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    return rows


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Load StatCan table 46-10-0092-01 into DuckDB.")
    ap.add_argument("--file", type=Path, help="use this CSV instead of downloading")
    ap.add_argument("--db", default=Settings().duckdb_path, help="DuckDB file (default: RENTINEL_DUCKDB_PATH)")
    args = ap.parse_args(argv)
    src = args.file or download()
    rows = load(src, args.db)
    print(f"Loaded {rows:,} rows from {src} into {TABLE} ({args.db})", file=sys.stderr)


if __name__ == "__main__":
    main()
