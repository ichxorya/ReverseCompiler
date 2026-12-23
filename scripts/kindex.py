"""kindex.py KIND [N]: solved functions whose last chain uses KIND, shortest chains first"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, sys
seen = {}
for p in ["rcbench_g41%s_nr2.jsonl" % c for c in "abcde"] + ["low/%s.jsonl" % p for p in ("r13p", "long1", "fit1", "mem1", "starts1", "vol1")]:
    try:
        for l in open(in_project("runs/") + p, encoding="utf-8"):
            r = json.loads(l)
            if r.get("rows", r.get("best_rows")) == 0 and r.get("log"): seen[r["addr"]] = r
    except FileNotFoundError: pass
K = sys.argv[1]; n = int(sys.argv[2]) if len(sys.argv) > 2 else 12
Q = [(len(r["log"][-1][2]), r.get("low") or 0, a, r["size"], r["log"][-1][2], r.get("how")) for a, r in seen.items() if any(x.startswith(K) for x in r["log"][-1][2])]
for q in sorted(Q, key=lambda q: q[:3])[:n]: print(q[2], q[3], "low", q[1], q[5], " ; ".join(x[:70] for x in q[4]))
