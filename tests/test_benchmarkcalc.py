"""BenchmarkCalculator on a made-up farm and a made-up benchmark (decision 30).

Written by Claude at Colm's request (28-29 Nov); walkthrough in sandbox/benchmark_walkthrough.ipynb.
Round numbers so the expected answers can be worked out by hand.
No database and no fixture file: the class must work from plain dicts.
"""

import pytest

from farmpypl.calculators import BenchmarkCalculator
from farmpypl.calculators.costcalc import CostLine
from farmpypl.calculators.incomecalc import IncomeLine
from farmpypl.common.constants import (
    BENCHMARK_MEASURES, COST_LINE_LABELS, COST_LINES, LU_NOTE, SYSTEM_MEASURES, UNIT_LABELS,
)
from farmpypl.farms import DairyFarm

# A made-up NFS average farm: 100 LU, 80 cows, 50 ha.
BENCHMARK = {
    "livestock_units": 100.0, "dairy_cows": 80.0, "uaa_ha": 50.0,
    "income_eur": 300_000.0, "costs_eur": 200_000.0, "net_income_eur": 100_000.0,
    "subsidies_eur": 20_000.0,
    "concentrates_eur": 40_000.0, "bulky_feed_eur": 10_000.0, "fertiliser_eur": 15_000.0,
    "diesel_eur": 5_000.0, "electricity_eur": 10_000.0, "labour_eur": 10_000.0,
    "contractor_eur": 15_000.0, "animal_health_eur": 15_000.0, "maintenance_eur": 5_000.0,
    "total_costs_eur": 180_000.0, "depreciation_eur": 25_000.0,
}

TERCILES = {
    "stocking_rate_cows_per_ha": {"top": 2.4, "middle": 2.0, "bottom": 1.8, "average": 2.1},
    "milk_l_per_ha":             {"top": 15_000.0, "middle": 11_000.0, "bottom": 8_000.0, "average": 11_000.0},
    "concentrate_kg_per_cow":    {"top": 1_500.0, "middle": 1_400.0, "bottom": 1_200.0, "average": 1_350.0},
}

LU = 50.0  # the made-up farm's livestock units, as HerdCalculator would give them


def made_up_farm() -> DairyFarm:
    """40 cows on 25 ha: half the NFS farm's cows and land."""
    return DairyFarm(farm_name="Test", farm_type="dairy", uaa_ha=25, grassland_ha=25, tillage_ha=0,
                     dairy_cows=40, yield_per_cow_l=6_000, concentrate_per_cow_kg=1_000)


# Two income lines and two cost lines are enough to test the arithmetic.
INCOME = [IncomeLine("milk", 240_000.0, "L", 100_000.0, "farmer"),
          IncomeLine("subsidies", None, "EUR", 10_000.0, "farmer")]
COSTS = [CostLine("fertiliser", 3_000.0, "kg N", 5_000.0, "farmer"),
         CostLine("labour", 1_250.0, "h", 5_000.0, "default")]


@pytest.fixture
def calc() -> BenchmarkCalculator:
    return BenchmarkCalculator(made_up_farm(), LU, COSTS, INCOME, BENCHMARK, TERCILES)


def by_unit(rows):
    """{unit: row}, so a test can pick out the EUR/LU row."""
    return {row.unit: row for row in rows}


def test_per_unit_gives_three_rows(calc):
    rows = calc.per_unit("x", 100_000.0, 100_000.0, "farmer", "test")
    assert [row.unit for row in rows] == ["EUR/cow", "EUR/LU", "EUR/ha"]


def test_each_side_divides_by_its_own_size(calc):
    # Same 100,000 EUR on both sides; the farm is half the NFS farm's size, so twice per unit.
    rows = by_unit(calc.per_unit("x", 100_000.0, 100_000.0, "farmer", "test"))
    assert rows["EUR/cow"].farm == 2_500 and rows["EUR/cow"].nfs_average == 1_250   # 40 vs 80 cows
    assert rows["EUR/ha"].farm == 4_000 and rows["EUR/ha"].nfs_average == 2_000     # 25 vs 50 ha


def test_net_income_per_lu(calc):
    # Farm: (110,000 - 10,000) / 50 LU = 2,000 EUR/LU. NFS: 100,000 / 100 LU = 1,000 EUR/LU.
    row = by_unit(calc.net_income())["EUR/LU"]
    assert row.farm == pytest.approx(2_000)
    assert row.nfs_average == pytest.approx(1_000)
    assert row.gap == pytest.approx(1_000)
    assert row.band == "above average"


def test_net_income_source_is_mixed(calc):
    # One default cost line (labour) among farmer lines -> "mixed", still compared.
    row = calc.net_income()[0]
    assert row.farm_source == "mixed"
    assert row.band != "no like-for-like"


def test_bottom_line_measures(calc):
    rows = calc.bottom_line()
    assert [row.measure for row in rows[::3]] == ["income", "subsidies", "costs"]
    lu = {row.measure: row for row in rows if row.unit == "EUR/LU"}
    assert lu["income"].farm == pytest.approx(2_200)      # 110,000 / 50
    assert lu["subsidies"].farm == pytest.approx(200)     # 10,000 / 50
    assert lu["costs"].nfs_average == pytest.approx(2_000)  # 200,000 / 100


def test_a_default_figure_is_never_compared(calc):
    row = calc.per_unit("x", 5_000.0, 10_000.0, "default", "test")[0]
    assert row.band == "no like-for-like" and row.gap is None


def test_band_without_thirds():
    assert BenchmarkCalculator.band(2.0, None, 1.0) == "above average"
    assert BenchmarkCalculator.band(0.5, None, 1.0) == "below average"
    assert BenchmarkCalculator.band(None, None, 1.0) == "no like-for-like"
    assert BenchmarkCalculator.band(100.5, None, 100.0) == "about average"   # within 1%


def test_rows_has_every_group(calc):
    # 4 bottom-line measures x 3 units + 2 cost lines x 3 units + 3 thirds measures
    assert len(calc.rows()) == 4 * 3 + 2 * 3 + 3


# --- cost lines ------------------------------------------------------------------------

def test_default_cost_line_is_no_like_for_like(calc):
    labour = [row for row in calc.cost_lines() if row.measure == "labour"]
    assert len(labour) == 3
    assert all(row.band == "no like-for-like" and row.gap is None for row in labour)


def test_farmer_cost_line_is_compared(calc):
    # Fertiliser: farm 5,000 / 50 LU = 100; NFS 15,000 / 100 LU = 150.
    row = by_unit([r for r in calc.cost_lines() if r.measure == "fertiliser"])["EUR/LU"]
    assert row.farm == pytest.approx(100) and row.nfs_average == pytest.approx(150)
    assert row.band == "below average"


def test_nfs_cost_feed_and_other(calc):
    assert calc.nfs_cost("feed") == 50_000           # concentrates 40,000 + bulky 10,000
    # other = total 180,000 - depreciation 25,000 - the named lines 125,000
    assert calc.nfs_cost("other") == 30_000


def test_nfs_cost_lines_add_up_to_costs_without_depreciation(calc):
    lines = ("feed", "fertiliser", "diesel", "electricity", "labour",
             "contractor", "animal_health", "maintenance", "other")
    assert sum(calc.nfs_cost(line) for line in lines) == 180_000 - 25_000


# --- thirds -------------------------------------------------------------------------------

def test_tercile_measures(calc):
    rows = {row.measure: row for row in calc.tercile_measures()}
    # Farm: 40 cows / 25 ha = 1.6 cows/ha, below the bottom third's 1.8.
    assert rows["stocking_rate"].farm == pytest.approx(1.6)
    assert rows["stocking_rate"].band == "below all three thirds"
    # 240,000 L / 25 ha = 9,600 L/ha: nearer the middle third (11,000) than the bottom (8,000).
    assert rows["milk"].band == "like the middle third"
    assert rows["milk"].top == 15_000 and rows["milk"].nfs_average == 11_000


def test_no_terciles_gives_no_tercile_rows():
    calc = BenchmarkCalculator(made_up_farm(), LU, COSTS, INCOME, BENCHMARK, None)
    assert calc.tercile_measures() == []


def test_missing_concentrate_is_not_compared():
    farm = made_up_farm()
    farm = type(farm)(**{**farm.__dict__, "concentrate_per_cow_kg": None})
    calc = BenchmarkCalculator(farm, LU, COSTS, INCOME, BENCHMARK, TERCILES)
    row = {r.measure: r for r in calc.tercile_measures()}["concentrate"]
    assert row.farm is None and row.band == "no like-for-like" and row.farm_source == "missing"


def test_band_with_thirds():
    thirds = {"top": 1_500.0, "middle": 1_400.0, "bottom": 1_200.0}
    assert BenchmarkCalculator.band(1_480.0, thirds, 1_350.0) == "like the top third"
    assert BenchmarkCalculator.band(1_250.0, thirds, 1_350.0) == "like the bottom third"
    assert BenchmarkCalculator.band(1_600.0, thirds, 1_350.0) == "above all three thirds"


def test_every_row_has_a_label(calc):
    # The labels in common/constants.py (Colm, 12 Dec) must cover whatever rows() returns.
    labelled = set(BENCHMARK_MEASURES) | set(COST_LINE_LABELS) | set(SYSTEM_MEASURES)
    for row in calc.rows():
        assert row.measure in labelled, row.measure
    assert set(COST_LINE_LABELS) == set(COST_LINES)
    assert {r.unit for r in calc.rows() if r.measure in BENCHMARK_MEASURES} == set(UNIT_LABELS)
    assert LU_NOTE in UNIT_LABELS["EUR/LU"][1]
