# Fixes integer return type mismatches between ILC call sites and runtime definitions in textual LLVM IR.
# ILC declares bool-returning runtime imports as i8, while the runtime defines them as int32_t (FC_BOOL_RET).
# Separate wasm objects link fine (both are i32 in wasm), but in one IR module the backend replaces such calls
# with a trapping "bitcast_invalid" stub. For each definition whose callers all use one narrower integer type,
# this renames the definition and adds a wrapper with the callers' type that truncates the result.
# Usage: fix_return_types.py <in.ll> <out.ll>
import re
import sys

src, dst = sys.argv[1:3]
text = open(src, encoding='utf-8').read()

define_re = re.compile(r'^define ([^@\n]*?)\b(i\d+) @("?[\w.$]+"?)\(', re.M)
call_re = re.compile(r'\b(?:call|invoke)\s+(?:(?:zeroext|signext|noundef|inreg|fastcc|tail|musttail)\s+)*(i\d+|void|ptr|float|double)\s+@("?[\w.$]+"?)\(')


def param_list(s, open_paren):
    depth, i = 0, open_paren
    while True:
        c = s[i]
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return s[open_paren + 1:i]
        i += 1


def split_params(params):
    out, depth, cur = [], 0, ''
    for c in params:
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


definitions = {}
for m in define_re.finditer(text):
    definitions[m.group(3)] = (m.group(2), m)

callers = {}
for m in call_re.finditer(text):
    name = m.group(2)
    if name in definitions:
        callers.setdefault(name, set()).add(m.group(1))

wrappers, fixed, edits = [], [], []
for name, types in sorted(callers.items()):
    def_type, m = definitions[name]
    if types == {def_type}:
        continue
    narrow = [t for t in types if t != def_type]
    if len(types) != 1 or not narrow[0].startswith('i') or int(narrow[0][1:]) >= int(def_type[1:]):
        print(f'fix_return_types: {name}: callers use {sorted(types)}, definition returns {def_type}; left as is',
              file=sys.stderr)
        continue
    call_type = narrow[0]
    bare = name.strip('"')
    impl = f'@"{bare}.avcimpl"'
    params = split_params(param_list(text, m.end() - 1))
    types_only = [p.split()[0] for p in params if p != '...']
    if len(types_only) != len(params):
        print(f'fix_return_types: {name}: variadic, left as is', file=sys.stderr)
        continue
    args = ', '.join(f'{t} %a{i}' for i, t in enumerate(types_only))
    wrappers.append(
        f'\ndefine {call_type} @{name}({args}) {{\n'
        f'  %r = call {def_type} {impl}({args})\n'
        f'  %t = trunc {def_type} %r to {call_type}\n'
        f'  ret {call_type} %t\n}}\n')
    edits.append((m.start(), name, impl))
    fixed.append(f'{bare} ({def_type} -> {call_type})')

# Positions are from the original text, so apply the renames from the end.
for start, name, impl in sorted(edits, reverse=True):
    line_end = text.index('\n', start)
    text = text[:start] + text[start:line_end].replace(f'@{name}(', f'{impl}(', 1) + text[line_end:]
text += ''.join(wrappers)
open(dst, 'w', encoding='utf-8').write(text)
print(f'fix_return_types: {len(fixed)} wrapped: {", ".join(fixed)}', file=sys.stderr)
