"""alt1.py ADDR..|@LIST [kind=type,own] [k=v lifter options] [all]: every alternative of these kinds applied to the present first text: rows"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, collections
import rcread, rcbatch, rctruth
A = [x for x in sys.argv[1:] if x[:2] == "0x"]; o = dict(x.split("=") for x in sys.argv[1:] if "=" in x)
for x in sys.argv[1:]:
    if x[0] == "@": A += json.load(open(x[1:]))
K = set(o.pop("kind", "type,own").split(",")); tot = collections.Counter(); show = "all" in sys.argv
for a in A:
    try:
        t = rcread.start(a, dict(o)); s = rcread.Src(t) if isinstance(t, str) else t
        M = rcread.alternatives(s); J, nm = [(0, s.text(), int(a, 16), rctruth.size_of(a))], {}
        seen = {s.text()}
        for k, n, f in M:
            if k not in K: continue
            x = f(s)
            if x is None or x.text() in seen: tot["none"] += 1; continue
            seen.add(x.text()); nm[len(J)] = n; J.append((len(J), x.text(), int(a, 16), J[0][3]))
        r = rcbatch.run(J, list(rcread.L0_flags(a)[0])); d0 = rcread.dist(r[0])
        D = {n: rcread.dist(r[i]) for i, n in nm.items()}
        bad = [n for n in D if D[n] >= 1 << 20]; low = sorted([(d, n) for n, d in D.items() if d < d0]); same = sum(d == d0 for d in D.values())
        tot["texts"] += len(D); tot["bad"] += len(bad); tot["low"] += len(low); tot["same"] += same; tot["fn"] += 1; tot["all alternatives"] += len(M); tot["fn lower"] += bool(low); tot["exact"] += any(d == 0 for d, _ in low)
        print(a, "rows", d0, "| alternatives", len(M), "these", len(D), "same rows", same, "bad", len(bad), "| lower:", "  ".join("%d %s" % x for x in low[:6]))
        if show:
            for n, d in sorted(D.items(), key=lambda q: q[1]): print("     ", d if d < 1 << 20 else (r[[i for i in nm if nm[i] == n][0]].get("err") or "")[-150:], n)
        for n in bad[:2]: print("      bad", n, (r[[i for i in nm if nm[i] == n][0]].get("err") or "")[-150:])
    except Exception as e:
        print(a, type(e).__name__, str(e)[:150])
print(dict(tot))
