"""flobase.py [FILE.jsonl ..]: sums of leftover lines over my list, per file"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import json, sys
W = in_project("runs/low/")
A = json.load(open(W + "ag_flo.json"))
def load(f):
    R = {}
    for l in open(f if "/" in f else W + f, encoding="utf-8"):
        r = json.loads(l); R[r["addr"]] = r
    return R
T = [load(f) for f in sys.argv[1:] or ["voc1.jsonl"]]
tot = [[0, 0, 0, 0, 0] for _ in T]
for a in A:
    row = [a]
    for i, R in enumerate(T):
        r = R.get(a)
        if r is None: row.append("-"); continue
        if "err" in r: row.append("ERR " + r["err"][:40]); continue
        tot[i][0] += 1; tot[i][1] += len(r["want"]); tot[i][2] += len(r["have"]); tot[i][3] += r["last"][0] == 0; tot[i][4] += r["rows"] == 0
        row.append("%d B  %s->%s w%d h%d rows %s" % (r["size"], r["first"], r["last"], len(r["want"]), len(r["have"]), r["rows"]))
    print(" | ".join(row))
for f, t in zip(sys.argv[1:] or ["voc1.jsonl"], tot):
    print(f, "functions %d want %d have %d sum %d reach0 %d exact %d" % (t[0], t[1], t[2], t[1] + t[2], t[3], t[4]))
