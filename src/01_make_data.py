"""Create SYNTHETIC month-end data: a general ledger (GL) cash account and a bank statement.

The two sources should agree. Known problems are planted on purpose so the workflow can be
checked against an answer key: missing entries, duplicates, wrong amounts and timing differences.
No real company data is used.
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
rng = np.random.default_rng(7)
N = 5000

dates = pd.to_datetime("2026-11-01") + pd.to_timedelta(rng.integers(0, 30, N), unit="D")
vendors = ["Acme Supply", "Northwind", "Contoso", "Globex", "Initech", "Umbrella", "Stark Parts", "Wayne Freight"]
types = rng.choice(["Vendor payment", "Customer receipt", "Payroll", "Bank fee"], N, p=[0.5, 0.35, 0.1, 0.05])
amount = np.round(rng.lognormal(7, 1.1, N), 2)
amount = np.where(types == "Customer receipt", amount, -amount)

gl = pd.DataFrame({
    "gl_id": [f"GL{i:06d}" for i in range(N)],
    "post_date": dates,
    "ref": [f"REF{100000 + i}" for i in range(N)],
    "counterparty": rng.choice(vendors, N),
    "txn_type": types,
    "amount": amount,
})
bank = gl.rename(columns={"gl_id": "bank_id", "post_date": "value_date"}).copy()
bank["bank_id"] = [f"BK{i:06d}" for i in range(N)]
# Normal bank processing lag of 0-2 days
bank["value_date"] = bank["value_date"] + pd.to_timedelta(rng.integers(0, 3, N), unit="D")

answer = []
idx = rng.permutation(N)
missing_in_bank = idx[:40]          # booked in GL, never hit the bank
missing_in_gl = idx[40:75]          # on the bank statement, never booked
amount_diff = idx[75:135]           # same ref, different amount
timing = idx[135:185]               # cleared after month end (Dec)
dup_gl = idx[185:210]               # posted twice in the GL

for i in missing_in_bank: answer.append((gl.loc[i, "ref"], "Missing in bank"))
for i in missing_in_gl: answer.append((gl.loc[i, "ref"], "Missing in GL"))
for i in amount_diff: answer.append((gl.loc[i, "ref"], "Amount mismatch"))
for i in timing: answer.append((gl.loc[i, "ref"], "Timing difference"))
for i in dup_gl: answer.append((gl.loc[i, "ref"], "Duplicate in GL"))

bank.loc[amount_diff, "amount"] = np.round(bank.loc[amount_diff, "amount"] * rng.uniform(0.9, 1.1, len(amount_diff)), 2)
bank.loc[timing, "value_date"] = pd.to_datetime("2026-12-03") + pd.to_timedelta(rng.integers(0, 5, len(timing)), unit="D")
gl = pd.concat([gl, gl.loc[dup_gl].assign(gl_id=lambda d: d["gl_id"] + "D")], ignore_index=True)
bank = bank.drop(index=missing_in_bank)
gl = gl.drop(index=missing_in_gl)

(ROOT / "data").mkdir(exist_ok=True)
gl.to_csv(ROOT / "data" / "gl_cash_nov2026.csv", index=False)
bank.to_csv(ROOT / "data" / "bank_statement_nov2026.csv", index=False)
pd.DataFrame(answer, columns=["ref", "planted_issue"]).to_csv(ROOT / "data" / "answer_key.csv", index=False)
print(f"GL rows {len(gl):,}, bank rows {len(bank):,}, planted issues {len(answer)}")
