"""truthtest.py PER SEED [PROJECT ..]: rcext.truth on PER random functions with own source per project"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, random, time, json
import rcext, rcil0
PS = sys.argv[3:] or rcext.PROJECTS; out = []
for p in PS:
    F = [f for f in rcext.functions(p, ("own",)) if 60 <= f[1] <= 600]; random.Random(int(sys.argv[2])).shuffle(F)
    for a, n, nm in F[:int(sys.argv[1])]:
        t0 = time.time()
        try: t = rcext.truth(p, a)
        except Exception as e: print(p, hex(a), nm[:50], "EXC", type(e).__name__, str(e)[:200]); continue
        s = rcext.source(p, a); S = [rcil0.Stmts(t[k]).text() if t[k] else None for k in ("first", "opt")]
        print("%-11s %x %4d %-44s rows %s first %s opt %s source %s  %.0fs %s" % (p, a, n, nm[:44], t["rows"], S[0] and len(S[0]), S[1] and len(S[1]), s and "%d-%d" % s[1:3], time.time() - t0, t["err"][-200:]), flush=True)
        out.append((p, a, n, nm, t["rows"], S, s))
json.dump(out, open(in_project("runs/low/ext_truth.json"), "w"))
