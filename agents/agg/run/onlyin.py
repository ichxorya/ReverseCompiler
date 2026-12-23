"""onlyin.py OUT [N]: machine opcodes that stand only in the game's rows or only in ours, by number of first texts (runs/low/OUT.json)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, collections
D = json.load(open(in_project("runs/low/%s.json") % sys.argv[1], encoding="utf-8")); N = int(sys.argv[2]) if len(sys.argv) > 2 else 45
G, O, E = collections.Counter(), collections.Counter(), collections.defaultdict(list)
bad = 0
for r in D:
    if r[2] in (0, None): continue
    bad += 1
    g, o = collections.Counter(), collections.Counter()
    for tag, a, b in r[4]:
        for x in a: g[(x.split() + ["?"])[1]] += 1
        for x in b: o[(x.split() + ["?"])[1]] += 1
    for k in g - o: G[k] += 1; E["G", k].append((r[2], r[0]))
    for k in o - g: O[k] += 1; E["O", k].append((r[2], r[0]))
print(len(D), "texts,", bad, "with rows")
for nm, C in (("G", G), ("O", O)):
    print("== more often in", "the game" if nm == "G" else "ours")
    for k, n in C.most_common(N): print("%5d %-10s %s" % (n, k, " ".join("%s:%d" % (a, r) for r, a in sorted(E[nm, k])[:7])))
