"""apf.py FILE ADDR [kind=type,own] : every alternative of these kinds applied to a STORED text (whole reader or vocabulary walk): rows, best first"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rcread, rcbatch, rctruth
R = {}
for r in map(json.loads, open(in_project("runs/low/%s.jsonl") % sys.argv[1], encoding="utf-8")): R[r["addr"]] = r
K = [x[5:].split(",") for x in sys.argv if x[:5] == "kind="]; K = set(K[0]) if K else None
for a in [x for x in sys.argv[2:] if x[:2] == "0x"]:
    s = rcread.Src(R[a]["text"]); z = rctruth.size_of(a); J, nm = [(0, R[a]["text"], int(a, 16), z)], {}
    for k, n, f in rcread.alternatives(s):
        if K and k not in K: continue
        o = f(s)
        if o is None: continue
        nm[len(J)] = k + ": " + n; J.append((len(J), o.text(), int(a, 16), z))
    r = rcbatch.run(J, R[a]["flags"]); d = {i: rcread.dist(r[i]) for i in range(len(J))}
    print("==", a, "rows", d[0], "alternatives", len(J) - 1, "lower", sum(d[i] < d[0] for i in nm), "bad", sum(d[i] >= 1 << 20 for i in nm))
    for i in sorted(nm, key=lambda i: d[i])[:8]: print("   ", d[i], nm[i][:120])
