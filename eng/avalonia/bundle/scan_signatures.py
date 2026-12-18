# Lists functions whose call sites use a different IR signature than their definition in a linked module.
# In one IR module the wasm backend turns such calls into trapping "bitcast_invalid" stubs, even where
# separate wasm objects would link (for example i1 or i8 against i32). Aliases resolve to their aliasee.
# "trap" marks mismatches that WebAssemblyFixFunctionBitcasts cannot convert (integer widths, argument count);
# "wrapper" marks ptr/i32 differences, which wasm32 converts with a no-op wrapper.
# Usage: scan_signatures.py <linked.ll>
import re
import sys
from collections import defaultdict

text = open(sys.argv[1], encoding='utf-8').read()


def split_top(s):
    out, depth, cur = [], 0, ''
    for c in s:
        if c == ',' and depth == 0:
            out.append(cur.strip())
            cur = ''
            continue
        if c in '([{<':
            depth += 1
        elif c in ')]}>':
            depth -= 1
        cur += c
    if cur.strip():
        out.append(cur.strip())
    return out


def first_type(p):
    p = p.strip()
    if p == '...':
        return '...'
    if p[0] in '{<[':
        close = {'{': '}', '<': '>', '[': ']'}[p[0]]
        depth = 0
        for i, c in enumerate(p):
            if c == p[0]:
                depth += 1
            elif c == close:
                depth -= 1
                if depth == 0:
                    return p[:i + 1]
    return p.split()[0]


def paren_body(s, i):
    depth = 0
    for j in range(i, len(s)):
        if s[j] == '(':
            depth += 1
        elif s[j] == ')':
            depth -= 1
            if depth == 0:
                return s[i + 1:j]
    return ''


NAME = r'(@(?:"[^"]+"|[\w.$-]+))'
ATTRS = r'(?:(?:[a-z_]+(?:\([^)]*\))?|dereferenceable\(\d+\)|align \d+)\s+)*'
define_re = re.compile(r'^define\s+(?:(?:internal|hidden|private|dso_local|weak|linkonce_odr|weak_odr|protected|fastcc|ccc|noundef|zeroext|signext|range\([^)]*\)|nonnull|unnamed_addr|local_unnamed_addr)\s+)*([^@]+?)\s+' + NAME + r'\(', re.M)
alias_re = re.compile(r'^' + NAME + r' = (?:[a-z_]+ )*alias (.+?), ptr ' + NAME + r'\s*$', re.M)
call_re = re.compile(r'\b(?:call|invoke)\s+(?:(?:fastcc|ccc|tail|musttail|notail|noundef|zeroext|signext|inreg|nonnull|range\([^)]*\)|dereferenceable\(\d+\)|align \d+)\s+)*([^@%(]+?)\s+' + NAME + r'\(')

defs = {}
for m in define_re.finditer(text):
    ret = first_type(m.group(1).split()[-1] if not m.group(1).strip().startswith(('{', '<', '[')) else m.group(1))
    params = [first_type(p) for p in split_top(paren_body(text, m.end() - 1))]
    defs[m.group(2)] = (ret.strip(), tuple(params))
aliases = {m.group(1): m.group(3) for m in alias_re.finditer(text)}

mismatches = defaultdict(set)
for m in call_re.finditer(text):
    name = m.group(2)
    target = aliases.get(name, name)
    if target not in defs:
        continue
    ret = m.group(1).strip()
    if '(' in ret:  # explicit function type: "void (ptr, ...)"
        continue
    args = tuple(first_type(a) for a in split_top(paren_body(text, m.end() - 1)))
    d = defs[target]
    if (ret, args) != d and '...' not in d[1]:
        mismatches[(name, target)].add((ret, args))

def compatible(a, b):
    same = {'ptr', 'i32'}
    return a == b or (a in same and b in same)


def kind(d, site):
    ret, args = site
    if len(args) != len(d[1]) or not compatible(ret, d[0]):
        return 'trap'
    return 'trap' if any(not compatible(a, b) for a, b in zip(args, d[1])) else 'wrapper'


counts = defaultdict(int)
for (name, target), sites in sorted(mismatches.items(), key=lambda kv: (min(kind(defs[kv[0][1]], s) for s in kv[1]) != 'trap', kv[0])):
    d = defs[target]
    k = 'trap' if any(kind(d, s) == 'trap' for s in sites) else 'wrapper'
    counts[k] += 1
    shown = name if name == target else f'{name} (alias of {target})'
    print(f'[{k}] {shown}\n  definition: {d[0]} ({", ".join(d[1])})')
    for ret, args in sorted(sites):
        print(f'  call site:  {ret} ({", ".join(args)})')
print(f'\nscan_signatures: {len(mismatches)} functions with mismatched call sites '
      f'({counts["trap"]} trap, {counts["wrapper"]} wrapper), {len(defs)} definitions scanned')
