"""Official market baselines (asking rent by CMA and bedroom count)."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from rentinel.text import city_key


@dataclass(frozen=True)
class Baseline:
    cma: str
    bedrooms: int
    asking_rent: float
    period: str
    source: str


class BaselineTable:
    def __init__(self, rows: list[Baseline]):
        self._rows = {(city_key(r.cma), r.bedrooms): r for r in rows}

    @classmethod
    def from_csv(cls, path: str | Path) -> "BaselineTable":
        lines = [ln for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
        rows = [
            Baseline(r["cma"].strip(), int(r["bedrooms"]), float(r["asking_rent"]), r.get("period", ""), r.get("source", ""))
            for r in csv.DictReader(lines)
        ]
        return cls(rows)

    @classmethod
    def from_duckdb(cls, path: str | Path) -> "BaselineTable":
        """Latest quarter per city and bedroom count from the dbt gold table (needs the `pipeline` extra)."""
        import duckdb

        from rentinel.data.import_statcan import SOURCE
        with duckdb.connect(str(path), read_only=True) as con:
            rows = con.execute(
                """SELECT cma, bedrooms, asking_rent, quarter FROM gold.fct_rent_baseline
                   QUALIFY row_number() OVER (PARTITION BY cma, bedrooms ORDER BY quarter DESC) = 1"""
            ).fetchall()
        return cls([Baseline(cma, beds, rent, quarter, SOURCE) for cma, beds, rent, quarter in rows])

    @classmethod
    def load(cls, settings) -> "BaselineTable":
        if settings.baselines_source == "csv":
            return cls.from_csv(settings.baselines_csv)
        if settings.baselines_source == "duckdb":
            return cls.from_duckdb(settings.duckdb_path)
        raise ValueError(f"RENTINEL_BASELINES_SOURCE must be 'csv' or 'duckdb', not {settings.baselines_source!r}")

    @property
    def rows(self) -> list[Baseline]:
        return list(self._rows.values())

    def get(self, cma: str | None, bedrooms: int | None) -> Baseline | None:
        if cma is None or bedrooms is None:
            return None
        return self._rows.get((city_key(cma), min(bedrooms, 3)))  # 3 = "3 bedrooms or more"

    @property
    def as_of(self) -> str:
        periods = sorted({r.period for r in self._rows.values()})
        return periods[-1] if periods else "unknown"

    @property
    def is_sample(self) -> bool:
        return any(r.source == "sample" for r in self._rows.values())
