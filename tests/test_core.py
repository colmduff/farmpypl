"""FarmManager.from_csv: the stale-price warning (Workbook E). Made-up farm, no fixture."""

import pytest

from farmpypl import FarmManager

HEADER = "farm_name,farm_type,uaa_ha,grassland_ha,tillage_ha,dairy_cows,yield_per_cow_l\n"
ROW = "Test Farm,dairy,50,50,0,40,6000\n"


@pytest.fixture
def csv_path(tmp_path):
    path = tmp_path / "farm.csv"
    path.write_text(HEADER + ROW)
    return path


def test_from_csv_warns_when_prices_are_stale(csv_path, monkeypatch):
    # the real answer depends on today's date, so patch it
    monkeypatch.setattr("farmpypl.core.stale_prices", lambda info: ["diesel"])
    with pytest.warns(UserWarning, match="diesel"):
        FarmManager.from_csv(csv_path)


def test_from_csv_is_quiet_when_prices_are_fresh(csv_path, monkeypatch, recwarn):
    monkeypatch.setattr("farmpypl.core.stale_prices", lambda info: [])
    FarmManager.from_csv(csv_path)
    assert not [w for w in recwarn if "prices fetched" in str(w.message)]


def test_benchmark_has_one_row_per_measure_and_unit(csv_path, monkeypatch):
    monkeypatch.setattr("farmpypl.core.stale_prices", lambda info: [])
    table = FarmManager.from_csv(csv_path).benchmark()
    assert set(table["unit"]) == {"EUR/cow", "EUR/LU", "EUR/ha", "cows/ha", "L/ha", "kg/cow"}
    assert set(table["measure"]) >= {"net_income", "income", "subsidies", "costs",
                                     "feed", "other", "stocking_rate", "milk", "concentrate"}
    assert (table["farm_name"] == "Test Farm").all()
    # 40 cows on 50 ha = 0.8 cows/ha: must survive rounding
    stocking = table[table["measure"] == "stocking_rate"]["farm"].iloc[0]
    assert stocking == 0.8


def test_report_tables_in_reading_order(csv_path, monkeypatch):
    monkeypatch.setattr("farmpypl.core.stale_prices", lambda info: [])
    report = FarmManager.from_csv(csv_path).report()
    assert list(report) == ["summary", "benchmark", "costs", "income", "herd", "prices"]


def test_report_summary_agrees_with_the_lines_and_the_benchmark(csv_path, monkeypatch):
    monkeypatch.setattr("farmpypl.core.stale_prices", lambda info: [])
    report = FarmManager.from_csv(csv_path).report()
    row = report["summary"].iloc[0]
    assert row["income_eur"] == report["income"]["eur"].sum()
    assert row["costs_eur"] == report["costs"]["eur"].sum()
    assert row["net_income_eur"] == row["income_eur"] - row["costs_eur"]
    # the benchmark's net income per cow, times 40 cows, is the same figure (to rounding)
    bench = report["benchmark"]
    per_cow = bench[(bench["measure"] == "net_income") & (bench["unit"] == "EUR/cow")]["farm"].iloc[0]
    assert per_cow * 40 == pytest.approx(row["net_income_eur"], abs=40)
    # only cows and yield given: milk (litres x price) is the farmer's, the rest NFS estimates
    assert (row["income_source"], row["costs_source"]) == ("mixed", "default")


def test_readable_names_and_better_flag():
    import pandas as pd
    bench = pd.DataFrame([
        # measure, gap, band -> expected better
        {"farm_name": "F", "measure": "net_income", "gap": 50.0, "band": "above average"},
        {"farm_name": "F", "measure": "costs", "gap": 50.0, "band": "above average"},
        {"farm_name": "F", "measure": "feed", "gap": -10.0, "band": "below average"},
        {"farm_name": "F", "measure": "subsidies", "gap": 99.0, "band": "above average"},
        {"farm_name": "F", "measure": "income", "gap": 0.5, "band": "about average"},
        {"farm_name": "F", "measure": "labour", "gap": None, "band": "no like-for-like"},
        {"farm_name": "F", "measure": "stocking_rate", "gap": None, "band": "like the top third"},
    ])
    out = FarmManager._readable(bench)
    assert list(out["better"]) == [True, False, True, None, None, None, None]
    assert list(out["name"])[:3] == ["Net income", "Running costs", "Feed"]
