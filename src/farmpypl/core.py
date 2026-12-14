"""The route data takes through farmpypl: file in, DataFrame out.

This is the coordinator. It calls each layer in order and is the only
module that knows the whole route. Nothing below it imports it.
"""

import warnings
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from farmpypl.calculators import BenchmarkCalculator, CostCalculator, HerdCalculator, IncomeCalculator
from farmpypl.common.constants import (
    BENCHMARK_MEASURES, COST_LINE_LABELS, LU_COEFF, STALE_AFTER_DAYS, SYSTEM_MEASURES,
)
from farmpypl.db import connect, load_benchmark, load_prices, load_terciles, price_status, stale_prices
from farmpypl.farms import DairyFarm
from farmpypl.loaders import load_profiles

class FarmManager:
    """Class responsible for managing farm data."""

    def __init__(self, farms: list[DairyFarm],
                 benchmarks: dict[str, dict[str, float]],
                 prices: dict[str, float],
                 price_info: list[dict] | None = None,
                 terciles: dict[str, dict[str, float]] | None = None):
        self.farms = farms
        self.benchmarks = benchmarks
        self.prices = prices
        self.price_info = price_info or []
        self.terciles = terciles  # 2024 Dairy Factsheet thirds; dairy only

    @classmethod
    def from_csv(cls, path: str | Path) -> "FarmManager":
        """Read a farm profile CSV, then the NFS benchmarks and prices those farms need.

        Route: load_profiles (read + check) -> .to_farm() (checked -> trusted);
        nfs.db and prices.db are opened once, read-only, and closed straight after.
        prices.db is the refreshed user copy if there is one, else the bundled snapshot.
        """
        profiles = load_profiles(path)  
        farms =[profile.to_farm() for profile in profiles]

        with closing(connect("nfs.db")) as nfs:
            benchmarks = {t: load_benchmark(nfs, t) for t in {farm.farm_type for farm in farms}}
            terciles = load_terciles(nfs)
        with closing(connect("prices.db")) as con:
            prices = load_prices(con)
            price_info = price_status(con)

        if stale := stale_prices(price_info):
            warnings.warn(f"prices fetched over {STALE_AFTER_DAYS} days ago: {', '.join(stale)}. "
                          "Run farmpypl-refresh or farmpypl.refresh_prices() to update.",
                          stacklevel=2)

        return cls(farms=farms, benchmarks=benchmarks, prices=prices, price_info=price_info,
                   terciles=terciles)   

    def herd_summary(self) -> pd.DataFrame:
        """One row per farm: the headline herd figures.

        Columns: farm_name, dairy_cows, followers, livestock_units, stocking_rate, in_sr_band.
        """
        rows = []
        for farm in self.farms:
            herd = HerdCalculator(farm)
            rows.append({
                "farm_name": farm.farm_name,
                "dairy_cows": farm.dairy_cows,
                "followers": round(herd.followers(), 1),
                "livestock_units": round(herd.livestock_units(), 1),
                "stocking_rate": round(herd.stocking_rate(), 2),
                "in_sr_band": herd.in_sr_band(),
            })
        return pd.DataFrame(rows)

    def herd_cohorts(self) -> pd.DataFrame:
        """One row per farm and cohort: head and livestock units. Zeros are kept."""
        rows = []
        for farm in self.farms:
            herd = HerdCalculator(farm)
            for cohort, head in herd.herd.items():
                rows.append({
                    "farm_name": farm.farm_name,
                    "cohort": cohort,
                    "head": round(head, 1),
                    "lu": round(head * LU_COEFF[cohort], 1),
                })
        return pd.DataFrame(rows)

    def farm_summary(self) -> pd.DataFrame:
        """One summary row per farm held by this manager.

        Columns: every DairyFarm field, plus annual_yield_l.
        """

        rows = [{**asdict(farm), "annual_yield_l": farm.annual_yield_l} for farm in self.farms]
        return pd.DataFrame(rows)

    def costs(self) -> pd.DataFrame:
        """One row per farm and input line: volume, unit, euro, and where it came from.
        """
        rows = []

        for farm in self.farms:
            livestock_units = HerdCalculator(farm).livestock_units() 
            calc = CostCalculator(farm, livestock_units, self.benchmarks[farm.farm_type], self.prices)
            for line in calc.lines():
                rows.append({"farm_name": farm.farm_name, **asdict(line)})
        return pd.DataFrame(rows).round({"volume": 0, "eur": 0})

    def income(self) -> pd.DataFrame:
        """One row per farm and income line: volume, unit, euro, and where it came from."""
        rows = []
        for farm in self.farms:
            livestock_units = HerdCalculator(farm).livestock_units()
            calc = IncomeCalculator(farm, livestock_units, self.benchmarks[farm.farm_type], self.prices)
            for line in calc.lines():
                rows.append({"farm_name": farm.farm_name, **asdict(line)})
        return pd.DataFrame(rows).round({"volume": 0, "eur": 0})

    def benchmark(self) -> pd.DataFrame:
        """One row per farm, measure and unit: farm figure, NFS average, thirds, gap, band, sources, priced_at.

        Same loop as costs(): the cost and income lines it compares are the very
        ones costs() and income() report. Only dairy farms are given the thirds.
        """
        # Every farm-year is priced at the latest 12 months (Colm, 12 Dec: v0.1 benchmarks the
        # current year; a past year's euro figures are off until own-year prices come in v0.2).
        milk = next((p for p in self.price_info if p.get("price") == "milk"), None)
        priced_at = f"{milk['first_period']} to {milk['last_period']}" if milk else "latest prices"
        rows = []
        for farm in self.farms:
            livestock_units = HerdCalculator(farm).livestock_units()
            benchmark = self.benchmarks[farm.farm_type]
            costs = CostCalculator(farm, livestock_units, benchmark, self.prices).lines()
            income = IncomeCalculator(farm, livestock_units, benchmark, self.prices).lines()
            terciles = self.terciles if farm.farm_type == "dairy" else None
            calc = BenchmarkCalculator(farm, livestock_units, costs, income, benchmark, terciles)
            for row in calc.rows():
                rows.append({"farm_name": farm.farm_name, **asdict(row), "priced_at": priced_at})
        # 2 decimals, not 0: stocking rate is in cows/ha (e.g. 1.6), not euro.
        return pd.DataFrame(rows).round(2)

    def price_summary(self) -> pd.DataFrame:
        """One row per price the costs use: 12-month mean, window, fetch date, file."""
        return pd.DataFrame(self.price_info).round({"mean_12mo": 4})

    def report(self) -> dict[str, pd.DataFrame]:
        """Everything a farmer's one-page view needs, as named tables.

        Keys, in reading order:
          summary    one row per farm: income, costs, net income (EUR per year), and whose figures
          benchmark  benchmark() plus `name` (plain label) and `better` (True / False / None)
          costs      costs(): the nine cost lines
          income     income(): the four income lines
          herd       herd_summary()
          prices     price_summary(): the prices behind every euro figure

        Nothing new is calculated: each table comes from the method named above, so the
        report always agrees with them. `better` reads each measure's direction from
        common/constants.py: higher net income and income are better, lower costs are
        better (if output holds); direct payments and the farm-system measures are
        context, so None. A row not compared (an NFS estimate, gap None) is also None.
        """
        costs, income, bench = self.costs(), self.income(), self.benchmark()
        return {
            "summary": self._summary(costs, income),
            "benchmark": self._readable(bench),
            "costs": costs,
            "income": income,
            "herd": self.herd_summary(),
            "prices": self.price_summary(),
        }

    @staticmethod
    def _summary(costs: pd.DataFrame, income: pd.DataFrame) -> pd.DataFrame:
        """Whole-farm totals per farm, with "farmer", "default" or "mixed" for each."""
        def source(lines: pd.Series) -> str:
            found = set(lines)
            return found.pop() if len(found) == 1 else "mixed"

        totals = pd.DataFrame({
            "income_eur": income.groupby("farm_name")["eur"].sum(),
            "income_source": income.groupby("farm_name")["source"].agg(source),
            "costs_eur": costs.groupby("farm_name")["eur"].sum(),
            "costs_source": costs.groupby("farm_name")["source"].agg(source),
        })
        totals["net_income_eur"] = totals["income_eur"] - totals["costs_eur"]
        return totals.reset_index()

    @staticmethod
    def _readable(bench: pd.DataFrame) -> pd.DataFrame:
        """Add a plain name and a better/worse flag to each benchmark row."""
        names = {k: m["name"] for k, m in BENCHMARK_MEASURES.items()}
        names |= {k: label for k, (label, _) in COST_LINE_LABELS.items()}
        names |= {k: label for k, (label, _) in SYSTEM_MEASURES.items()}
        direction = {k: m["direction"] for k, m in BENCHMARK_MEASURES.items()}
        direction |= {k: -1 for k in COST_LINE_LABELS}          # lower cost is better

        def better(row) -> bool | None:
            sign = direction.get(row["measure"], 0)              # thirds measures: 0
            if sign == 0 or pd.isna(row["gap"]) or row["band"] == "about average":
                return None
            return bool(row["gap"] * sign > 0)

        out = bench.copy()
        out.insert(out.columns.get_loc("measure") + 1, "name", out["measure"].map(names))
        out["better"] = out.apply(better, axis=1).astype(object)
        return out
