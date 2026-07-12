import re
from pathlib import Path

root = Path(__file__).resolve().parent.parent
frontend = root / 'frontend' / 'src' / 'lib' / 'bankAccountTypes.ts'
backend = root / 'core' / 'bank_constants.py'

text = frontend.read_text(encoding='utf-8')
# extract income block
m = re.search(r'income:\s*\[(.*?)\],\n', text, re.S)
if not m:
    print('frontend income block not found')
    raise SystemExit(1)
block = m.group(1)
items = re.findall(r'value:\s*"([^"]+)"\s*,\s*label:\s*"([^"]+)"', block)
frontend_items = items

# backend
btext = backend.read_text(encoding='utf-8')
m2 = re.search(r'"income":\s*\[(.*?)\],\n', btext, re.S)
if not m2:
    print('backend income block not found')
    raise SystemExit(1)
bblock = m2.group(1)
backend_items = re.findall(r'\("([^"]+)",\s*"([^"]+)"\)', bblock)

print('frontend count', len(frontend_items))
print('backend count', len(backend_items))

fset = [v for v,l in frontend_items]
bset = [v for v,l in backend_items]

print('missing in frontend', [x for x in bset if x not in fset])
print('extra in frontend', [x for x in fset if x not in bset])

mismatches = []
for code in sorted(set(fset)|set(bset)):
    f = [l for v,l in frontend_items if v==code]
    b = [l for v,l in backend_items if v==code]
    if f!=b:
        mismatches.append((code,f,b))

print('mismatch count', len(mismatches))
for code,f,b in mismatches:
    print('CODE',code)
    print(' frontend', f)
    print(' backend ', b)

print('done')
