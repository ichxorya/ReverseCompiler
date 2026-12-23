"""voccmp.py A.jsonl B.jsonl ..: vocabulary distance (lines wanted / there) per function in several runs of vocab.py"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, sys
F = []
for p in sys.argv[1:]:
    F.append({r["addr"]: r for r in map(json.loads, open(in_project("runs/low/%s.jsonl") % p.replace(".jsonl", ""), encoding="utf-8"))})
A = [a for a in F[-1] if all(a in f for f in F)]
for a in A:
    print(a, "%4d B" % F[-1][a]["size"], "  ".join("%s %s" % (tuple(f[a]["last"]), f[a]["rows"]) for f in F))
print(len(A), "sum of the first number", [sum(f[a]["last"][0] for a in A) for f in F], "second", [sum(f[a]["last"][1] for a in A) for f in F], "code reached", [sum(f[a]["rows"] == 0 for a in A) for f in F],
      "list reached", [sum(f[a]["last"][0] == 0 for a in A) for f in F])
