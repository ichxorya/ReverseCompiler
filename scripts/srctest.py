"""srctest.py N SEED: how many functions of each project have a source text, by kind"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, random, collections, time
import rcext
N, seed = int(sys.argv[1]), int(sys.argv[2])
for p in rcext.PROJECTS:
    F = [f for f in rcext.functions(p) if 24 <= f[1] <= 900]; tot = collections.Counter(rcext.info(f[0])["kind"] for f in random.Random(1).sample(F, min(len(F), 2000)))
    random.Random(seed).shuffle(F); C, bad, t0 = collections.Counter(), [], time.time()
    for a, n, nm in F[:N]:
        k = rcext.info(a)["kind"]; s = rcext.source(p, a); C[k, bool(s)] += 1
        if k == "own" and not s: bad.append((hex(a), nm[:60], rcext.info(a)["file"][-40:], rcext.info(a)["line"]))
    print("%-12s %6d in range; kinds %s; source found: %s  %.1fs" % (p, len(F), dict(tot), {"%s %s" % (k, "yes" if y else "no"): v for (k, y), v in sorted(C.items())}, time.time() - t0)); print("     ", bad[:3])
