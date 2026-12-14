"""Load GL and bank data into SQLite, run the reconciliation SQL, check results and build the Excel report."""
import sqlite3
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
REPORTS.mkdir(exist_ok=True)

gl = pd.read_csv(ROOT / "data" / "gl_cash_nov2026.csv")
bank = pd.read_csv(ROOT / "data" / "bank_statement_nov2026.csv")

# Validation checks before reconciling
checks = [
    ("GL rows loaded", len(gl)),
    ("Bank rows loaded", len(bank)),
    ("GL rows with blank reference", int(gl["ref"].isna().sum())),
    ("Bank rows with blank reference", int(bank["ref"].isna().sum())),
    ("GL rows outside November", int((~pd.to_datetime(gl["post_date"]).dt.month.eq(11)).sum())),
]

con = sqlite3.connect(":memory:")
gl.to_sql("gl", con, index=False)
bank.to_sql("bank", con, index=False)

results = {}
for block in (ROOT / "sql" / "reconcile.sql").read_text().split("-- name: ")[1:]:
    name, query = block.split("\n", 1)
    results[name.strip()] = pd.read_sql_query(query, con)
    results[name.strip()].to_csv(REPORTS / f"{name.strip()}.csv", index=False)

exception_names = ["duplicate_in_gl", "missing_in_bank", "missing_in_gl", "amount_mismatch", "timing_difference"]
exceptions = pd.concat([results[n][["ref", "exception_type"]] for n in exception_names], ignore_index=True)

# Balance proof: GL total vs bank total, and how much the exceptions explain
gl_total = gl["amount"].sum()
bank_nov = bank[pd.to_datetime(bank["value_date"]) <= "2026-11-30 23:59:59"]["amount"].sum()
explained = (
    - results["duplicate_in_gl"]["amount"].sum()                          # extra GL postings
    - results["missing_in_bank"]["amount"].sum()                          # in GL only
    + results["missing_in_gl"]["amount"].sum()                            # in bank only
    + results["amount_mismatch"]["difference"].sum()                      # bank minus GL
    - results["timing_difference"]["amount"].sum()                        # clears in December
)
# Items that are missing in the bank AND cleared late cannot overlap by construction; mismatches
# that also cleared late are counted in the mismatch line only.
late_mismatch = results["amount_mismatch"].merge(
    bank[pd.to_datetime(bank["value_date"]) > "2026-11-30 23:59:59"][["ref"]], on="ref")
explained -= late_mismatch["bank_amount"].sum()
unexplained = round(bank_nov - gl_total - explained, 2)

# Check the workflow against the answer key that came with the synthetic data
key = pd.read_csv(ROOT / "data" / "answer_key.csv")
found = exceptions.merge(key, on="ref", how="outer", indicator=True)
caught = found[(found["_merge"] == "both") & (found["exception_type"] == found["planted_issue"])]
detection_rate = len(caught.drop_duplicates("ref")) / len(key)
# Extra timing items are real: normal 0-2 day bank lag pushes late-November items into December
extra = found[found["_merge"] == "left_only"]
lag_timing = int((extra["exception_type"] == "Timing difference").sum())
false_flags = int((extra["exception_type"] != "Timing difference").sum())

summary = pd.DataFrame({
    "exception_type": [results[n]["exception_type"].iloc[0] if len(results[n]) else n for n in exception_names],
    "items": [len(results[n]) for n in exception_names],
})
print(summary.to_string(index=False))
print(f"GL total {gl_total:,.2f} | bank Nov total {bank_nov:,.2f} | explained {explained:,.2f} | unexplained {unexplained:,.2f}")
print(f"Planted issues caught: {detection_rate:.0%} | extra real timing items from bank lag: {lag_timing} | false flags: {false_flags}")

# Excel report for the accounting team
wb = Workbook()
ws = wb.active
ws.title = "Summary"
head = Font(bold=True, color="FFFFFF")
fill = PatternFill("solid", fgColor="1F4E78")
ws.append(["November 2026 cash reconciliation (synthetic data)"])
ws["A1"].font = Font(bold=True, size=14)
ws.append([])
ws.append(["Exception type", "Items"])
for c in ws[3]:
    c.font, c.fill = head, fill
for _, r in summary.iterrows():
    ws.append([r["exception_type"], int(r["items"])])
last = ws.max_row
ws.append(["Total exceptions", f"=SUM(B4:B{last})"])
ws.cell(ws.max_row, 1).font = Font(bold=True)
ws.append([])
ws.append(["Balance proof", "Amount"])
for c in ws[ws.max_row]:
    c.font, c.fill = head, fill
start = ws.max_row + 1
ws.append(["Bank balance movement (Nov)", round(bank_nov, 2)])
ws.append(["GL balance movement (Nov)", round(gl_total, 2)])
ws.append(["Difference (bank - GL)", f"=B{start}-B{start + 1}"])
ws.append(["Explained by exceptions", round(explained, 2)])
ws.append(["Unexplained", f"=B{start + 2}-B{start + 3}"])
for row in ws.iter_rows(min_row=start, max_row=ws.max_row, min_col=2, max_col=2):
    for c in row:
        c.number_format = '#,##0.00;(#,##0.00)'
ws.append([])
ws.append(["Pre-checks", "Value"])
for c in ws[ws.max_row]:
    c.font, c.fill = head, fill
for name, val in checks:
    ws.append([name, val])
ws.column_dimensions["A"].width = 34
ws.column_dimensions["B"].width = 18

for n in exception_names + ["summary_by_counterparty"]:
    sheet = wb.create_sheet(n.replace("_", " ").title()[:31])
    df = results[n]
    sheet.append(list(df.columns))
    for c in sheet[1]:
        c.font, c.fill = head, fill
    for row in df.itertuples(index=False):
        sheet.append(list(row))
    for i, col in enumerate(df.columns, 1):
        sheet.column_dimensions[get_column_letter(i)].width = max(14, len(col) + 2)
    sheet.freeze_panes = "A2"

wb.save(REPORTS / "reconciliation_nov2026.xlsx")
(REPORTS / "run_summary.txt").write_text(
    summary.to_string(index=False)
    + f"\n\nBank Nov movement {bank_nov:,.2f}\nGL Nov movement {gl_total:,.2f}\nExplained {explained:,.2f}\nUnexplained {unexplained:,.2f}\n"
    + f"Planted issues caught {detection_rate:.0%}, extra real timing items {lag_timing}, false flags {false_flags}\n")
