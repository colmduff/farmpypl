"""The benchmark loaders against the bundled nfs.db (decision 30, data side).

Values are the published Teagasc figures, so a failure means the snapshot or a
label changed, not the arithmetic.
"""

from contextlib import closing

import pytest

from farmpypl.common.constants import NFS_SYSTEM, NFS_TERCILE_ITEMS
from farmpypl.db import connect, load_benchmark, load_terciles
from farmpypl.db.benchmarks import nfs_value
from farmpypl.db.connect import sql


@pytest.fixture(scope="module")
def con():
    with closing(connect("nfs.db")) as con:
        yield con


# --- NFS 2025 average (8A-8D) ------------------------------------------------

def test_bottom_line_for_dairy(con):
    nfs = load_benchmark(con, "dairy")
    assert nfs["gross_output_eur"] == 407372
    assert nfs["net_income_eur"] == 179995
    assert nfs["dairy_cows"] == 97.2


def test_net_income_is_income_minus_costs(con):
    # Why these three 8A rows: income and costs rebuild NFS's own net income exactly.
    nfs = load_benchmark(con, "dairy")
    assert nfs["income_eur"] - nfs["costs_eur"] == nfs["net_income_eur"]


@pytest.mark.parametrize("farm_type", list(NFS_SYSTEM))
def test_every_farm_type_loads(farm_type, con):
    # load_benchmark runs for every farm type in the CSV, so every new label must exist for all.
    assert load_benchmark(con, farm_type)["livestock_units"] > 0


def test_wrong_source_finds_nothing(con):
    params = {"source": "NFS2099", "category": "Dairying", "year": 2025,
              "section": "Overall Results (€)", "line_item": "Cash Income (Approx)"}
    assert con.execute(sql("nfs_line_item.sql"), params).fetchall() == []


def test_nfs_value_raises_on_a_wrong_label(con):
    with pytest.raises(LookupError):
        nfs_value(con, "Dairying", "Overall Results (€)", "Cash Income")


# --- Dairy Factsheet 2024 thirds (T4) ----------------------------------------

def test_terciles_have_four_bands_per_measure(con):
    terciles = load_terciles(con)
    assert set(terciles) == set(NFS_TERCILE_ITEMS)
    for bands in terciles.values():
        assert set(bands) == {"top", "middle", "bottom", "average"}


def test_tercile_values(con):
    terciles = load_terciles(con)
    assert terciles["stocking_rate_cows_per_ha"] == {"top": 2.41, "middle": 2.04, "bottom": 1.75, "average": 2.07}
    assert terciles["milk_l_per_ha"]["top"] == 14728
    assert terciles["concentrate_kg_per_cow"]["average"] == 1358


def test_concentrates_need_the_unit(con):
    # The label alone matches both kg per cow and kg per litre: 8 rows, not 4.
    rows = con.execute("SELECT value FROM observations WHERE source_id = 'NFS2024D' "
                       "AND line_item = 'Concentrates fed'").fetchall()
    assert len(rows) == 8
    assert load_terciles(con)["concentrate_kg_per_cow"]["top"] == 1464
