"""onesum.py: the whole reader over the list (cal_onen1..3) against far2 (stored) and, where it was run, against the unchanged base (cal_onebase*)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import json, os, glob
P = in_project("runs/low/")
rd = lambda f: {r["addr"]: r for r in map(json.loads, open(P + f, encoding="utf-8"))} if os.path.exists(P + f) else {}
F = rd("far2.jsonl"); N = {}; B = {}
for i in (1, 2, 3): N.update(rd("cal_onen%d.jsonl" % i))
for f in sorted(glob.glob(P + "cal_onebase*.jsonl")): B.update(rd(os.path.basename(f)))
print(len(N), "functions; rows far2", sum(F[a]["rows"] for a in N), "now", sum(N[a]["rows"] for a in N), "exact", sum(F[a]["rows"] == 0 for a in N), "->", sum(N[a]["rows"] == 0 for a in N))
D = [a for a in N if N[a]["rows"] != F[a]["rows"]]
for a in D: print("  ", a, "far2", F[a]["rows"], "base", B.get(a, {}).get("rows", "not run"), "now", N[a]["rows"])
K = [a for a in D if a in B]
print("against the base:", "newly exact", [a for a in K if N[a]["rows"] == 0 < B[a]["rows"]], "fewer", [(a, B[a]["rows"], N[a]["rows"]) for a in K if 0 < N[a]["rows"] < B[a]["rows"]], "worse", [(a, B[a]["rows"], N[a]["rows"]) for a in K if N[a]["rows"] > B[a]["rows"]])
