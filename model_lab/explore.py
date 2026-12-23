import pandas as pd

# Open the two files
transactions = pd.read_csv("data/raw/sim/transactions.csv")
fraud_list = pd.read_csv("data/raw/sim/fraud_labels.csv")

# Mark each transaction: is it on the fraud list?
transactions["is_fraud"] = transactions["txn_id"].isin(fraud_list["txn_id"])

# Look at the first 5 rows
print(transactions.head())
print("----------------------------------------------")

# Count normal and fraud
print(transactions["is_fraud"].value_counts())

print("----------------------------------------------")

# Count fraud for each type of transaction
print(transactions.groupby("txn_type")["is_fraud"].sum())


# Keep only the two types that have fraud
risky = transactions[transactions["txn_type"].isin(["TRANSFER", "CASH_OUT"])].copy()

# What share of the balance was moved? 0.5 means half, 1.0 means everything
risky["share_moved"] = risky["amount"] / risky["old_balance"]

# Compare the typical share for normal and fraud
print(risky.groupby("is_fraud")["share_moved"].median())