-- Data test: for every debit, new balance = old balance - amount - fee (to the cent).
-- Returns failing rows; dbt passes the test when this query returns nothing.
select txn_id, old_balance, amount, fee_charged, new_balance
from {{ ref('stg_transactions') }}
where txn_type in ('PAYMENT', 'TRANSFER', 'CASH_OUT')
  and abs(old_balance - amount - fee_charged - new_balance) > 0.01
