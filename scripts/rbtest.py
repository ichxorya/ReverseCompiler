"""rbtest.py OUT : functions of a stored run whose result is handed over as `movzx eax, r8`: rows with and without the byte result,
next to how the return is reached (ways into it, instructions behind the movzx, constants among the values)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json
import sys

import rcbatch
import rclow
import rcread

L0 = json.load(open(in_project("runs/low/%s.json") % sys.argv[1], encoding="utf-8"))
T, info = [], {}
for a, size, *_ in L0:
    try:
        L = rclow.Lift(a, {})
        if not getattr(L, "retbytes", 0) and not L.retbyte():
            continue
        x, y = rclow.text(a, {}, L), rclow.text(a, {"rb": "0"}, rclow.Lift(a, {"rb": "0"}))
    except Exception as e:
        continue
    if x == y:
        continue
    fl = list(rcread.L0_flags(a)[0])
    way = []
    for b in L.fn.blocks:
        if L.ins[b.end - 1].mn == "ret":
            way.append((len(b.pred), b.end - b.start))
    info[a] = size, way
    T.append((tuple(fl), a, x, y, int(a, 16), size))
R = {}
for fl in {t[0] for t in T}:
    G = [t for t in T if t[0] == fl]
    R.update(rcbatch.run([((t[1], n), t[2 + n], t[4], t[5]) for t in G for n in (0, 1)], list(fl)))
out = []
for a, (size, way) in info.items():
    r = [R.get((a, n), {}).get("rows") for n in (0, 1)]
    out.append((r[0] is not None and r[1] is not None and (r[0] > r[1]) - (r[0] < r[1]), way, a, size, r))
for o in sorted(out, key=lambda o: (o[0], str(o[1]))):
    print("%2s ways,len of returns %-34s %s %4d rows byte %s wide %s" % (o[0], str(o[1])[:34], o[2], o[3], o[4][0], o[4][1]))
print(len(out), "byte better", sum(o[0] == -1 for o in out), "wide better", sum(o[0] == 1 for o in out))
