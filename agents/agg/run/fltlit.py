"""fltlit.py: every scalar float operand of the game that lies in read-only data, by value.  The linker keeps one copy of each `__real@..` (a
COMDAT per value), so a second address with the same value is a variable (`static const float`, `extern const float`), not a literal."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import re
import struct
import sys

import rcpe

im = rcpe.image() if hasattr(rcpe, "image") else rcpe.PE()
S = {n: (r, v, raw, s) for n, r, v, raw, s in im.secs}
r, v, raw, s = S[".text"]
T = im.read(im.base + r, min(v, s))
lo, hi = im.base + S[".rdata"][0], im.base + S[".rdata"][0] + S[".rdata"][1]
P4 = re.compile(rb"\xf3[\x40-\x4f]?\x0f[\x10\x51\x58\x59\x5c-\x5f\x5a][\x05\x0d\x15\x1d\x25\x2d\x35\x3d]", re.S)
P8 = re.compile(rb"\xf2[\x40-\x4f]?\x0f[\x10\x51\x58\x59\x5c-\x5f\x5a][\x05\x0d\x15\x1d\x25\x2d\x35\x3d]", re.S)
C4 = re.compile(rb"\x0f[\x2e\x2f][\x05\x0d\x15\x1d\x25\x2d\x35\x3d]", re.S)
A = {4: collections.Counter(), 8: collections.Counter()}
for P, w in ((P4, 4), (P8, 8), (C4, 0)):
    for m in P.finditer(T):
        e = m.end()
        if e + 4 > len(T):
            continue
        t = im.base + r + e + 4 + struct.unpack_from("<i", T, e)[0]
        if lo <= t < hi and t % 4 == 0:
            n = w or (8 if m.start() and T[m.start() - 1] == 0x66 or m.start() > 1 and T[m.start() - 2] == 0x66 and 0x40 <= T[m.start() - 1] < 0x50 else 4)
            A[n][t] += 1
out = {}
for w in (4, 8):
    V = collections.defaultdict(list)
    for t, n in A[w].items():
        V[im.read(t, w)].append((n, t))
    many = [x for x in V.values() if len(x) > 1]
    top = sum(max(x)[0] for x in V.values()); al = sum(n for x in V.values() for n, t in x)
    print("size", w, "addresses", len(A[w]), "values", len(V), "values with several addresses", len(many), "references", al, "to the commonest address of a value", top)
    for x in sorted(many, key=lambda x: -sum(n for n, t in x))[:14]:
        x.sort(reverse=True)
        print("  %-14.8g" % struct.unpack("<f" if w == 4 else "<d", im.read(x[0][1], w))[0], len(x), [(n, hex(t)) for n, t in x[:5]])
    out[w] = {hex(t): n for t, n in A[w].items()}
json.dump(out, open(in_project("runs/low/fltlit.json"), "w"))
