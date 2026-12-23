"""crosstest.py N SEED [MIN MAX]: the inverse of FgCrossJumpRemove on every place it fits: rows of the first text without it
(0), with it behind the compare only ("") and everywhere ("all"); grouped by where the assignment stands"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, collections
import rcfn, rclow, rcread, rcbatch
LO, HI = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (20, 900)
F = [f for f in json.load(open(in_project("local/f4check/function_index.json"), encoding="utf-8"))["functions"] if LO <= f["size"] <= HI]
random.seed(int(sys.argv[2])); F = random.sample(F, min(len(F), int(sys.argv[1])))
C, E, n = collections.Counter(), collections.defaultdict(list), 0
for f in F:
    a, z = f["address"], f["size"]
    try:
        X = rcfn.Fn(int(a, 16), z)
    except Exception:
        continue
    L = rclow.Lift.__new__(rclow.Lift)
    L.opts, L.fn, L.ins, L.B0 = {"cross": "all"}, X, X.ins, {b.idx: b for b in X.blocks}
    try: P = L.crossed()
    except Exception as e: C["error " + type(e).__name__] += 1; continue
    if not P: continue
    n += 1
    W = set()
    for i, (h, first) in P.items():
        j = L.B0[i].end - 1; c = next(k for k in range(j - 1, L.B0[i].start - 1, -1) if X.ins[k].mn in L.SETS)
        W.add(("behind" if h > c else "in front, next to it" if h == c - 1 else "in front") + ("" if first else ", second arm"))
    key = (" + ".join(sorted(W)), "eh" if X.eh else "")
    T = {}
    for o in ("0", "", "all"):
        try: T[o] = rcread.start(a, {"cross": o} if o else {})
        except Exception as e: T[o] = None
    fl = list(rcread.L0_flags(a)[0])
    R = rcbatch.run([(o, t, int(a, 16), z) for o, t in T.items() if t], fl)
    v = tuple(R[o].get("rows") if o in R else None for o in ("0", "", "all"))
    C[key + ("functions",)] += 1
    for o, x in zip(("without", "behind only", "all"), v): C[key + ("exact " + o,)] += x == 0
    k2 = "all better" if v[2] is not None and (v[0] is None or v[2] < v[0]) else "all worse" if v[0] is not None and (v[2] is None or v[2] > v[0]) else "same"
    C[key + (k2,)] += 1
    if len(E[key + (k2,)]) < 7: E[key + (k2,)].append("%s:%s/%s/%s" % ((a,) + v))
print(len(F), "functions,", n, "with a place")
for k, v in sorted(C.items(), key=str): print("%5d  %s   %s" % (v, " | ".join(k) if isinstance(k, tuple) else k, " ".join(E.get(k, []))))
