"""firstrows.py LIST.json MAX [pat=REGEX] [show=N]: first text of each function: rows; with pat only the rows whose instructions match it"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re, time
import rclow, rcread, rcbatch, rctruth
A = json.load(open(sys.argv[1])); o = dict(x.split("=", 1) for x in sys.argv[3:] if "=" in x); A = A[int(o.get("from", 0)):][:int(sys.argv[2])]
t0 = time.time(); n = e = 0; H = []
f = lambda i: "%x %s %s" % (i.addr & 0xffff, i.mn, i.ops)
for a in A:
    try:
        t = rcread.start(a, {}); t = t[0] if isinstance(t, tuple) else t
        r = rcbatch.run([(1, t, int(a, 16), rctruth.size_of(a))], list(rcread.L0_flags(a)[0]))[1]
    except Exception as x: continue
    n += 1; d = rcread.dist(r); e += d == 0
    if d: H.append((d, a, r))
print(n, "functions", e, "exact", "%.0f s" % (time.time() - t0))
P = re.compile(o.get("pat", "."))
for d, a, r in sorted(H, key=lambda h: h[0])[:int(o.get("show", 12))]:
    print("==", a, d)
    for tag, G, O in r.get("diff") or []:
        x = "; ".join(map(f, G))[:110] + " | " + "; ".join(map(f, O))[:110]
        if P.search(x): print("     ", tag, "|", x)
