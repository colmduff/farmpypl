"""Read-only access to the bundled NFS benchmarks (nfs.db)."""

import sqlite3

from farmpypl.common.constants import (NFS_BENCHMARK_ITEMS, NFS_SOURCE, NFS_SYSTEM, NFS_TERCILE_BANDS,
                                      NFS_TERCILE_ITEMS, NFS_TERCILE_SOURCE, NFS_YEAR)
from farmpypl.db.connect import sql


def nfs_value(con: sqlite3.Connection, category: str, section: str, line_item: str) -> float:
    """One NFS figure for one system, read by its label."""
    params = {"source": NFS_SOURCE, "category": category, "year": NFS_YEAR, "section": section, "line_item": line_item}
    rows = con.execute(sql("nfs_line_item.sql"), params).fetchall()
    if len(rows) != 1:
        raise LookupError(f"expected 1 NFS row for {category}/{section}/{line_item}, got {len(rows)}")
    return rows[0]["value"]


def load_benchmark(con: sqlite3.Connection, farm_type: str) -> dict[str, float]:
    """The average NFS farm of this type: costs, income, bottom line, land, LU, cows, labour units."""
    category = NFS_SYSTEM[farm_type]
    return {
        name: sum(nfs_value(con, category, section, item) for section, item in items)
        for name, items in NFS_BENCHMARK_ITEMS.items()
    }


def load_terciles(con: sqlite3.Connection) -> dict[str, dict[str, float]]:
    """The Dairy Factsheet thirds: {measure: {"top": .., "middle": .., "bottom": .., "average": ..}}."""
    terciles = {}
    for name, (line_item, unit) in NFS_TERCILE_ITEMS.items():
        params = {"source": NFS_TERCILE_SOURCE, "line_item": line_item, "unit": unit}
        rows = con.execute(sql("nfs_tercile.sql"), params).fetchall()
        if len(rows) != len(NFS_TERCILE_BANDS):
            raise LookupError(f"expected {len(NFS_TERCILE_BANDS)} tercile rows for {line_item} ({unit}), got {len(rows)}")
        terciles[name] = {NFS_TERCILE_BANDS[row["band"]]: row["value"] for row in rows}
    return terciles
