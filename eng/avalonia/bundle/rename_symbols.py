# Renames symbols in textual LLVM IR, so that the bundle calls host functions instead of imports that
# share a name with Mono's JS runtime (whose implementations only work on the main thread).
# Usage: rename_symbols.py <in.ll> <out.ll> <renames.txt>
import re
import sys

src, dst, table = sys.argv[1:4]
renames = {}
for line in open(table, encoding='utf-8'):
    line = line.split('#', 1)[0].split()
    if line:
        renames[line[0]] = line[1]
text = open(src, encoding='utf-8').read()
for old, new in renames.items():
    text, n = re.subn(r'@' + re.escape(old) + r'\b', '@' + new, text)
    print(f'rename_symbols: {old} -> {new}: {n} references', file=sys.stderr)
open(dst, 'w', encoding='utf-8').write(text)
