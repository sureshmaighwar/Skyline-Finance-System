"""One-off: print foreign GL summary balances."""
from __future__ import annotations

import sys
from pathlib import Path

import openpyxl

path = Path(__file__).resolve().parents[2] / "QB-Data" / "SkyLine_Tours_Foreign_Currency_GL_v2.xlsx"
wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
print("sheets:", wb.sheetnames)
for name in wb.sheetnames:
    if "summary" in name.lower():
        ws = wb[name]
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i > 40:
                break
            print(row)
