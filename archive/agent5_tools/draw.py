"""census draw: python draw.py POOL [N]  -> the first N non-exact (status ok, rows > 0) functions of the v14c record
in random.Random(41).sample(sorted, len) order whose truth verifies at 0 rows (rctruth.verified); replacements counted"""
from rcpath import in_project  # noqa: E402
import sys, json, random
import rctruth
pool = sys.argv[1]; N = int(sys.argv[2]) if len(sys.argv) > 2 else 10
R = [json.loads(l) for l in open(in_project("runs/rcbench_%s_v14c.jsonl") % pool, encoding="utf-8") if l.strip()]
ne = sorted(r["addr"] for r in R if r["status"] == "ok" and (r.get("best_rows") or 0) > 0)
other = [(r["addr"], r["status"]) for r in R if r["status"] not in ("ok",)]
order = random.Random(41).sample(ne, len(ne))
take, rep = [], []
by = {r["addr"]: r for r in R}
for a in order:
    if len(take) >= N:
        break
    v = rctruth.verified(a)
    if v:
        take.append(a)
        print("TAKE %s size %s rows %s | %s %s" % (a, by[a]["size"], by[a]["best_rows"], v["origin"], " ".join(v["flags"])))
    else:
        rep.append(a)
        print("REPL %s size %s rows %s (no verified text)" % (a, by[a]["size"], by[a]["best_rows"]))
print("pool %s: non-exact with a reader text %d, not ok %d %s; taken %d, replaced %d" % (
    pool, len(ne), len(other), sorted(set(s for _a, s in other)), len(take), len(rep)))
json.dump({"take": take, "replaced": rep}, open(in_project("runs/census/draw_%s.json") % pool, "w"))
