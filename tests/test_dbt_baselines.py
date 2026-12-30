"""The dbt gold table and the CSV importer must produce the same baselines."""
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

duckdb = pytest.importorskip("duckdb")
pytest.importorskip("dbt.adapters.duckdb")

from pipeline.ingest_statcan import load  # noqa: E402
from rentinel.config import Settings  # noqa: E402
from rentinel.data.baselines import BaselineTable  # noqa: E402
from rentinel.data.import_statcan import convert  # noqa: E402
from rentinel.orchestrator import Orchestrator  # noqa: E402

ROOT = Path(__file__).parent.parent
CMA = ", Census metropolitan area (CMA)"
ASK, PAID = "Average asking rent", "Average paid rent"
ROWS = [
    ("2026-01", "Halifax" + CMA, "Apartment - 1 bedroom", ASK, "1900"),
    ("2026-04", "Halifax" + CMA, "Apartment - 1 bedroom", ASK, "1950"),  # newest quarter wins
    ("2026-04", "Halifax" + CMA, "House - 2 bedrooms", ASK, "2100"),
    ("2026-04", "Halifax" + CMA, "Apartment - 2 bedrooms", ASK, "2400"),  # apartment beats house
    ("2026-04", "Halifax" + CMA, "Room", ASK, "870"),
    ("2026-01", "Moncton" + CMA, "Apartment - No bedroom", ASK, "1000"),
    ("2026-04", "Moncton" + CMA, "Apartment - No bedroom", ASK, ""),  # blank: keep the older quarter
    ("2026-04", "Québec" + CMA, "House - 3 or more bedrooms", ASK, "2300"),
    ("2026-04", "Québec" + CMA, "Apartment - 3 or more bedrooms", ASK, ""),
    ("2026-04", "Québec" + CMA, "Apartment - 3 or more bedrooms", PAID, "1260"),
    ("2026-04", "Saguenay" + CMA, "Apartment - 2 bedrooms", ASK, ""),
    ("2026-04", "Saguenay" + CMA, "Apartment - 2 bedrooms", PAID, "880"),
    ("2026-04", "Ottawa - Gatineau (Ontario part)" + CMA, "Apartment - 2 bedrooms", ASK, "2360"),
    ("2026-04", "Ottawa - Gatineau (Quebec part)" + CMA, "Apartment - 2 bedrooms", ASK, "1700"),
    ("2026-04", "Abbotsford - Mission" + CMA, "Apartment - 2 bedrooms", ASK, "1980"),
    ("2026-04", "All census metropolitan areas", "Apartment - 2 bedrooms", ASK, "2130"),
    ("2026-04", "Canada", "Apartment - 2 bedrooms", ASK, "2000"),
]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("dbt")
    src, db = tmp / "46100092.csv", tmp / "t.duckdb"
    with src.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(["REF_DATE", "GEO", "Rental unit type", "Estimates", "VALUE", "STATUS"])
        w.writerows([*r, "" if r[-1] else ".."] for r in ROWS)
    load(src, db)
    run = subprocess.run(
        [str(Path(sys.executable).parent / "dbt"), "build", "--project-dir", "dbt", "--profiles-dir", "dbt",
         "--target-path", str(tmp / "target"), "--log-path", str(tmp / "logs")],
        cwd=ROOT, env={**os.environ, "RENTINEL_DUCKDB_PATH": str(db)}, capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    return src, db


def test_gold_equals_csv_importer(built):
    src, db = built
    expected = {(r["cma"], r["bedrooms"]): (r["asking_rent"], r["period"], r["source"]) for r in convert(src)[0]}
    table = BaselineTable.from_duckdb(db)
    assert {(b.cma, b.bedrooms): (b.asking_rent, b.period, b.source) for b in table.rows} == expected
    assert table.get("Ottawa", 2).asking_rent == 2360 and table.get("Gatineau", 2).asking_rent == 1700
    assert table.get("Québec", 3).asking_rent == 2300
    assert table.get("Moncton", 0).period == "2026-01"
    assert table.get("Saguenay", 2) is None
    assert not table.is_sample


def test_dimensions(built):
    with duckdb.connect(str(built[1]), read_only=True) as con:
        geo = dict(con.execute("SELECT cma, province FROM gold.dim_geography").fetchall())
        assert con.execute("SELECT calendar_year, quarter_of_year FROM gold.dim_quarter WHERE quarter = '2026-04'"
                           ).fetchall() == [(2026, 2)]
        assert con.execute("SELECT bedrooms FROM gold.dim_unit_type WHERE unit_type = 'House - 3 or more bedrooms'"
                           ).fetchall() == [(3,)]
    assert (geo["Ottawa"], geo["Gatineau"], geo["Halifax"]) == ("Ontario", "Quebec", "Nova Scotia")
    assert [c for c, p in geo.items() if p is None] == ["All census metropolitan areas"]


def test_app_reads_gold_table_when_configured(built, monkeypatch):
    monkeypatch.setenv("RENTINEL_DB_PATH", ":memory:")
    monkeypatch.setenv("RENTINEL_DUCKDB_PATH", str(built[1]))
    monkeypatch.setenv("RENTINEL_BASELINES_SOURCE", "duckdb")
    assert Orchestrator(Settings()).baselines.get("Ottawa", 2).asking_rent == 2360
    monkeypatch.setenv("RENTINEL_BASELINES_SOURCE", "typo")
    with pytest.raises(ValueError, match="RENTINEL_BASELINES_SOURCE"):
        Orchestrator(Settings())
