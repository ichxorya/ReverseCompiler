"""sub.py TAG ADDR: reads variants from stdin: blocks 'NAME' / lines 'old ==> new' (regex off), separated by empty lines; compiles all"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rcbatch
tag, a = sys.argv[1:3]
r = next(x for x in map(json.loads, open(in_project("runs/low/%s.jsonl") % tag, encoding="utf-8")) if x["addr"] == a)
t = r["text"]; Q = [("-", t)]
for b in sys.stdin.read().replace("\r", "").strip().split("\n\n"):
    L = b.split("\n"); x = t
    for l in L[1:]:
        o, n = l.split(" ==> ") if " ==> " in l else (l.replace(" ==>", ""), "")
        o, n = o.replace("\\n", "\n"), n.replace("\\n", "\n")
        if o not in x: print("NOT FOUND in", L[0], ":", o[:80]); continue
        x = x.replace(o, n, 1)
    Q.append((L[0], x))
R = rcbatch.run([(k, x, int(a, 16), r["size"]) for k, x in Q], [f for f in r["flags"] if f != "/TC"])
s = lambda i: str(i).split(" ", 1)[1][:60]
for k, _x in Q:
    e = R[k]
    print("%-22s rows %s %s" % (k, e.get("rows"), (e.get("err") or "")[:200]))
    for d in (e.get("diff") or [])[:4]: print("      G", [s(i) for i in d[1]][:6], " O", [s(i) for i in d[2]][:6])
