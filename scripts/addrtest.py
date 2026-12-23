"""addrtest.py N SEED [MIN MAX]: variables that hold `x + C` (an address): named (as now) against written at every use, each also with the named
pointers the kept order calls for (rcsched.locks)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, re, time, collections
import rcread, rcbatch, rcsched
N, SEED = int(sys.argv[1]), int(sys.argv[2]); LO, HI = (int(x) for x in (sys.argv[3:5] or (24, 900)))
F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
F = [f for f in F if LO <= f[1] <= HI]; random.Random(SEED).shuffle(F)
ADR = re.compile(r"^(v\d+) = \(P\)\(\(s8\)(?:[av]\d+|v\d+\.o) \+ -?\d+i64\);$")
C = collections.Counter(); R = []; t0 = time.time()
for va, z in F[:N]:
    a = hex(va)
    try: s = rcread.Src(rcread.start(a))
    except Exception: continue
    V = [m.group(1) for ln in s.body for m in [ADR.match(ln)] if m]
    o, k = s, 0
    for v in V:
        q = rcread.inline(v)(o)
        if q is not None: o, k = q, k + 1
    if not k: continue
    fl = list(rcread.L0_flags(a)[0])
    r = rcbatch.run([(0, s.text(), va, z), (1, o.text(), va, z)], fl)
    d = [rcread.dist(r[0]), rcread.dist(r[1])]
    e = [x if x in (0, 1 << 20) else rcsched.settle(t, va, z, fl, 3, A=rcsched.locks)[0] for x, t in zip(d, (s, o))]
    R.append((a, z, d[0], d[1], e[0], e[1], k))
json.dump(R, open(in_project("runs/low/addrtest.json"), "w"))
n = len(R)
print(n, "of", N, "functions, %.0f s" % (time.time() - t0))
print("exact: named %d, written out %d | with locks: named %d, written out %d, either %d" % tuple(sum(r[i] == 0 for r in R) for i in (2, 3, 4, 5)) + (sum(0 in r[4:6] for r in R),) if 0 else
      "exact: named %d, written out %d | with locks: named %d, written out %d, either %d" % (tuple(sum(r[i] == 0 for r in R) for i in (2, 3, 4, 5)) + (sum(0 in r[4:6] for r in R),)))
print("rows: written out fewer %d, more %d, same %d" % (sum(r[5] < r[4] for r in R), sum(r[5] > r[4] for r in R), sum(r[5] == r[4] for r in R)))
print("only named exact:", [r[:6] for r in R if r[4] == 0 and r[5]][:12]); print("only written out exact:", [r[:6] for r in R if r[5] == 0 and r[4]][:12])
