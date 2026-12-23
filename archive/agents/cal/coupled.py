"""coupled.py ADDR: rows after each step alone, each pair and all steps that the vocabulary walk needed, from the text the search ended with"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, itertools
import rcread, rctruth, rcbatch
P = in_project("runs/low/"); a = sys.argv[1]
rd = lambda f: {r["addr"]: r for r in map(json.loads, open(P + f, encoding="utf-8"))}
F, W = rd("far2.jsonl")[a], rd("cal_vocn.jsonl")[a]
f = list(F["flags"]) if F.get("flags") else list(rcread.L0_flags(a)[0]); va = int(a, 16); z = rctruth.size_of(a)
rows = lambda t: rcread.dist(rcbatch.run([(0, t, va, z)], f)[0])
def step(t, h):
    s = rcread.Src(t)
    for q in rcread.alternatives(s):
        if q[1] == h or q[0] + " " + str(q[1]) == h or str(q[1]).startswith(h) or h.startswith(str(q[1])):
            o = q[2](rcread.Src(t))
            if o is not None: return o.text()
    return None
H = W["how"]; print("start", rows(F["text"]), "steps", [h[:50] for h in H])
for n in range(1, len(H) + 1):
    for c in itertools.combinations(range(len(H)), n):
        t = F["text"]
        for i in c:
            t = step(t, H[i]) if t else None
        print([H[i].split(" ")[0] for i in c], rows(t) if t else "not offered here")
