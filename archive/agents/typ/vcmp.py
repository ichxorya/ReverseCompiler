"""vcmp.py BEFORE AFTER [all]: two vocabulary runs: lines left per function"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
W = in_project("runs/low/")
def rd(f): return {r["addr"]: r for r in map(json.loads, open(W + f + ".jsonl")) if "want" in r}
a, b = rd(sys.argv[1]), rd(sys.argv[2]); n = lambda r: len(r["want"]) + len(r["have"])
K = [k for k in b if k in a]
print(len(K), "functions; lines left before", sum(n(a[k]) for k in K), "after", sum(n(b[k]) for k in K), "; reach 0 before", sum(n(a[k]) == 0 for k in K), "after", sum(n(b[k]) == 0 for k in K),
      "; rows 0:", sum(a[k]["rows"] == 0 for k in K), sum(b[k]["rows"] == 0 for k in K), "; better", sum(n(b[k]) < n(a[k]) for k in K), "worse", sum(n(b[k]) > n(a[k]) for k in K))
for k in K:
    if "all" in sys.argv or n(a[k]) != n(b[k]): print("  ", k, n(a[k]), "->", n(b[k]), "rows", a[k]["rows"], b[k]["rows"], "; ".join(b[k]["how"])[:160])
