import csv
import io
import zipfile

import pytest

duckdb = pytest.importorskip("duckdb")
import httpx  # noqa: E402

from pipeline.ingest_statcan import download, load  # noqa: E402

HEADER = ["REF_DATE", "GEO", "Rental unit type", "Estimates", "VALUE", "STATUS"]
ROWS = [["2026-04", "Québec, CMA", "Apartment - 1 bedroom", "Average asking rent", "1200", "E"],
        ["2026-04", "Halifax, CMA", "Room", "Average asking rent", "0870", ""],
        ["2026-04", "Halifax, CMA", "Apartment - 2 bedrooms", "Average paid rent", "", ".."]]


def csv_text(header=HEADER, rows=ROWS) -> str:
    buf = io.StringIO()
    csv.writer(buf, quoting=csv.QUOTE_ALL).writerows([header, *rows])
    return buf.getvalue()


@pytest.fixture
def src(tmp_path):
    path = tmp_path / "46100092.csv"
    path.write_text(csv_text(), encoding="utf-8-sig")
    return path


def query(db, sql):
    with duckdb.connect(str(db), read_only=True) as con:
        return con.execute(sql).fetchall()


def test_load_is_idempotent_and_refreshes_load_time(src, tmp_path):
    db = tmp_path / "t.duckdb"
    assert load(src, db) == 3
    first = query(db, "SELECT max(epoch_us(_loaded_at)) FROM raw.statcan_rents")
    assert load(src, db) == 3
    assert query(db, "SELECT count(*) FROM raw.statcan_rents") == [(3,)]
    assert query(db, "SELECT max(epoch_us(_loaded_at)) FROM raw.statcan_rents") > first


def test_values_unchanged_with_load_metadata(src, tmp_path):
    db = tmp_path / "t.duckdb"
    load(src, db)
    cols = ", ".join(f"coalesce(\"{c}\", '')" for c in HEADER)
    assert sorted(query(db, f"SELECT {cols} FROM raw.statcan_rents")) == sorted(map(tuple, ROWS))
    assert query(db, "SELECT DISTINCT _source_file, _loaded_at IS NOT NULL FROM raw.statcan_rents") == [
        ("46100092.csv", True)]


@pytest.mark.parametrize("text", ["", csv_text(rows=[]), "a,b\n1,2\n"], ids=["empty", "header-only", "wrong-table"])
def test_bad_file_keeps_previous_load(src, tmp_path, text):
    db = tmp_path / "t.duckdb"
    load(src, db)
    bad = tmp_path / "bad.csv"
    bad.write_text(text, encoding="utf-8")
    with pytest.raises((ValueError, duckdb.Error)):
        load(bad, db)
    assert query(db, "SELECT count(*), min(_source_file) FROM raw.statcan_rents") == [(3, "46100092.csv")]


def test_download_extracts_only_the_data_file(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("46100092.csv", csv_text())
        z.writestr("46100092_MetaData.csv", "ignored")

    def handler(request):
        if "getFullTableDownloadCSV" in request.url.path:
            return httpx.Response(200, json={"status": "SUCCESS", "object": "https://example.test/t.zip"})
        return httpx.Response(200, content=buf.getvalue())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        path = download(tmp_path / "dl", client)
    assert [p.name for p in path.parent.iterdir()] == ["46100092.csv"]
    assert load(path, tmp_path / "t.duckdb") == 3


def test_download_fails_when_statcan_reports_an_error(tmp_path):
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"status": "FAILED", "object": "down"}))
    with httpx.Client(transport=transport) as client, pytest.raises(RuntimeError):
        download(tmp_path / "dl", client)
