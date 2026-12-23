"""blame.py LIST.json OLD.json: which of the options makes the first text worse than it was: rows with each option off alone, with all off, and with the old flags"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, os, collections
import rcread, rcbatch, rcbench, rctruth, rclow, rccmp, rceh
O = ["fcmp", "fret", "fcall", "flit", "fsub", "fobj", "fld", "vec", "split", "xleft", "fabs"]
A = json.load(open(sys.argv[1])); old = json.load(open(sys.argv[2]))
J = collections.defaultdict(list); T = {}
def flags(a, mode):
    if mode is None: os.environ.pop("RC_FPMODE", None)
    else: os.environ["RC_FPMODE"] = mode
    return rcread.L0_flags(a)
for a in A:
    os.environ.pop("RC_FPMODE", None); T[a] = {}
    F = {"new": flags(a, None), "old": flags(a, "0")}
    os.environ.pop("RC_FPMODE", None)
    for n, o in [("as it is", {})] + [(k + "=0", {k: "0"}) for k in O] + [("all off", {k: "0" for k in O})]:
        try: t = rcread.start(a, o); t = t[0] if isinstance(t, tuple) else t
        except Exception as e: T[a][n] = "!" + type(e).__name__; continue
        for w, fs in F.items():
            for i, f in enumerate(fs): J[tuple(f)].append(((a, n, w, i), t, int(a, 16), rctruth.size_of(a)))
R = {}
for f, L in J.items():
    for i in range(0, len(L), 300): R.update({k: rcread.dist(r) for k, r in rcbatch.run(L[i:i + 300], list(f)).items()})
for a in A:
    g = lambda n, w: min([v for (x, m, y, _i), v in R.items() if x == a and m == n and y == w] or [-1])
    b = g("as it is", "new")
    print(a, "%4d B was %s now %s | all off %s, old flags too %s | old flags alone %s |" % (rctruth.size_of(a), old[a], b, g("all off", "new"), g("all off", "old"), g("as it is", "old")),
          " ".join("%s:%s" % (k, g(k + "=0", "new")) for k in O if g(k + "=0", "new") != b), "| flags new", [x for f in flags(a, None) for x in f if "fp" in x], "old", [x for f in flags(a, "0") for x in f if "fp" in x])
