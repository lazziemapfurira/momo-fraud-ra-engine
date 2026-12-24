"""Investigator queue: review open fraud alerts, read the reasons, confirm or clear each one.

Run:  streamlit run dashboards/streamlit/app.py
Needs PostgreSQL with fraud.decisions filled (python -m momo_fraud.streaming.replay) and the
dbt marts built (invoke dbt). Every decision an analyst makes is written to fraud.labels,
which is the feedback the next model is trained on.
"""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st
from sqlalchemy import text

from momo_fraud.db import get_engine

st.set_page_config(page_title="MoMo fraud queue", layout="wide")
engine = get_engine()


@st.cache_data(ttl=30)
def load_daily() -> pd.DataFrame:
    return pd.read_sql("select * from marts.mart_alerts_daily order by event_date", engine)


def load_queue(decision_filter: list[str], limit: int) -> pd.DataFrame:
    q = text(
        """
        select d.txn_id, t.event_ts, t.account_id, t.province, t.txn_type, t.channel,
               t.counterparty_id, t.currency, t.amount, t.amount_usd, d.score, d.decision,
               d.reasons
        from fraud.decisions d
        join marts.fct_transactions t using (txn_id)
        left join fraud.labels l using (txn_id)
        where d.decision = any(:decisions) and l.txn_id is null
        order by d.decision = 'block' desc, d.score desc
        limit :limit
        """
    )
    with engine.connect() as conn:
        return pd.read_sql(q, conn, params={"decisions": decision_filter, "limit": limit})


def save_label(txn_id: int, outcome: str, analyst: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "insert into fraud.labels (txn_id, outcome, analyst) values (:t, :o, :a) "
                "on conflict (txn_id) do update set outcome = excluded.outcome, "
                "analyst = excluded.analyst, labelled_at = now()"
            ),
            {"t": txn_id, "o": outcome, "a": analyst},
        )


st.title("Mobile-money fraud: investigator queue")

daily = load_daily()
if not daily.empty:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Alerts (7 days)", int(daily["blocked"].sum() + daily["reviewed"].sum()))
    c2.metric("Fraud caught", int(daily["fraud_caught"].sum()))
    c3.metric("Fraud value caught", f"US${daily['fraud_value_caught_usd'].sum():,.0f}")
    alerts = daily["fraud_caught"].sum() + daily["false_alarms"].sum()
    c4.metric("Alert precision", f"{daily['fraud_caught'].sum() / max(alerts, 1):.0%}")
    st.line_chart(daily.set_index("event_date")[["fraud_caught", "false_alarms", "fraud_missed"]])

with st.sidebar:
    analyst = st.text_input("Analyst name", value="analyst1")
    decisions = st.multiselect("Show", ["block", "review"], default=["block", "review"])
    limit = st.slider("Alerts to load", 10, 300, 300)

queue = load_queue(decisions or ["block", "review"], limit)
st.subheader(f"Open alerts ({len(queue)})")
if queue.empty:
    st.success("Queue is empty.")

for row in queue.itertuples(index=False):
    info = row.reasons if isinstance(row.reasons, dict) else json.loads(row.reasons)
    reasons = info.get("reasons", info) if isinstance(info, dict) else info
    rules = info.get("rules", []) if isinstance(info, dict) else []
    label = (f"{row.decision.upper()} | score {row.score:.3f} | {row.txn_type} "
             f"{row.currency} {row.amount:,.2f} (US${row.amount_usd:,.2f}) | {row.event_ts}")
    with st.expander(label):
        left, right = st.columns([2, 1])
        with left:
            st.write(f"**Account** {row.account_id} ({row.province}) via {row.channel}"
                     f" to **{row.counterparty_id}**")
            st.write("**Why it was flagged**")
            for r in reasons or []:
                st.write(f"- {r['reason']} (impact {r['impact']:+.2f})")
            if rules:
                st.caption("Rules hit: " + ", ".join(rules))
        with right:
            if st.button("Confirm fraud", key=f"f{row.txn_id}"):
                save_label(row.txn_id, "confirmed_fraud", analyst)
                st.rerun()
            if st.button("Clear (legitimate)", key=f"c{row.txn_id}"):
                save_label(row.txn_id, "cleared", analyst)
                st.rerun()
