# MoMo Fraud & Revenue Assurance Engine: one-page summary

**For:** fraud, risk and revenue assurance managers at a bank or mobile-money operator.

## The problem

Mobile-money fraud in Zimbabwe often follows two paths: a fraudster swaps a customer's SIM and
empties the wallet, or tricks the customer into sending money. Either way, the money goes to
"mule" accounts and is cashed out at agents within hours. Fraud teams can only review a limited
number of alerts a day, and static rules either miss cases or bury analysts in false alarms.
Separately, billing faults and ledger breaks quietly leak revenue.

## What I built

A working system, on one month of realistic synthetic data (653,000 transactions), that:

1. **Scores every transaction in real time** (under 3 ms through the API) and explains each
   alert in plain English ("SIM card was swapped recently", "Handset used by several accounts").
2. **Focuses analysts on the riskiest 0.25% of transactions**, about 64 alerts a day.
3. **Finds revenue leakage** by checking every fee against the tariff and every transaction
   against the core-banking ledger.
4. **Feeds analyst decisions back** to improve the next model, and monitors drift.

## Results (test week, synthetic data)

| | Rules only | Machine-learning model |
| --- | ---: | ---: |
| Fraud cases caught (same alert volume) | 61% | **91%** |
| Alerts that are real fraud | 37% | **56%** (best possible: 62%) |
| Fraud value caught | US$16,500 | **US$23,900** |

- Revenue assurance found **every planted issue**, grouped into two root causes: a tariff
  update that under-charged US$100-300 cash-outs, and a three-day fee outage on ZiG USSD
  transfers.
- Live replay: 83 blocked transactions were all fraud; overall 76% of alerts were fraud.

## What it would take to use with real data

Six to eight weeks of labelled transactions, SIM-swap and device feeds, the tariff table and a
ledger extract; a fairness review (the model flagged Bulawayo and Harare customers more often in
the simulation); and alignment with the RBZ's expectations on AI governance and human review.

**Built with:** Python, PostgreSQL, dbt, XGBoost, SHAP, NetworkX, FastAPI, Kafka (Redpanda),
MLflow, Streamlit, Power BI. Code: github.com/lazziemapfurira/momo-fraud-ra-engine
