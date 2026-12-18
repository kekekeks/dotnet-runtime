# The ST runtime keeps its current thread in TLS. Without thread_local, one logical runtime thread exists for any
# wasm thread, so the compositor pthread sees the runtime state it initialized.
# Removes thread_local from global variable definitions in textual LLVM IR, and replaces
# llvm.threadlocal.address calls on those globals with the plain address.
# Declarations keep thread_local, because their definitions live outside the bundle.
import re
import sys

src, dst = sys.argv[1], sys.argv[2]
definition = re.compile(r'^(@[^ ]+)( = )(.*?)\bthread_local(\([a-z]+\))? (.*)$')
tla_call = re.compile(r'(?:(?:tail|notail|musttail) )?call (?:[^@=]*?)ptr @llvm\.threadlocal\.address\.p0\(ptr (?:[a-z]+(?: \d+)? )*(@[^),\s]+)\)')

lines = open(src, encoding='utf-8').read().split('\n')
stripped = set()
for i, line in enumerate(lines):
    if line.startswith('@') and 'thread_local' in line:
        m = definition.match(line)
        if m and 'external ' not in m.group(3):
            lines[i] = m.group(1) + m.group(2) + m.group(3) + m.group(5)
            stripped.add(m.group(1))
        else:
            print('strip_tls: kept declaration: ' + line.strip()[:200], file=sys.stderr)

calls = 0
def replace(m):
    global calls
    if m.group(1) not in stripped:
        return m.group(0)
    calls += 1
    return f'getelementptr i8, ptr {m.group(1)}, i32 0'

with open(dst, 'w', encoding='utf-8') as fo:
    for line in lines:
        if 'llvm.threadlocal.address' in line and not line.startswith('declare'):
            line = tla_call.sub(replace, line)
        fo.write(line + '\n')
print(f'strip_tls: stripped {len(stripped)} definitions ({", ".join(sorted(stripped))}), rewrote {calls} threadlocal.address calls',
      file=sys.stderr)
