# Power BI guide: three dashboard pages

Power BI Desktop runs only on Windows, so this part is yours to build. All the data is
prepared: the dbt marts are designed so each page needs almost no transformation.

## 1. Get the data in (pick one)

**Option A: live from PostgreSQL** (needs the database running)
1. Home > Get data > PostgreSQL database.
2. Server `localhost:5433`, database `momo`, Import mode.
3. Username `momo`, password from your `.env`.
4. Select from schema `marts`: `mart_daily_kpis`, `mart_alerts_daily`, `mart_alerts`,
   `mart_ra_summary`, `mart_ra_fee_patterns`, `mart_ra_ledger_breaks`, `dim_agent`.

**Option B: from CSV files** (no database needed on the laptop)
1. On any machine with the database: `python -m momo_fraud.reports.export_bi`
   (writes `data/bi/*.csv`).
2. In Power BI: Get data > Text/CSV, one file per table.

## 2. Model

- Create a **Date** table: Modeling > New table:
  `Date = CALENDAR(DATE(2026,10,1), DATE(2026,10,31))`, mark it as a date table.
- Relationships (one-to-many, Date on the one side):
  `Date[Date]` to `mart_daily_kpis[event_date]`, `mart_alerts_daily[event_date]`,
  `mart_alerts[event_date]`.
- Format `*_usd` columns as currency (US$), `alert_precision` and `fraud_capture_rate` as %.

## 3. Measures (Modeling > New measure)

```DAX
Transactions = SUM(mart_daily_kpis[txn_count])
Value USD = SUM(mart_daily_kpis[value_usd])
Fee Revenue USD = SUM(mart_daily_kpis[fee_revenue_usd])
Fraud Value USD = SUM(mart_daily_kpis[fraud_value_usd])
Fraud Rate = DIVIDE(SUM(mart_daily_kpis[fraud_count]), [Transactions])

Alerts = SUM(mart_alerts_daily[blocked]) + SUM(mart_alerts_daily[reviewed])
Fraud Caught = SUM(mart_alerts_daily[fraud_caught])
Fraud Missed = SUM(mart_alerts_daily[fraud_missed])
Alert Precision = DIVIDE([Fraud Caught], [Alerts])
Capture Rate = DIVIDE([Fraud Caught], [Fraud Caught] + [Fraud Missed])
Value Protected USD = SUM(mart_alerts_daily[fraud_value_caught_usd])

RA Leakage USD = CALCULATE(SUM(mart_ra_summary[value_usd]), mart_ra_summary[area] = "fee")
RA Ledger Exposure USD = CALCULATE(SUM(mart_ra_summary[value_usd]), mart_ra_summary[area] = "ledger")
```

## 4. Pages

**Page 1: Executive overview**
- Cards: Transactions, Value USD, Fee Revenue USD, Fraud Value USD, Value Protected USD.
- Line chart: Value USD by day; stacked column: Transactions by `txn_type`.
- Slicer: `currency` (USD / ZiG).

**Page 2: Fraud operations**
- Cards: Alerts, Alert Precision, Capture Rate, Fraud Missed.
- Clustered column by day: Fraud Caught vs `false_alarms` vs Fraud Missed.
- Table from `mart_alerts`: event_ts, account_id, province, txn_type, amount_usd, score,
  decision, case_status (conditional formatting on score).
- Bar: alerts by `province` (this is where the fairness question from the model card shows up).

**Page 3: Revenue assurance**
- Cards: RA Leakage USD, RA Ledger Exposure USD.
- Table from `mart_ra_fee_patterns`: txn_type, currency, channel, band, first_seen,
  last_seen, txns_affected, leakage_usd. This table tells the story: two root causes.
- Bar: `mart_ra_summary` value_usd by issue.

## 5. Save and show

- Save as `dashboards/powerbi/momo_fraud_ra.pbix` (under 10 MB keeps Git happy).
- Export each page: File > Export > PDF, and add screenshots to `dashboards/powerbi/` and
  the README.
