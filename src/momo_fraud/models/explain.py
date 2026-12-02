"""Turn SHAP values into plain-English reason codes an investigator can act on."""

from __future__ import annotations

import numpy as np

REASON_TEXT = {
    "hours_since_sim_swap": "SIM card was swapped recently",
    "is_new_device": "Handset never used on this account before",
    "device_n_accounts": "Handset used by several different accounts",
    "src_device_ring_size": "Account shares handsets with other accounts",
    "dst_device_ring_size": "Receiver shares handsets with other accounts",
    "amount_to_balance": "Moves most of the available balance",
    "outflow_to_inflow_6h": "Cashing out money received in the last 6 hours",
    "src_inflow_6h_usd": "Large money received in the last 6 hours",
    "src_tenure_days": "Recently registered account",
    "dst_tenure_days": "Receiver account is recently registered",
    "dst_is_new_for_src": "First payment to this receiver",
    "dst_in_degree_7d": "Receiver collects money from many people",
    "src_in_degree_7d": "Account received money from many people this week",
    "dst_distinct_senders_24h": "Receiver got money from several senders today",
    "agent_new_account_cash_outs_24h": "Agent serving many new accounts today",
    "agent_cash_outs_1h": "Agent unusually busy with cash-outs",
    "is_round_amount": "Round amount",
    "amount_usd": "Unusually large amount",
    "log_amount_usd": "Unusually large amount",
    "is_night": "Night-time transaction",
    "hour": "Unusual time of day",
    "balance_before_usd": "Account balance pattern",
    "secs_since_last_txn": "Unusual timing since last transaction",
    "src_txn_count_1h": "Many transactions in the last hour",
    "src_txn_count_24h": "Unusual number of transactions today",
    "src_amount_24h_usd": "High value sent today",
    "src_kyc_tier": "Low KYC tier",
    "is_cash_out": "Cash-out",
    "is_transfer": "Person-to-person transfer",
}


def reason_codes(shap_row: np.ndarray, feature_names: list[str], top: int = 3) -> list[dict]:
    """The features that pushed this score up the most, with readable text."""
    order = np.argsort(-shap_row)
    out, seen = [], set()
    for i in order:
        if shap_row[i] <= 0 or len(out) >= top:
            break
        name = feature_names[i]
        text = REASON_TEXT.get(name, name.replace("_", " "))
        if text in seen:
            continue
        seen.add(text)
        out.append({"feature": name, "reason": text, "impact": round(float(shap_row[i]), 4)})
    return out
