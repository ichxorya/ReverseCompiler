"""plainname.py FILE.jsonl: exact texts whose log keeps an ADDRESS in a variable: rows without the `v = v ? v : v;` line"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re
import rcbatch, rcread, rctruth
n = 0
for l in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(l)
    if r.get("rows") != 0 or not r.get("text"): continue
    t = r["text"]
    K = [m for m in re.finditer(r"^ *(v\d+) = \1 \? \1 : \1;\n", t, re.M)]
    if not K: continue
    fl = r["flags"].split() if isinstance(r["flags"], str) else list(r["flags"])
    T = [("all", re.sub(r"^ *(v\d+) = \1 \? \1 : \1;\n", "", t, flags=re.M))]
    for m in K: T.append((m.group(1), t[:m.start()] + t[m.end():]))
    R = rcbatch.run([(k, x, int(r["addr"], 16), r["size"]) for k, x in T], fl)
    n += 1
    print(r["addr"], r["size"], "| without all:", R["all"].get("rows"), "|", " ".join("%s:%s" % (k, R[k].get("rows")) for k, _ in T[1:]), "|", "; ".join(re.findall(r"auto (?:%s) = [^\n]*" % "|".join(m.group(1) for m in K), t))[:150])
print(n)
