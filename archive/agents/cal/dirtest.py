"""dirtest.py LIST.json secs=: how often the allocator's first different decision names a parameter whose handing on (or not) could be the reason,
and what the text with that argument count gives.  Classes of the root over all functions with a choice of the argument count"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, re, collections
import rcread, rctruth, rcreg, rcbatch, rccall
A = json.load(open(in_project("") + sys.argv[1])); A = [a if isinstance(a, str) else a[0] for a in A]
S = float(dict(x.split("=") for x in sys.argv[2:] if "=" in x).get("secs", 90)); t0 = time.time()
C = collections.Counter(); hit = []; n = 0
for a in A:
    if time.time() - t0 > S: break
    try:
        t = rcread.start(a); f = list(rcread.L0_flags(a)[0]); z = rctruth.size_of(a); va = int(a, 16)
        M = rccall.arities(rcread.Src(t))
        if not M: C["no choice"] += 1; continue
        n += 1
        rep = rcreg.study([(0, t, va, z)], f)[0]
        if not rep.get("reg"): C[rep.get("why")] += 1; continue
        if rep["root"] is None: C["no root"] += 1; continue
        c, _ = rcreg.reason(rep)
        nm = lambda s: ((s or {}).get("name") or "").split("$")[0]
        r = nm(rep["rec"]["order"][rep["root"]].get("sym")); y = nm((rep.get("y") or {}).get("sym"))
        C["class " + c.split(" ")[0]] += 1
        pr = [m for m in M if (re.match(r"a\d$", y) and m[2] > m[1] and m[2] == int(y[1:]) + 1) or (re.match(r"a\d$", r) and m[2] < m[1] and m[2] == int(r[1:]))]
        base = rep["rows"]
        for m in pr:
            o = rccall.arity(m)(rcread.Src(t))
            if o is None: continue
            d = rcread.dist(rcbatch.run([(0, o.text(), va, z)], f)[0])
            hit.append((a, c, r, y, m, base, d))
    except Exception as e:
        C["error " + type(e).__name__] += 1
print("%d with a choice, %.0f s" % (n, time.time() - t0), dict(C))
print("proposed %d, fewer rows %d, exact %d, more %d" % (len(hit), sum(h[6] < h[5] for h in hit), sum(h[6] == 0 for h in hit), sum(h[6] > h[5] for h in hit)))
for h in hit: print(h)
