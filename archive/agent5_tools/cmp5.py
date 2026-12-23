"""compare two saved benchmark versions over all samples: python cmp5.py v14c v14d [samples...]"""
from rcpath import in_project  # noqa: E402
import sys, json
R = in_project("runs/")
old, new = sys.argv[1], sys.argv[2]
SAMPLES = sys.argv[3:] or ["g41a", "g41b", "g41c", "g41d", "g41e", "11", "23", "m41a", "m41b", "t41c", "t41d", "t41e"]
def load(s, v):
    return {json.loads(l)["addr"]: json.loads(l) for l in open(R + "rcbench_%s_%s.jsonl" % (s, v), encoding="utf-8") if l.strip()}
ex = lambda r: r.get("status") == "ok" and r.get("best_rows") == 0
ok = lambda a, b, k: k in b and a[k].get("status") == b[k].get("status") == "ok"
G = L = TA = TB = 0
for s in SAMPLES:
    try: a, b = load(s, old), load(s, new)
    except FileNotFoundError as e: print(s, "missing", e.filename); continue
    ea = {k for k, r in a.items() if ex(r)}; eb = {k for k, r in b.items() if ex(r)}
    ra = sum((a[k].get("best_rows") or 0) for k in a if ok(a, b, k)); rb = sum((b[k].get("best_rows") or 0) for k in a if ok(a, b, k))
    better = sum(1 for k in a if ok(a, b, k) and (b[k].get("best_rows") or 0) < (a[k].get("best_rows") or 0))
    worse = sum(1 for k in a if ok(a, b, k) and (b[k].get("best_rows") or 0) > (a[k].get("best_rows") or 0))
    st = sum(1 for k in a if k in b and a[k].get("status") != b[k].get("status"))
    ta = sum(r.get("tried") or 0 for r in a.values()); tb = sum(r.get("tried") or 0 for r in b.values())
    TA += ta; TB += tb
    print("%-5s n %3d exact %s %3d -> %s %3d gained %s lost %s | rows %5d -> %5d | better %d worse %d | status changed %d | compiles %d -> %d" % (
        s, len(b), old, len(ea), new, len(eb), sorted(eb - ea), sorted(ea - eb), ra, rb, better, worse, st, ta, tb))
    G += len(eb - ea); L += len(ea - eb)
print("total gained %d lost %d | compiles %d -> %d" % (G, L, TA, TB))
