"""The online demo: try a transaction, work the alert queue, see results and revenue leaks.

streamlit run demo/app.py

It uses the engine's real scorer (momo_fraud.scoring) and the model in models/latest.
Everything shown is simulated data. Nothing typed here is stored on a server.
"""

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from momo_fraud.features.engine import AccountInfo, Txn  # noqa: E402
from momo_fraud.scoring import MODEL_DIR, Scorer  # noqa: E402

DATA = Path(__file__).parent / "data"
TODAY = date(2026, 10, 28)
RATE = 26.8  # ZiG per US dollar, for the demo

EXAMPLES = {
    "Normal: sending money to family": {},
    "Fraud: SIM swapped, account emptied at 2am": dict(
        amount=180.0, balance=200.0, hour=2, swapped=True, swap_hours=3, phone="New phone",
        receiver="Someone new", receiver_age=12, receiver_ring=6,
    ),
    "Fraud: tricked into paying a scammer": dict(
        amount=150.0, balance=170.0, receiver="Someone new", receiver_age=20, receiver_ring=8,
    ),
    "Fraud: stolen money being cashed out": dict(
        kind="CASH_OUT", amount=145.0, balance=155.0, sender_age=30, received=150.0,
        phone="Phone shared by several accounts",
    ),
}  # fmt: skip
DEFAULTS = dict(
    kind="TRANSFER", currency="USD", amount=20.0, balance=90.0, hour=13, swapped=False,
    swap_hours=3, phone="Usual phone", sender_age=1500, received=0.0,
    receiver="Someone they often pay", receiver_age=1400, receiver_ring=1,
)  # fmt: skip


@st.cache_data
def load(name):
    return pd.read_csv(DATA / name)


def use_example():
    for key, value in (DEFAULTS | EXAMPLES[st.session_state["example"]]).items():
        st.session_state[key] = value


def score_transaction(s):
    """Give the engine a short past for this customer, then score the new transaction."""
    now = datetime(TODAY.year, TODAY.month, TODAY.day, s["hour"], 30)
    unit = 1.0 if s["currency"] == "USD" else RATE
    receiver = "C_FRIEND" if s["receiver"] == "Someone they often pay" else "C_NEW"
    people = {
        "C_SENDER": AccountInfo("sender", TODAY - timedelta(days=s["sender_age"]), 2),
        receiver: AccountInfo("receiver", TODAY - timedelta(days=s["receiver_age"]), 1),
        "C_OTHER": AccountInfo("other", date(2023, 1, 1), 2),
    }
    shared = 5 if s["phone"] == "Phone shared by several accounts" else 1
    links = [
        ("C_SENDER", shared, 1, 1),
        (receiver, s["receiver_ring"], 6 if s["receiver_ring"] > 1 else 1, 1),
    ]
    columns = ["account_id", "device_ring_size", "in_degree", "out_degree"]
    graph = pd.DataFrame(links, columns=columns)
    graph["snapshot_date"] = TODAY
    scorer = Scorer(people, {TODAY - timedelta(days=d): RATE for d in range(10)}, graph)

    def past(ago, sender, kind, to, usd, device):
        scorer.warm(Txn(0, now - ago, sender, kind, to, "USD", usd, "USSD", device, 100.0))

    for day in range(8, 0, -2):
        past(timedelta(days=day), "C_SENDER", "TRANSFER", "C_FRIEND", 12.0, "USUAL")
    device = {"Usual phone": "USUAL", "New phone": "NEW"}.get(s["phone"], "SHARED")
    if device == "SHARED":
        for n in range(4):
            past(timedelta(days=1, hours=n), f"C_RING{n}", "TRANSFER", "C_OTHER", 5.0, device)
    if s["received"] > 0:
        past(timedelta(hours=1), "C_OTHER", "TRANSFER", "C_SENDER", s["received"], "D_OTHER")
    if s["swapped"]:
        scorer.observe_sim_swap("sender", now - timedelta(hours=s["swap_hours"]))

    cash_out = s["kind"] == "CASH_OUT"
    to = {"CASH_OUT": "A0001", "PAYMENT": "M0001"}.get(s["kind"], receiver)
    return scorer.score(
        Txn(1, now, "C_SENDER", s["kind"], to, s["currency"], s["amount"] * unit,
            "AGENT" if cash_out else "USSD", device, s["balance"] * unit)
    )  # fmt: skip


def try_it():
    if "kind" not in st.session_state:
        for key, value in DEFAULTS.items():
            st.session_state[key] = value
    st.selectbox("Start from an example", EXAMPLES, key="example", on_change=use_example)
    left, middle, right = st.columns(3)
    with left:
        st.markdown("**The transaction**")
        kinds = {"TRANSFER": "Send money", "CASH_OUT": "Cash out", "PAYMENT": "Pay a shop"}
        st.selectbox("Type", kinds, format_func=kinds.get, key="kind")
        st.selectbox("Wallet", ["USD", "ZiG"], key="currency", help="Amounts stay in US dollars.")
        st.number_input("Amount (US$)", 1.0, 5000.0, step=5.0, key="amount")
        st.number_input("Balance before (US$)", 1.0, 5000.0, step=5.0, key="balance")
        st.slider("Hour of day", 0, 23, key="hour")
    with middle:
        st.markdown("**The sender**")
        st.slider("Account age (days)", 1, 3000, key="sender_age")
        phones = ["Usual phone", "New phone", "Phone shared by several accounts"]
        st.selectbox("Phone used", phones, key="phone")
        st.number_input("Money received 1 hour ago (US$)", 0.0, 5000.0, step=5.0, key="received")
        st.checkbox("SIM card swapped recently", key="swapped")
        st.slider("Hours since the swap", 1, 72, key="swap_hours",
                  disabled=not st.session_state["swapped"])  # fmt: skip
    with right:
        st.markdown("**The receiver**")
        off = st.session_state["kind"] != "TRANSFER"
        st.selectbox("Who is it?", ["Someone they often pay", "Someone new"], key="receiver",
                     disabled=off)  # fmt: skip
        st.slider("Receiver's account age (days)", 1, 3000, key="receiver_age", disabled=off)
        st.slider("Accounts linked by shared phones", 1, 12, key="receiver_ring", disabled=off)

    s = {key: st.session_state[key] for key in DEFAULTS}
    if s["amount"] > s["balance"]:
        st.warning("The amount is more than the balance, so this could not go through.")
        return
    d = score_transaction(s)
    show, word = {
        "allow": (st.success, "ALLOW: goes through"),
        "review": (st.warning, "REVIEW: sent to an investigator"),
        "block": (st.error, "BLOCK: held until the customer is contacted"),
    }[d.decision]
    show(f"**{word}**")
    one, two = st.columns([1, 2])
    one.metric("Fraud score (0 to 1)", f"{d.score:.3f}")
    one.caption(f"Scored in {d.latency_ms:.1f} ms")
    with two:
        if d.reasons:
            st.markdown("**Why**\n" + "\n".join(f"- {r['reason']}" for r in d.reasons))
        if d.rules_hit:
            st.markdown("**Rules matched:** " + ", ".join(r.replace("_", " ") for r in d.rules_hit))
        if not d.reasons and not d.rules_hit:
            st.write("Nothing suspicious stood out.")


def queue():
    alerts = load("alerts.csv")
    done = st.session_state.setdefault("done", {})
    still_open = alerts[~alerts["txn_id"].isin(done)]
    a, b, c = st.columns(3)
    a.metric("Open alerts", len(still_open))
    b.metric("You have checked", len(done))
    right = sum(row["you_said_fraud"] == row["really_fraud"] for row in done.values())
    c.metric("You were right", f"{right} of {len(done)}")
    st.caption("Simulated alerts from 25-31 October. Your answers are not saved.")
    for x in still_open.head(10).itertuples():
        title = (f"{x.decision.upper()} | score {x.score:.2f} | {x.txn_type.replace('_', ' ')} | "
                 f"US\\${x.amount_usd:,.2f} | {x.event_ts[:16]}")  # fmt: skip
        with st.expander(title):
            st.write(f"{x.account_id} ({x.province}) to {x.counterparty_id}, using {x.channel}")
            st.write("**Why it was flagged:** " + str(x.reasons))
            yes, no = st.columns(2)
            for column, label, says in ((yes, "This is fraud", True), (no, "This is fine", False)):
                if column.button(label, key=f"{label}{x.txn_id}", width="stretch"):
                    done[x.txn_id] = {"you_said_fraud": says, "really_fraud": bool(x.is_fraud)}
                    st.rerun()
    if done:
        table = pd.DataFrame.from_dict(done, orient="index").rename_axis("txn_id")
        st.download_button("Download your answers", table.to_csv(), "my_answers.csv", "text/csv")


def results():
    if not (DATA / "final_results.csv").exists():
        st.info("The new model is still being tested. Results will appear here soon.")
        return
    st.write("Each model could raise alerts on only 0.25% of transactions. "
             "The new month has completely different simulated customers.")  # fmt: skip
    table = load("final_results.csv")
    names = {"A: last week": "Last week of October", "B: new month": "Same week, new month"}
    show = pd.DataFrame(
        {
            "Test": table["exam"].map(names),
            "Detector": table["model"].str.capitalize(),
            "Fraud caught": table["fraud_caught"].map("{:.1%}".format),
            "Alerts that were fraud": table["real_fraud_in_alerts"].map("{:.1%}".format),
            "Fraud money caught": table["money_caught"].map("{:.1%}".format),
        }
    )
    st.dataframe(show, hide_index=True, width="stretch")
    st.markdown("**Alerts each day, 25-31 October**")
    daily = load("daily.csv").set_index("day")[["fraud_caught", "false_alarms", "fraud_missed"]]
    daily.columns = ["Fraud caught", "False alarms", "Fraud missed"]
    st.bar_chart(daily, color=["#2a78d6", "#eda100", "#e34948"], stack=False)
    st.info("The data is simulated with two kinds of fraud. Real fraud changes and hides, "
            "so expect lower results with real customers.")  # fmt: skip


def money():
    fees, ledger = load("fee_leaks.csv"), load("ledger_problems.csv")
    a, b = st.columns(2)
    a.metric("Fees not collected", f"US${fees['lost_usd'].sum():,.0f}")
    b.metric("Ledger problems", f"{ledger['cases'].sum():,}")
    st.markdown("**Where fees were under-charged**")
    st.dataframe(fees, hide_index=True, width="stretch")
    st.markdown("**Where the ledger and the transactions disagree**")
    st.dataframe(ledger, hide_index=True, width="stretch")


st.set_page_config(page_title="MoMo Fraud Engine", page_icon="🛡️", layout="wide")
st.title("MoMo Fraud & Revenue Assurance Engine")
st.caption("A working demo for mobile money in Zimbabwe. All data is simulated.")
pages = {
    "Try a transaction": try_it,
    "Alert queue": queue,
    "Results": results,
    "Lost revenue": money,
}
for tab, page in zip(st.tabs(list(pages)), pages.values(), strict=True):
    with tab:
        page()
version = json.loads((MODEL_DIR / "metadata.json").read_text())["model_version"]
st.caption(f"Model {version}")
