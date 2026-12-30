"""Pin tests to the sample baselines so results don't depend on the latest StatCan quarter."""
import os
from pathlib import Path

os.environ["RENTINEL_BASELINES_SOURCE"] = "csv"
os.environ.setdefault(
    "RENTINEL_BASELINES_CSV",
    str(Path(__file__).parent.parent / "src" / "rentinel" / "data" / "rent_baselines.sample.csv"),
)
