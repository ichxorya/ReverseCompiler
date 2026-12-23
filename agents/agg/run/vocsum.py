"""vocsum.py FILE.jsonl [N]: the lines the vocabulary test could not make, by form: number of functions, lines, examples"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections
R = {}
for l in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(l); R[r["addr"]] = r
R = list(R.values()); N = int(sys.argv[2]) if len(sys.argv) > 2 else 60
ok = [r for r in R if "err" not in r]
print(len(R), "functions, no list", len(R) - len(ok), "| exact", sum(r["ok"] and r["rows"] == 0 for r in ok), "| list reached", sum(tuple(r["last"]) == (0, 0) or r["last"][0] == 0 for r in ok),
      "| list reached, code not", sum(r["last"][0] == 0 and r["rows"] != 0 for r in ok))
print("lines left:", collections.Counter(min(r["last"][0], 40) // 5 * 5 for r in ok))
def shape(x):
    x = re.sub(r"#f[0-9a-f]{16}", "#f", x); x = re.sub(r"#-?\d+", "#c", x); x = re.sub(r"P\d+", "V", x)
    x = re.sub(r"\bin_(\w+)", r"in_\1", x)
    return re.sub(r"\(\(V:8 \+ #c\)\)", "(V:8 + #c)", x)
for k in ("want", "have"):
    F, E = collections.defaultdict(set), {}
    for r in ok:
        for x in r[k]:
            s = shape(x); F[s].add(r["addr"]); E.setdefault(s, (x, r["addr"]))
    print("==", k)
    for s, a in sorted(F.items(), key=lambda q: -len(q[1]))[:N]:
        print("%4d  %-100s %s" % (len(a), s[:100], " ".join(sorted(a)[:3])))
