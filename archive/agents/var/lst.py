"""lst.py [k=v ..] ADDR ..: rows of the first text of a short list (at most 100) with every rule and with each switched off"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth, traceback
OPT = ["pcopy", "stay", "reread", "field", "swaps", "tags", "truth", "hcopy", "indvar"]
def one(A, O):
    T, E = {}, {}
    for a in A:
        for k, o in O.items():
            try: t = rcread.start(a, o)
            except Exception as e:
                tb = traceback.extract_tb(e.__traceback__)[-1]; t = None; E[a, k] = "%s %s:%d" % (e, tb.filename[-9:], tb.lineno)
            if t: T.setdefault(tuple(rcread.L0_flags(a)[0]), []).append(((a, k), t, int(a, 16), rctruth.size_of(a)))
    R = {}
    for fl, B in T.items():
        X = rcbatch.run(B, list(fl))
        for k, _t, _v, _s in B: R[k] = rcread.dist(X[k]) if k in X else None
    return R, E
if __name__ == "__main__":
    A = [x for x in sys.argv[1:] if "=" not in x][:100]; b = dict(x.split("=") for x in sys.argv[1:] if "=" in x)
    O = {"new": b, "old": dict(b, **{k: "0" for k in OPT})}
    if len(A) <= 40: O.update({k: dict(b, **{k: "0"}) for k in OPT})
    R, E = one(A, O)
    print("%-13s" % "", " ".join("%6s" % k for k in O))
    for a in A: print("%-13s" % a, " ".join("%6s" % (R.get((a, k)) if R.get((a, k), 0) != 1 << 20 else "err") for k in O), *["%s: %s" % (k[1], e[:70]) for k, e in E.items() if k[0] == a][:1])
