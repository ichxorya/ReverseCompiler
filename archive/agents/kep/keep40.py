import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections, random
from trykeep import f
Q = json.load(open(in_project("runs/low/kep_van.json"))); random.Random(5).shuffle(Q)
C = collections.Counter(); W = collections.Counter(); M = collections.Counter()
for q in Q[:40]:
    a, s, d = f((q[2], q[1]))
    if "" not in d: print(a, d); continue
    b = min(d.values()); print(a, s, d[""], b, [k for k in d if d[k] == b][:4])
    for k in d:
        if k: C[k] += d[k] == 0; W[k] += d[k] < d[""]; M[k] += d[k] > d[""]
for k in sorted(W, key=lambda k: (-C[k], -W[k])): print(k, "exact", C[k], "fewer", W[k], "more", M[k])
