"""aggcen.py [N]: which aggregate / vector patterns occur in the 8,000 random functions of first5.json, and how many of these the first text misses"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections, time
from pathlib import Path
import rcfn
R = json.load(open(in_project("runs/low/first5.json")))
N = int(sys.argv[1]) if len(sys.argv) > 1 else len(R)
C, M, E = collections.Counter(), collections.Counter(), collections.defaultdict(list)
t0 = time.time()
XL = re.compile(r"^(xmm\d+), xmmword ptr \[(.*)\]$"); XS = re.compile(r"^xmmword ptr \[(.*)\], (xmm\d+)$")
IL = re.compile(r"^([a-z0-9]+), (d|q)word ptr \[(.*)\]$"); IS = re.compile(r"^(d|q)word ptr \[(.*)\], ([a-z0-9]+)$")
def off(e):
    m = re.match(r"^(\w+)(?: ([+-]) (0x[0-9a-f]+|\d+))?$", e)
    return (m.group(1), int(m.group(3) or "0", 0) * (-1 if m.group(2) == "-" else 1)) if m else None
for r in R[:N]:
    a, size, rows = r[0], r[1], r[2]
    if rows is None: continue
    try: F = rcfn.Fn(int(a, 16), size)
    except Exception: continue
    I = [(i.mn, i.text[len(i.mn):].strip()) for i in F.ins]
    K = set()
    pairs = []                                   # vector copies: (load index, store index, reg, src, dst, mn)
    last = {}
    ints = []
    for k, (mn, ops) in enumerate(I):
        if mn in ("movaps", "movups", "movdqa", "movdqu"):
            m = XL.match(ops)
            if m: last[m.group(1)] = (k, m.group(2), mn); continue
            m = XS.match(ops)
            if m and m.group(2) in last:
                l = last.pop(m.group(2)); pairs.append((l[0], k, m.group(2), l[1], m.group(1), l[2] + "/" + mn))
                continue
        if mn == "mov":
            m = IL.match(ops)
            if m and m.group(1) not in m.group(3): last[m.group(1)] = (k, m.group(3), m.group(2)); continue
            m = IS.match(ops)
            if m and m.group(3) in last and last[m.group(3)][2] == m.group(1):
                l = last.pop(m.group(3)); ints.append((l[0], k, m.group(3), l[1], m.group(2), m.group(1)))
                continue
            if re.match(r"^dword ptr \[rsp \+ 0x[0-9a-f]+\], 1$", ops): K.add("flag1")
        for x in re.findall(r"\b(?:xmm\d+|r[a-z0-9]+|e[a-z]+)\b", ops):
            last.pop(x, None)
        if mn == "call": last.clear()
    if pairs:
        K.add("vec copy")
        for p in pairs: K.add("vec " + p[5])
        n = sum(1 for p, q in zip(pairs, pairs[1:]) if q[0] - p[1] <= 2)
        if n:
            K.add("vec copies near")
            same = sum(1 for p, q in zip(pairs, pairs[1:]) if q[0] - p[1] <= 2 and p[2] == q[2])
            K.add("vec near same reg" if same == n else "vec near other reg" if same == 0 else "vec near mixed")
    for w, z in (("d", 4), ("q", 8)):
        L = [p for p in ints if p[5] == w]
        run = best = 1 if L else 0
        for p, q in zip(L, L[1:]):
            x, y, u, v = off(p[3]), off(q[3]), off(p[4]), off(q[4])
            if x and y and u and v and x[0] == y[0] and u[0] == v[0] and y[1] - x[1] == z and v[1] - u[1] == z: run += 1
            else: run = 1
            best = max(best, run)
        if best > 1: K.add("%s run %s" % (w, best if best < 5 else "5+"))
    for k in K:
        C[k] += 1; M[k] += rows > 0
        if rows > 0: E[k].append((size, a, rows))
print("%d functions, %.0f s" % (N, time.time() - t0))
for k, n in C.most_common():
    print("%-22s %5d  missed %4d  %s" % (k, n, M[k], " ".join("%s/%d" % (x[1], x[2]) for x in sorted(E[k])[:7])))
json.dump({k: [x[1] for x in sorted(v)] for k, v in E.items()}, open(in_project("runs/low/agg_cen.json"), "w"))
