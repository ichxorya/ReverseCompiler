"""srsum.py FILE.jsonl: what the retype sweep over random misses found"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections
R = [json.loads(l) for l in open(in_project("runs/low/%s.jsonl") % sys.argv[1])]
print(len(R), "functions,", sum(bool(r["rows"]) for r in R), "missed;", sum(r.get("n", 0) for r in R), "texts,", sum(r.get("bad", 0) for r in R), "do not compile")
L = [r for r in R if r.get("low")]; print(len(L), "functions with a lowering change;", sum(any(x[3] == 0 for x in r["low"]) for r in L), "exact by one change")
C = collections.Counter(); E = collections.defaultdict(list)
for r in L:
    b = {}
    for v, a, z, n in r["low"]: b.setdefault((a, z), []).append(n)
    for k, n in b.items(): C[k] += 1; E[k].append((min(n), r["rows"], r["addr"]))
for k, c in C.most_common(40): print("%4d %s -> %s   %s" % (c, k[0], k[1], " ".join("%s:%d>%d" % (a, r, n) for n, r, a in sorted(E[k])[:8])))
print("exact:", " ".join("%s(%s %s>%s)" % (r["addr"], *[x for x in r["low"] if x[3] == 0][0][:3]) for r in L if any(x[3] == 0 for x in r["low"])))
