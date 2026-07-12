import pathlib
import importlib.util
import re
import ast

# Load backend DETAIL_TYPES_BY_ACCOUNT without importing Django-heavy package
spec = importlib.util.spec_from_file_location("bc", "core/bank_constants.py")
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)

# Parse QB_DETAIL_TYPE_ALIASES and any update() calls from qb_label_maps.py
qb_path = pathlib.Path("core/import_services/qb_label_maps.py")
text = qb_path.read_text(encoding="utf-8")

def extract_dict(name, text):
    m = re.search(rf"{name}\s*=\s*\{{([\s\S]*?)\}}", text)
    if not m:
        return {}
    literal = "{" + m.group(1) + "}"
    return ast.literal_eval(literal)

base_aliases = extract_dict("QB_DETAIL_TYPE_ALIASES", text)
update_m = re.search(r"QB_DETAIL_TYPE_ALIASES\.update\s*\(\s*\{([\s\S]*?)\}\s*\)", text)
update_aliases = ast.literal_eval("{" + (update_m.group(1) if update_m else "") + "}") if update_m else {}
aliases = {k: v for k, v in base_aliases.items()}
aliases.update(update_aliases)

# Build label->code map from backend
def _normalize_label(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())

detail_label_to_code = {}
for account, items in bc.DETAIL_TYPES_BY_ACCOUNT.items():
    for code, label in items:
        detail_label_to_code[_normalize_label(label)] = code

def map_label(account_type: str, label: str):
    normalized = _normalize_label(label)
    if not normalized:
        defaults = bc.DETAIL_TYPES_BY_ACCOUNT.get(account_type) or []
        return (defaults[0][0] if defaults else ""), None
    if normalized in aliases:
        return aliases[normalized], None
    if normalized in detail_label_to_code:
        return detail_label_to_code[normalized], None
    # fuzzy
    for code, item_label in bc.DETAIL_TYPES_BY_ACCOUNT.get(account_type, []):
        if normalized in _normalize_label(item_label) or _normalize_label(item_label) in normalized:
            return code, f"Mapped detail type '{label}' using fuzzy match."
    return "", f"Unmapped detail type: {label}"

labels = [
    "Cost of labour - COS",
    "Cost of labour",
    "Cost of labor (COS)",
    "Shipping, freight and delivery (COS)",
    "Supplies & materials - COS",
    "Equipment rental - COS",
]

for lbl in labels:
    code, warn = map_label('cost_of_goods_sold', lbl)
    print(f"'{lbl}' -> {code!r}, {warn!r}")
