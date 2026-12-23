"""objy.py: callee-saved order: the lifetime that has the root's register in the game becomes a one-member object"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections
import rcread, rcreg, rcbatch
C = [r for r in json.load(open(in_project("runs/low/reg_c1.json"))) if r[2].startswith(sys.argv[1])]
T = [0] * 6
for a, size, c, w, n in C[:95]:
    va, fl = int(a, 16), list(rcread.L0_flags(a)[0])
    try: t = rcread.start(a)
    except Exception: continue
    r = rcreg.study([(0, t, va, size)], fl)[0]
    if not r.get("reg") or r["root"] is None: print(a, r.get("why") or "no root"); T[5] += 1; continue
    k, _w = rcreg.reason(r); d = r["rec"]["order"][r["root"]]
    nm = lambda e: (e["sym"]["name"] or "").split("$")[0] if e else ""
    y, x = nm(r.get("y")) or nm(r.get("ny")), nm(d)
    s = rcread.Src(t); V = {}
    for key, v in (("y", y), ("x", x)):
        if v[:1] == "v" and v[1:].isdigit():
            try: o = rcread.wrapped(v)(s)
            except Exception: o = None
            if o is not None: V[key] = o.text()
    R = rcbatch.run([(q, u, va, size) for q, u in V.items()], fl) if V else {}
    D = {q: rcread.dist(R[q]) for q in V}
    T[0] += 1; T[1] += "y" in D; T[2] += D.get("y") == 0; T[3] += D.get("y", 1 << 20) < n; T[4] += D.get("x") == 0
    print(a, size, k, "y", y, "x", x, "rows", n, D)
print("functions %d, y is a variable %d, exact with object y %d, fewer rows %d, exact with object x %d, no root %d" % tuple(T))
