"""python kinds.py OLD NEW [samples..]: functions whose NEW best_opts use each new site kind, rows OLD -> NEW"""
from rcpath import in_project  # noqa: E402
import sys, json
R = in_project("runs/")
old, new = sys.argv[1], sys.argv[2]
S = sys.argv[3:] or ["11", "23", "g41a", "g41b", "g41c", "g41d", "g41e"]
NEW = ("asgtop", "asglate", "xrepeat", "parmweb", "callinline", "accum", "retelem", "boolvar", "sel2", "splitcall")
out = {k: [] for k in NEW}
for s in S:
    a = {json.loads(l)["addr"]: json.loads(l) for l in open(R + "rcbench_%s_%s.jsonl" % (s, old))}
    b = {json.loads(l)["addr"]: json.loads(l) for l in open(R + "rcbench_%s_%s.jsonl" % (s, new))}
    for k, r in b.items():
        fl = [f[0] for f in (r.get("best_opts") or {}).get("flip", [])]
        for kind in set(fl) & set(NEW):
            out[kind].append((s, k, a.get(k, {}).get("best_rows"), r.get("best_rows")))
for kind, l in out.items():
    ex = sum(1 for _s, _k, x, y in l if y == 0 and x != 0)
    print("%-10s %2d functions, rows %s, new exact %d" % (kind, len(l), " ".join("%s:%s->%s" % (s, x, y) for s, _k, x, y in l), ex))
