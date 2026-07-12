#!/usr/bin/env python3
import importlib.util
import pathlib
import json

# load backend constants
spec = importlib.util.spec_from_file_location("bc", "core/bank_constants.py")
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)

# read frontend TS file and parse DETAIL_TYPES via regex
frontend_path = pathlib.Path("frontend/src/lib/bankAccountTypes.ts")
text = frontend_path.read_text(encoding="utf-8")
import re

frontend = {}
block_match = re.search(r"export const DETAIL_TYPES\s*:\s*Record\s*<[^>]+>\s*=\s*\{([\s\S]*?)\};", text)
if not block_match:
    raise SystemExit("DETAIL_TYPES block not found in frontend file")
block = block_match.group(1)
# split by top-level keys
section_re = re.compile(r"([a-zA-Z0-9_]+)\s*:\s*\[([\s\S]*?)\],", re.M)
for m in section_re.finditer(block):
    key = m.group(1)
    items_block = m.group(2)
    items = []
    for item_m in re.finditer(r"\{\s*value:\s*\"([^\"]+)\"\s*,\s*label:\s*\"([^\"]+)\"\s*\}", items_block):
        items.append({"value": item_m.group(1), "label": item_m.group(2)})
    frontend[key] = items

backend = {}
for k, v in bc.DETAIL_TYPES_BY_ACCOUNT.items():
    backend[k] = [{"value": code, "label": label} for code, label in v]

mismatches = []
all_keys = set(list(backend.keys()) + list(frontend.keys()))
for key in sorted(all_keys):
    b = backend.get(key)
    f = frontend.get(key)
    if b != f:
        mismatches.append((key, b, f))

if not mismatches:
    print("All detail types match between backend and frontend.")
else:
    print(f"Found {len(mismatches)} mismatches:")
    for key, b, f in mismatches:
        print(f"--- {key} ---")
        print("backend:")
        print(json.dumps(b, indent=2, ensure_ascii=False))
        print("frontend:")
        print(json.dumps(f, indent=2, ensure_ascii=False))
        print()
