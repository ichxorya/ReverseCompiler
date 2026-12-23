"""aggrv.py N SEED | @LIST: functions whose text the rule for objects returned by value changes: kind of evidence, rows with and without"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random
import rclow, rcread, rcbatch, rctruth
FORCE = "force" in sys.argv
if sys.argv[1][0] == "@": A = json.load(open(sys.argv[1][1:]))
else:
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    F = [f for f in F if 24 <= f[1] <= 900]; random.Random(int(sys.argv[2])).shuffle(F); A = [hex(a) for a, z in F[:int(sys.argv[1])]]
S = []
for a in A:
    try:
        L = rclow.Lift(a, {})
        if L.rv is None and not FORCE: continue
        x, y = rcread.start(a, {"rv": "1"} if FORCE else None), rcread.start(a, {"rv": "0"})
        if FORCE: L = rclow.Lift(a, {"rv": "1"})
        if L.rv is None: continue
    except Exception as e: continue
    if x == y: continue
    z = rctruth.size_of(a); r = rcbatch.run([(0, x, int(a, 16), z), (1, y, int(a, 16), z)], list(rcread.L0_flags(a)[0]))
    d = [rcread.dist(r[i]) for i in (0, 1)]; S.append(a)
    print(a, z, "a%d" % L.rv, "record" if L.rvsure else "", "over %d" % L.rvover, "out" if L.rvout else "", "with", d[0], "without", d[1], "" if d[0] == d[1] else "BETTER" if d[0] < d[1] else "WORSE", str(r[0].get("err") or "")[:100])
json.dump(S, open(in_project("runs/low/agg_rv77.json"), "w"))
