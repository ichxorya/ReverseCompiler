"""smoke.py LIST: first text and every alternative of it built (no compile): exceptions and counts by kind"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections, traceback
import rcread
A = json.load(open(sys.argv[1])); C = collections.Counter(); E = collections.Counter()
for a in A:
    a = a if isinstance(a, str) else a[0]
    try:
        s = rcread.Src(rcread.start(a, {}))
        M = rcread.alternatives(s)
    except Exception as e:
        E["%s %s" % (type(e).__name__, str(e)[:60])] += 1; print(a, "first", type(e).__name__, str(e)[:80]); continue
    for k, n, f in M:
        try:
            C[k, "text" if f(s) else "none"] += 1
        except Exception as e:
            E[k, type(e).__name__, str(e)[:50]] += 1
            if E[k, type(e).__name__, str(e)[:50]] == 1: print(a, k, n[:60], traceback.format_exc()[-300:])
print(E); print({k: v for k, v in sorted(C.items()) if k[0] in ("type", "own", "behind", "choice", "sign")})
