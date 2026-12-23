"""ehwhy.py OUT [N]: exception functions of a first-text run: why the text could not be written with objects, and the rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, collections
import rceh, rcread, rcobj
if __name__ == "__main__":
    R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); P = json.load(open(in_project("data/ehparent.json")))
    C = collections.defaultdict(collections.Counter); E = collections.defaultdict(list)
    for a, size, n, err, d in R:
        va = int(a, 16)
        if a in P or not rceh.info(va): continue
        try: t = rcread.start(a)
        except Exception as e: C["no text: %s" % str(e)[:60]]["none"] += 1; E["no text: %s" % str(e)[:60]].append((a, size, n)); continue
        rcobj.raised(t, va); w = rcobj.WHY.get(va) or "RAISED"
        C[w]["exact" if n == 0 else "1-8" if n and n < 9 else "more"] += 1; E[w].append((a, size, n))
    for k in sorted(C, key=lambda k: -sum(C[k].values())): print("%-42s %4d %s  %s" % (k, sum(C[k].values()), dict(C[k]), " ".join("%s:%s:%s" % x for x in sorted(E[k], key=lambda x: x[1])[:9])))
