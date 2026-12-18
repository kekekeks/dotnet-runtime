# Marks every defined symbol of a relocatable wasm object as local, except the names in a keep file.
# ILC also writes finished wasm objects, which opt cannot internalize. Local symbols cannot clash with the host
# module (Mono defines minipal_*, SystemNative_* and the timezone data too). Relocations stay as they are.
# It also resolves what the final emcc link cannot see through the merged object:
# - __start_X/__stop_X become local symbols at the bounds of data segment X (wasm-ld drops the segment otherwise);
# - imports with a matching __em_js__ definition get an explicit import name, so wasm-ld does not report them.
# Usage: localize.py <in.o> <out.o> <keep.txt>
import sys

WASM_SYM_BINDING_WEAK = 0x1
WASM_SYM_BINDING_LOCAL = 0x2
WASM_SYM_VISIBILITY_HIDDEN = 0x4
WASM_SYM_UNDEFINED = 0x10
WASM_SYM_EXPORTED = 0x20
WASM_SYM_EXPLICIT_NAME = 0x40
KIND_FUNCTION, KIND_DATA, KIND_GLOBAL, KIND_SECTION, KIND_TAG, KIND_TABLE = 0, 1, 2, 3, 4, 5


def uleb(b, p):
    r = s = 0
    while True:
        x = b[p]
        p += 1
        r |= (x & 0x7f) << s
        s += 7
        if not x & 0x80:
            return r, p


def enc(v):
    out = bytearray()
    while True:
        x = v & 0x7f
        v >>= 7
        if v:
            out.append(x | 0x80)
        else:
            out.append(x)
            return bytes(out)


src, dst, keep_file = sys.argv[1:4]
keep = set(open(keep_file).read().split())
data = open(src, 'rb').read()
assert data[:8] == b'\0asm\x01\0\0\0'

def skip_sleb(b, i):
    while b[i] & 0x80:
        i += 1
    return i + 1


def skip_init_expr(b, i):
    # A constant expression: i32.const / i64.const / global.get, then end. Operand bytes can equal the end opcode.
    while True:
        op = b[i]
        i += 1
        if op == 0x0b:
            return i
        if op in (0x41, 0x42):
            i = skip_sleb(b, i)
        elif op == 0x23:
            _, i = uleb(b, i)
        else:
            sys.exit(f'localize: unsupported init expression opcode {op:#x}')


# Data segment sizes (DATA section) and names (WASM_SEGMENT_INFO), by segment index.
seg_sizes, seg_names = [], []
p = 8
while p < len(data):
    sid = data[p]
    size, q = uleb(data, p + 1)
    if sid == 11:
        n, r = uleb(data, q)
        for _ in range(n):
            flags, r = uleb(data, r)
            if flags & 2:
                _, r = uleb(data, r)
            if not flags & 1:
                r = skip_init_expr(data, r)
            sz, r = uleb(data, r)
            seg_sizes.append(sz)
            r += sz
    elif sid == 0:
        nl, r = uleb(data, q)
        if data[r:r + nl] == b'linking':
            r += nl
            _, r = uleb(data, r)
            while r < q + size:
                sub = data[r]
                ssize, sp = uleb(data, r + 1)
                if sub == 5:
                    n, cp = uleb(data, sp)
                    for _ in range(n):
                        l, cp = uleb(data, cp)
                        seg_names.append(data[cp:cp + l].decode())
                        cp += l
                        _, cp = uleb(data, cp)
                        _, cp = uleb(data, cp)
                r = sp + ssize
    p = q + size
# Function imports by function index (imports come first in the function index space).
import_names = {}
p = 8
while p < len(data):
    sid = data[p]
    size, q = uleb(data, p + 1)
    if sid == 2:
        n, r = uleb(data, q)
        fi = 0
        for _ in range(n):
            l, r = uleb(data, r)
            r += l
            l, r = uleb(data, r)
            field = data[r:r + l].decode()
            r += l
            k = data[r]
            r += 1
            if k == 0:
                _, r = uleb(data, r)
                import_names[fi] = field
                fi += 1
            elif k == 1:
                r += 1
                lf, r = uleb(data, r)
                _, r = uleb(data, r)
                if lf & 1:
                    _, r = uleb(data, r)
            elif k == 2:
                lf, r = uleb(data, r)
                _, r = uleb(data, r)
                if lf & 1:
                    _, r = uleb(data, r)
            elif k == 3:
                r += 2
            elif k == 4:
                r += 1
                _, r = uleb(data, r)
    p = q + size


def _func_index(rest):
    return uleb(rest, 0)[0]


segments = {}
for i, n in enumerate(seg_names):
    if n in segments:
        segments[n] = None
    else:
        segments[n] = i
em_js = {k[len('__em_js__'):] for k in keep if k.startswith('__em_js__')}
out = bytearray(data[:8])
p = 8
localized = kept = bounds = named = 0
while p < len(data):
    sid = data[p]
    size, q = uleb(data, p + 1)
    end = q + size
    body = data[q:end]
    if sid == 0:
        nl, r = uleb(body, 0)
        name = body[r:r + nl]
        if name == b'linking':
            bp = r + nl
            new = bytearray(body[:bp])
            version, bp2 = uleb(body, bp)
            new += body[bp:bp2]
            bp = bp2
            while bp < len(body):
                sub = body[bp]
                ssize, sp = uleb(body, bp + 1)
                send = sp + ssize
                if sub != 8:
                    new += body[bp:send]
                    bp = send
                    continue
                count, cp = uleb(body, sp)
                sym = bytearray(enc(count))
                for _ in range(count):
                    kind = body[cp]
                    flags, fp = uleb(body, cp + 1)
                    rest_start = fp
                    nm = None
                    if kind in (KIND_FUNCTION, KIND_GLOBAL, KIND_TAG, KIND_TABLE):
                        _, fp = uleb(body, fp)
                        if not flags & WASM_SYM_UNDEFINED or flags & WASM_SYM_EXPLICIT_NAME:
                            l, fp = uleb(body, fp)
                            nm = body[fp:fp + l].decode()
                            fp += l
                    elif kind == KIND_DATA:
                        l, fp = uleb(body, fp)
                        nm = body[fp:fp + l].decode()
                        fp += l
                        if not flags & WASM_SYM_UNDEFINED:
                            for _ in range(3):
                                _, fp = uleb(body, fp)
                    elif kind == KIND_SECTION:
                        _, fp = uleb(body, fp)
                    else:
                        sys.exit(f'localize: unknown symbol kind {kind}')
                    tail = b''
                    if kind == KIND_DATA and flags & WASM_SYM_UNDEFINED and nm and nm.startswith(('__start_', '__stop_')):
                        seg = nm[len('__start_'):] if nm.startswith('__start_') else nm[len('__stop_'):]
                        si = segments.get(seg)
                        if si is None:
                            sys.exit(f'localize: no unique data segment {seg} for {nm}')
                        offset = 0 if nm.startswith('__start_') else seg_sizes[si]
                        flags = (flags & ~WASM_SYM_UNDEFINED) | WASM_SYM_BINDING_LOCAL | WASM_SYM_VISIBILITY_HIDDEN
                        tail = enc(si) + enc(offset) + enc(0)
                        bounds += 1
                    if kind != KIND_SECTION and not flags & WASM_SYM_UNDEFINED and not flags & WASM_SYM_BINDING_LOCAL:
                        if nm in keep:
                            kept += 1
                        else:
                            flags = (flags & ~(WASM_SYM_BINDING_WEAK | WASM_SYM_EXPORTED)) | WASM_SYM_BINDING_LOCAL | WASM_SYM_VISIBILITY_HIDDEN
                            localized += 1
                    rest = body[rest_start:fp]
                    if kind == KIND_FUNCTION and flags & WASM_SYM_UNDEFINED and not flags & WASM_SYM_EXPLICIT_NAME:
                        name = import_names.get(_func_index(rest))
                        if name in em_js:
                            flags |= WASM_SYM_EXPLICIT_NAME
                            rest = rest + enc(len(name.encode())) + name.encode()
                            named += 1
                    sym.append(kind)
                    sym += enc(flags)
                    sym += rest + tail
                    cp = fp
                assert cp == send
                new.append(8)
                new += enc(len(sym))
                new += sym
                bp = send
            body = bytes(new)
    out.append(sid)
    out += enc(len(body))
    out += body
    p = end
open(dst, 'wb').write(out)
print(f'localize: {localized} symbols made local, {kept} kept global, {bounds} segment bounds defined, '
      f'{named} EM_JS imports named', file=sys.stderr)
