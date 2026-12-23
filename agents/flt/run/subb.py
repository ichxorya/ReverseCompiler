"""subb.py TAGS ADDR < variants (block = name line + lines `old ==> new` (\\n = line break), empty line between): on the best stored text of the runs"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rcbatch, rctruth
P = in_project("runs/low/"); a = sys.argv[2]; B = None
for t in sys.argv[1].split(","):
    for l in open(P + t + ".jsonl" if not t.startswith("rcbench") else in_project("runs/") + t + ".jsonl"):
        if a in l[:60]:
            r = json.loads(l); r["rows"] = r.get("rows", r.get("best_rows")); r["flags"] = r.get("flags") or r.get("best_flags")
            if r["addr"] == a and r.get("text") and (B is None or r["rows"] < B["rows"]): B = r
va, n = int(a, 16), rctruth.size_of(a); T = {"base": B["text"]}
for b in sys.stdin.read().strip("\n").split("\n\n"):
    L = b.split("\n"); t = T["base"]
    if L[0].startswith("+"):                                  # +NAME of an earlier variant
        nm, _s, base = L[0][1:].partition(" on "); t = T[base]; L[0] = nm
    for x in L[1:]:
        o, _s, w = x.partition(" ==> "); o, w = o.replace("\\n", "\n"), w.replace("\\n", "\n")
        if t.count(o) < 1: print(L[0], "NOT FOUND", o[:80]); continue
        t = t.replace(o, w, 1)
    T[L[0]] = t
R = rcbatch.run([(k, t, va, n) for k, t in T.items()], B["flags"])
for k in T:
    r = R[k]; print("%-26s rows %s %s" % (k, r.get("rows"), (r.get("err") or "")[-200:].replace("\n", " ")))
    if "diff" in sys.argv and k != "base":
        for d in (r.get("diff") or [])[:10]: print("     G %s\n     O %s" % (["%s %s" % (x.mn, x.ops) for x in d[1]][:7], ["%s %s" % (x.mn, x.ops) for x in d[2]][:7]))
