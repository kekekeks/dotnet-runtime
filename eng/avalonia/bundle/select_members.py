# Picks the archive members that a static linker would pull in, so that llvm-link only sees those.
# Linking whole archives fails: some members define the same symbols (minipal_* in libaotminipal and libSystem.Native).
# Usage: select_members.py <llvm-nm> <llvm-ar> <workdir> <objects...> -- <archives...>
# Prints the selected files (objects first, then members in archive order), one per line.
import os
import subprocess
import sys

nm, ar, work = sys.argv[1:4]
rest = sys.argv[4:]
split = rest.index('--')
objects, archives = rest[:split], rest[split + 1:]


def symbols(path):
    out = subprocess.run([nm, '-j', '--defined-only', path], capture_output=True, text=True, check=True).stdout
    defined = set(out.split())
    out = subprocess.run([nm, '-j', '-u', path], capture_output=True, text=True, check=True).stdout
    return defined, set(out.split())


members = []  # (archive index, path, defined, undefined)
for ai, a in enumerate(archives):
    d = os.path.join(work, 'ar', f'{ai}_{os.path.basename(a)}')
    os.makedirs(d, exist_ok=True)
    names = subprocess.run([ar, 't', a], capture_output=True, text=True, check=True).stdout.split()
    if len(names) != len(set(names)):
        sys.exit(f'select_members: duplicate member names in {a}')
    subprocess.run([ar, 'x', '--output', d, a], check=True)
    for n in names:
        p = os.path.join(d, n)
        defined, undefined = symbols(p)
        members.append((ai, p, defined, undefined))

defined, undefined = set(), set()
selected = list(objects)
for o in objects:
    dd, uu = symbols(o)
    defined |= dd
    undefined |= uu
undefined -= defined

taken = set()
changed = True
while changed:
    changed = False
    for i, (ai, p, dd, uu) in enumerate(members):
        if i in taken or not (dd & undefined):
            continue
        taken.add(i)
        defined |= dd
        undefined = (undefined | uu) - defined
        changed = True

selected += [members[i][1] for i in sorted(taken)]
print('\n'.join(selected))
print(f'select_members: {len(taken)} of {len(members)} archive members, {len(undefined)} symbols left undefined',
      file=sys.stderr)
