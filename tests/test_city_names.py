import pytest

from rentinel.config import PACKAGE_DIR
from rentinel.data.baselines import BaselineTable
from rentinel.models import Listing
from rentinel.orchestrator import Orchestrator
from rentinel.store import Store
from rentinel.text import city_key

REAL = BaselineTable.from_csv(PACKAGE_DIR / "data" / "rent_baselines.csv")


def test_spelling_variants_find_the_same_baseline():
    for typed, official in [("Montreal", "Montréal"), ("MONTRÉAL", "Montréal"), ("Montre\u0301al", "Montréal"),
                            ("Quebec", "Québec"), ("Quebec City", "Québec"), ("Trois Rivieres", "Trois-Rivières"),
                            ("St Catharines", "St. Catharines"), ("St. John\u2019s", "St. John's")]:
        found = REAL.get(typed, 1)
        assert found is not None and found.cma == official, typed


def test_different_cities_stay_different():
    names = {b.cma for b in REAL.rows}
    assert len({city_key(n) for n in names}) == len(names)
    assert REAL.get("Saint John", 1).cma == "Saint John"  # New Brunswick, not St. John's


def test_store_comparables_ignore_accents():
    store = Store()
    store.add_observation("a", "Montréal", 2, 1800, None)
    assert store.comparables("Montreal", 2, "other") == [1800]


@pytest.mark.parametrize("text, contradiction", [("Apartment in Montreal, near the metro.", False),
                                                 ("Apartment in Toronto, near the subway.", True)])
def test_accent_is_not_a_city_contradiction(text, contradiction):
    v = Orchestrator(store=Store()).check_sync(
        Listing(title="2 bedroom", description=text, price=1800, bedrooms=2, cma="Montréal"), register=False)
    assert (next(s for s in v.signals if s.agent == "consistency").risk > 0) is contradiction
