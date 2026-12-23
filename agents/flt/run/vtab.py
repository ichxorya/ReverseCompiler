"""vtab.py FILE.json (out= of flmulti): one line per function: rows of the first text and of every option"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rctruth
d = json.load(open(sys.argv[1] if sys.argv[1].endswith(".json") else "runs/low/%s.json" % sys.argv[1])); O = d["opts"]
f = lambda x: "err" if x is None or x > 1 << 19 else str(x)
print("%-13s %5s  %6s  %s" % ("", "size", "first", " ".join("%7s" % o for o in O)))
S = [0] * (len(O) + 2)
for a, r in sorted(d["D"].items(), key=lambda t: min(x if x is not None else 1 << 20 for x in t[1])):
    print("%-13s %5d  %6s  %s" % (a, rctruth.size_of(a), f(r[0]), " ".join("%7s" % ("." if x == r[0] else f(x)) for x in r[1:])))
    for k, x in enumerate(r): S[k] += x == 0
    S[-1] += min(x if x is not None else 1 << 20 for x in r) == 0
print("exact", S[:-1], "with the best option", S[-1])
b = lambda r: min(x if x is not None else 1 << 20 for x in r)
print("best option has fewer rows than the first text: %d, sum of rows first %d, best %d" % (sum(b(r) < (r[0] if r[0] is not None else 1 << 20) for r in d["D"].values()),
      sum(min(r[0] or 0, 999) for r in d["D"].values()), sum(min(b(r), 999) for r in d["D"].values())))
