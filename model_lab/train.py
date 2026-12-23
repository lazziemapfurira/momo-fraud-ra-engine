import pandas as pd
from sklearn.linear_model import LogisticRegression

# 1. Open the data and mark the fraud
data = pd.read_csv("data/raw/sim/transactions.csv")
fraud_list = pd.read_csv("data/raw/sim/fraud_labels.csv")
data["is_fraud"] = data["txn_id"].isin(fraud_list["txn_id"])
data["event_ts"] = pd.to_datetime(data["event_ts"], format="ISO8601")
data = data[data["txn_type"].isin(["TRANSFER", "CASH_OUT"])].copy()

# 2. Make the clues
data["share_moved"] = data["amount"] / data["old_balance"]
data["is_cash_out"] = data["txn_type"] == "CASH_OUT"
data["hour"] = data["event_ts"].dt.hour
# How old are the sender's and receiver's accounts?
people = pd.read_csv("data/raw/sim/subscribers.csv")
opened = pd.to_datetime(people.set_index("account_id")["registered_on"])
data["sender_age_days"] = (data["event_ts"] - data["account_id"].map(opened)).dt.days
data["receiver_age_days"] = (data["event_ts"] - data["counterparty_id"].map(opened)).dt.days

# Cash-outs go to an agent, not a customer, so there is no receiver age
data["receiver_age_days"] = data["receiver_age_days"].fillna(9999)

clues = ["share_moved", "is_cash_out", "hour", "sender_age_days", "receiver_age_days"]

# 3. Learn from 1-19 October, check on 20-24 October
learn = data[data["event_ts"] < "2026-10-20"]
check = data[(data["event_ts"] >= "2026-10-20") & (data["event_ts"] < "2026-10-25")].copy()

# 4. Train the model
model = LogisticRegression(max_iter=1000)
model.fit(learn[clues], learn["is_fraud"])

# 5. Score the new transactions and take the 300 most suspicious
check["score"] = model.predict_proba(check[clues])[:, 1]
alerts = check.sort_values("score", ascending=False).head(300)

print("Fraud in these 5 days:", check["is_fraud"].sum())
print("Fraud in our 300 alerts:", alerts["is_fraud"].sum())