"""One farm set against the Teagasc benchmarks (decision 30).

Written by Claude at Colm's request (iteration 1, 28 Nov; the rest, 29 Nov),
explained in sandbox/benchmark_walkthrough.ipynb.

The class compares; it never opens a database. It is handed:
  - this farm's cost and income lines (from CostCalculator / IncomeCalculator),
  - the NFS 2025 average farm (db.load_benchmark),
  - the 2024 Dairy Factsheet thirds (db.load_terciles), or None.

Rules it must respect (decision 30):
  - every euro measure is shown per cow, per LU and per ha (three rows);
  - a farm figure that is an NFS default is never compared with the NFS average:
    its band is "no like-for-like" (decision 29);
  - per litre only from the thirds; net income is before depreciation.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from farmpypl.calculators.costcalc import CostLine
from farmpypl.calculators.incomecalc import IncomeLine
from farmpypl.farms import DairyFarm

UNITS = ("cow", "LU", "ha")  # every euro measure is shown in each of these
ABOUT_AVERAGE = 0.01         # within 1% of the average counts as "about average"

# Cost lines whose NFS figure is one benchmark key. feed and other are built in nfs_cost().
COST_KEYS = {"fertiliser": "fertiliser_eur", "diesel": "diesel_eur",
             "electricity": "electricity_eur", "labour": "labour_eur",
             "contractor": "contractor_eur", "animal_health": "animal_health_eur",
             "maintenance": "maintenance_eur"}


@dataclass(frozen=True)
class BenchmarkRow:
    """One measure, in one unit, for one farm, next to the Teagasc figure."""

    measure: str             # e.g. "net_income", "feed", "stocking_rate"
    unit: str                # e.g. "EUR/LU", "EUR/cow", "EUR/ha", "cows/ha"
    farm: float | None       # this farm's figure, in that unit
    nfs_average: float       # the Teagasc average, in the same unit
    top: float | None        # the thirds, where the source has them (else None)
    middle: float | None
    bottom: float | None
    gap: float | None        # farm - nfs_average
    band: str                # see band(); "no like-for-like" for defaults
    farm_source: str         # "farmer", "default" or "mixed"
    benchmark_source: str    # e.g. "NFS2025 8A", "NFS2024D T4"


class BenchmarkCalculator:
    """One farm's measures against the NFS average and, for dairy, the thirds.

    Same shape as CostCalculator: one method per group of measures, each
    returning a list of BenchmarkRow, and rows() collecting them all.
    """

    def __init__(self, farm: DairyFarm, livestock_units: float,
                 costs: list[CostLine], income: list[IncomeLine],
                 benchmark: dict[str, float],
                 terciles: dict[str, dict[str, float]] | None = None):
        self.farm = farm
        self.lu = livestock_units
        self.costs = costs
        self.income = income
        self.benchmark = benchmark
        self.terciles = terciles
        # The divisors, one dict per side, keyed by unit: each side is divided by its OWN size.
        self.farm_per = {"cow": farm.dairy_cows, "LU": livestock_units, "ha": farm.uaa_ha}
        self.nfs_per = {"cow": benchmark["dairy_cows"], "LU": benchmark["livestock_units"],
                        "ha": benchmark["uaa_ha"]}

    @staticmethod
    def source_of(lines: Sequence[CostLine | IncomeLine]) -> str:
        """"farmer" if every line is the farmer's, "default" if none is, else "mixed"."""
        sources = {line.source for line in lines}
        if sources == {"farmer"}:
            return "farmer"
        if sources == {"default"}:
            return "default"
        return "mixed"

    def per_unit(self, measure: str, farm_eur: float | None, nfs_eur: float,
                 farm_source: str, benchmark_source: str) -> list[BenchmarkRow]:
        """Three rows for one euro measure: EUR/cow, EUR/LU and EUR/ha.

        farm_eur and nfs_eur are whole-farm euros; divide each by its own side's
        divisor. No thirds here (top/middle/bottom None). If farm_source is
        "default", band is "no like-for-like" and gap is None.
        """
        rows = []
        for unit in UNITS:
            nfs = nfs_eur / self.nfs_per[unit]
            farm = None if farm_eur is None else farm_eur / self.farm_per[unit]
            if farm is None or farm_source == "default":
                gap, band = None, "no like-for-like"
            else:
                gap, band = farm - nfs, self.band(farm, None, nfs)
            rows.append(BenchmarkRow(measure, f"EUR/{unit}", farm, nfs, None, None, None,
                                     gap, band, farm_source, benchmark_source))
        return rows

    def net_income(self) -> list[BenchmarkRow]:
        """Net income: sum of income lines - sum of cost lines (before depreciation).

        Start here: one measure end to end. NFS side: benchmark["net_income_eur"]
        ("NFS2025 8A"). farm_source: "farmer" if every line is the farmer's,
        "default" if none is, else "mixed".
        """
        farm_eur = sum(line.eur for line in self.income) - sum(line.eur for line in self.costs)
        return self.per_unit("net_income", farm_eur, self.benchmark["net_income_eur"],
                             self.source_of(self.income + self.costs), "NFS2025 8A")

    def bottom_line(self) -> list[BenchmarkRow]:
        """Income, subsidies and costs, each per unit.

        NFS side: benchmark["income_eur"], ["subsidies_eur"], ["costs_eur"] ("NFS2025 8A").
        Net income is its own method, above.
        """
        subsidies = [line for line in self.income if line.line == "subsidies"]
        # (measure, the farm lines it sums, the NFS key it is compared with)
        measures = [("income", self.income, "income_eur"),
                    ("subsidies", subsidies, "subsidies_eur"),
                    ("costs", self.costs, "costs_eur")]
        rows = []
        for measure, lines, key in measures:
            rows += self.per_unit(measure, sum(line.eur for line in lines), self.benchmark[key],
                                  self.source_of(lines), "NFS2025 8A")
        return rows

    def cost_lines(self) -> list[BenchmarkRow]:
        """One measure per cost line (the 9 in COST_LINES), each per unit.

        farm_source is the CostLine's own source; a "default" line is
        "no like-for-like" (it is the NFS figure scaled, so it would match itself).
        The NFS euro for each line comes from nfs_cost(). ("NFS2025 8D")
        """
        rows = []
        for line in self.costs:
            rows += self.per_unit(line.line, line.eur, self.nfs_cost(line.line),
                                  line.source, "NFS2025 8D")
        return rows

    def nfs_cost(self, line: str) -> float:
        """The NFS average farm's euro for one cost line, built as CostCalculator builds
        its defaults, so a default line matches the NFS figure exactly."""
        b = self.benchmark
        if line == "feed":
            return b["concentrates_eur"] + b["bulky_feed_eur"]
        if line == "other":
            named = sum(b[k] for k in COST_KEYS.values())
            return b["total_costs_eur"] - b["depreciation_eur"] - named \
                - b["concentrates_eur"] - b["bulky_feed_eur"]
        return b[COST_KEYS[line]]

    def tercile_measures(self) -> list[BenchmarkRow]:
        """Stocking rate (cows/ha), milk (L/ha) and concentrate (kg/cow) against the thirds.

        Returns [] when terciles is None (not a dairy farm). Keys are those of
        NFS_TERCILE_ITEMS; nfs_average is the "average" band. ("NFS2024D T4")
        Farm side: dairy_cows / uaa_ha, annual_yield_l / uaa_ha, concentrate_per_cow_kg
        (None if the farmer gave none: then farm is None and band "no like-for-like").
        Only measures with a farm formula below are compared: gross margin is loaded
        with the thirds but waits for a direct/overhead cost split.
        """
        if self.terciles is None:
            return []
        f = self.farm
        # key in NFS_TERCILE_ITEMS -> (measure, unit, this farm's figure or None)
        farm_side = {
            "stocking_rate_cows_per_ha": ("stocking_rate", "cows/ha", f.dairy_cows / f.uaa_ha),
            "milk_l_per_ha": ("milk", "L/ha", f.annual_yield_l / f.uaa_ha),
            "concentrate_kg_per_cow": ("concentrate", "kg/cow", f.concentrate_per_cow_kg),
        }
        rows = []
        for key, (measure, unit, farm) in farm_side.items():
            if key not in self.terciles:
                continue
            bands = self.terciles[key]
            average = bands["average"]
            rows.append(BenchmarkRow(
                measure, unit, farm, average, bands["top"], bands["middle"], bands["bottom"],
                None if farm is None else farm - average,
                self.band(farm, bands, average),
                "farmer" if farm is not None else "missing", "NFS2024D T4"))
        return rows

    @staticmethod
    def band(value: float | None, bands: dict[str, float] | None, nfs_average: float) -> str:
        """Where a farm figure falls.

        With no thirds: "above average", "below average", or "about average"
        when within ABOUT_AVERAGE (1%) of it.
        None (no farm figure) -> "no like-for-like".
        With thirds: "like the top third" (or middle, bottom), the third whose
        figure is nearest; outside their range, "below/above all three thirds".
        Teagasc ranks the thirds by net margin, not by this
        measure (top farms feed MORE concentrate than bottom ones), so the band
        says which farms this one resembles, never "higher is better".
        """
        if value is None:
            return "no like-for-like"
        if bands is not None:
            thirds = {t: bands[t] for t in ("top", "middle", "bottom")}
            if value < min(thirds.values()):
                return "below all three thirds"
            if value > max(thirds.values()):
                return "above all three thirds"
            nearest = min(thirds, key=lambda t: abs(value - thirds[t]))
            return f"like the {nearest} third"
        if abs(value - nfs_average) <= ABOUT_AVERAGE * abs(nfs_average):
            return "about average"
        return "above average" if value > nfs_average else "below average"

    def rows(self) -> list[BenchmarkRow]:
        """Every measure: net income, bottom line, cost lines, then the thirds."""
        return self.net_income() + self.bottom_line() + self.cost_lines() + self.tercile_measures()
