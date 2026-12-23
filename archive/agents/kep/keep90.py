import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections, random
import rcread, rckeep, rcbatch
Q = json.load(open(in_project("runs/low/kep_van.json"))); random.Random(6).shuffle(Q)
C = collections.Counter(); W = collections.Counter(); M = collections.Counter(); X = 0
for q in Q[:90]:
    a, size = q[2], q[1]
    try: s = rcread.Src(rcread.start(a, {"van": "0"}))
    except Exception as e: print(a, e); continue
    T = {"": s.text()}
    for E in (17, 25, 33, 49, 64):
        for rep in (0, 1):
            for at in (0, 1): T[E, rep, at] = rckeep.objects(s, rcread.DEF, rcread.CALL, rcread.block, rcread.opens, rcread.simple, E, rep, at).text()
    U = {t: 0 for t in T.values()}
    R = rcbatch.run([(t, t, int(a, 16), size) for t in U], list(rcread.L0_flags(a)[0]))
    d = {k: rcread.dist(R[t]) for k, t in T.items()}
    X += min(d.values()) == 0
    if len(set(d.values())) > 1: print(a, size, {k: v for k, v in d.items() if v == min(d.values())} if min(d.values()) < d[""] else "worse", d[""])
    for k in d:
        if k: C[k] += d[k] == 0; W[k] += d[k] < d[""]; M[k] += d[k] > d[""]
for k in sorted(W, key=lambda k: (-C[k], -W[k])): print(k, "exact", C[k], "fewer", W[k], "more", M[k])
print("any", X)
