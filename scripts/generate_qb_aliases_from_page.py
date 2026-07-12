import re
import ast
import pathlib
import importlib.util

# path to saved page snapshot
page_path = pathlib.Path(r"c:\Users\PC\AppData\Roaming\Code\User\workspaceStorage\dd1d17064291dd38d144ba03269ecc1b\GitHub.copilot-chat\chat-session-resources\4d5b4338-3048-4c9b-bd9e-863524496886\call_yyOYF2axQGgPqDeuOz8BbwpI__vscode-1783689006220\content.txt")
text = page_path.read_text(encoding='utf-8')

# find all row blocks
rows = re.split(r"\n\s*- row ", text)
labels = set()
for r in rows[1:]:
    # find all cell "..." occurrences in order
    cells = re.findall(r'\- cell "([^"]+)"', r)
    # detail type is the 5th cell (0-based index 4) if exists
    if len(cells) >= 5:
        detail = cells[4]
        labels.add(detail.strip())

# fallback: also capture 'generic [ref=...]: <label>' patterns that look like standalone labels
for m in re.finditer(r"generic \[ref=[^\]]+\]:\s*(.+)", text):
    candidate = m.group(1).strip()
    if len(candidate) > 3 and not candidate.endswith('...'):
        labels.add(candidate)

def is_candidate(s: str) -> bool:
    if not s or len(s) < 3 or len(s) > 100:
        return False
    # discard UI tokens and refs
    if 'ref=' in s or 'button' in s or 'generic' in s or 'img' in s or 'combobox' in s or 'cell' in s or 'text:' in s:
        return False
    # discard strings that start with currency symbols, digits, quotes or hyphen
    first = s[0]
    if first in ('$','€','-','"',"'") or first.isdigit() or first in ('ج','ر'):
        return False
    # must have letters
    if not re.search(r'[A-Za-z]', s):
        return False
    return True

labels = sorted([l for l in labels if is_candidate(l)])
print('Found candidate detail-type labels (count={}):'.format(len(labels)))
for l in labels:
    print(repr(l))

# load backend labels
spec = importlib.util.spec_from_file_location("bc", "core/bank_constants.py")
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)

# parse existing aliases from qb_label_maps.py
qb_path = pathlib.Path('core/import_services/qb_label_maps.py')
qb_text = qb_path.read_text(encoding='utf-8')

def extract_dict(name, text):
    m = re.search(rf"{name}\s*=\s*\{{([\s\S]*?)\}}", text)
    if not m:
        return {}
    literal = "{" + m.group(1) + "}"
    try:
        return ast.literal_eval(literal)
    except Exception:
        return {}

base_aliases = extract_dict('QB_DETAIL_TYPE_ALIASES', qb_text)
update_m = re.search(r"QB_DETAIL_TYPE_ALIASES\.update\s*\(\s*\{([\s\S]*?)\}\s*\)", qb_text)
update_aliases = ast.literal_eval("{" + (update_m.group(1) if update_m else "") + "}") if update_m else {}
aliases = {k: v for k, v in base_aliases.items()}
aliases.update(update_aliases)

# build detail label -> code map from backend
import re as _re
def _normalize_label(value: str) -> str:
    return _re.sub(r"\s+", " ", (value or "").strip().lower())

detail_map = {}
for acct, items in bc.DETAIL_TYPES_BY_ACCOUNT.items():
    for code, label in items:
        detail_map[_normalize_label(label)] = code

# produce alias suggestions for labels not yet mapped
from difflib import SequenceMatcher

suggestions = {}
unmapped = []
for l in labels:
    norm = _normalize_label(l)
    if norm in aliases or norm in detail_map:
        continue
    # fuzzy match using sequence similarity
    best = (None, 0.0)
    for dl_norm, code in detail_map.items():
        score = SequenceMatcher(None, norm, dl_norm).ratio()
        if score > best[1]:
            best = (code, score)
    if best[1] >= 0.6:
        suggestions[norm] = best[0]
    else:
        unmapped.append(l)

print('\nSuggested aliases to add:')
print(suggestions)
print('\nUnmapped labels needing manual review:')
for u in unmapped:
    print(repr(u))
