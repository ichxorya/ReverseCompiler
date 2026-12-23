"""xmiss.py PROJECT ADDR [opt] [rec=0]: a miss of the reader next to the truth: source, first text, differing rows, and the statements of the
first list (opt: the optimized list) where the true source and the first text differ"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, difflib
import rcext
def stmts(F): import rcil0; return rcil0.Stmts(F).text() if F else []
def ours(text, flags, va, point="GlobalOptimize:enter"):
    import rcil0, rcobj
    r = rcil0.capture(rcobj.raised(text, va), list(flags), point=point)
    return next((F for n, F in r["funcs"].items() if "rt_fn" in n and "FUN_" not in n.split("@@")[0]), None) or next(iter(r["funcs"].values()), None)
if __name__ == "__main__":
    A = [x for x in sys.argv[1:] if "=" not in x]; p, a = A[0], int(A[1], 16); key = "opt" if "opt" in A else "first"
    P = rcext.use(p, "rec=0" not in sys.argv)
    import rcread, rcbatch
    x = rcext.info(a); print(x["name"], x["size"], "B", x["kind"]); s = rcext.source(p, a); print("%s %d-%d\n%s" % s if s else "no source text")
    t = rcread.start(hex(a)); t = t[0] if isinstance(t, tuple) else t; print("---- first text"); print(t[t.rindex("\n", 0, t.index("rt_fn(")) + 1:])
    r = rcbatch.run([(0, t, a, P.sizes[a])], P.flags)[0]; print("---- rows", rcread.dist(r), (r.get("err") or "")[:200])
    for d in (r.get("diff") or [])[:12]: print("   %s | %s | %s" % (d[0], "; ".join(str(i)[:70] for i in d[1]), "; ".join(str(i)[:70] for i in d[2])))
    T = rcext.truth(p, a); print("---- truth %s, rows %s %s" % (T["name"], T["rows"], T["err"]))
    O = ours(t, P.flags, a, "GlobalOptimize:" + ("enter" if key == "first" else "leave")); L, M = stmts(T[key]), stmts(O)
    print("---- %s list: true (-) against ours (+)" % key); print("\n".join(x for x in difflib.unified_diff(L, M, lineterm="", n=2) if not x.startswith(("---", "+++"))))
