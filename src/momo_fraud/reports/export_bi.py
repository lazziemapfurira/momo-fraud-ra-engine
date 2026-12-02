"""Export the dashboard marts to CSV so Power BI can be built without a database connection.

Usage:  python -m momo_fraud.reports.export_bi        -> data/bi/*.csv
"""

from __future__ import annotations

from pathlib import Path

from momo_fraud.db import read_sql

TABLES = [
    "mart_daily_kpis",
    "mart_alerts_daily",
    "mart_alerts",
    "mart_ra_summary",
    "mart_ra_fee_patterns",
    "mart_ra_ledger_breaks",
    "dim_agent",
]


def main() -> None:
    out = Path("data/bi")
    out.mkdir(parents=True, exist_ok=True)
    for t in TABLES:
        df = read_sql(f"select * from marts.{t}")
        df.to_csv(out / f"{t}.csv", index=False)
        print(f"{t:24s} {len(df):>8,} rows -> {out / (t + '.csv')}")


if __name__ == "__main__":
    main()
