"""fl_rows.py LIST.json|ADDR.. [opt=value ..] [from=I] [to=J] [text=1] [out=NAME]: first texts compiled together per flag set; differing rows, compact"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, collections
import rclow, rcread, rcbatch, rctruth
if __name__ == "__main__":
    P = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x)
    A = []
    for x in sys.argv[1:]:
        if "=" in x: continue
        A += json.load(open(x)) if x.endswith(".json") else [x]
    A = A[int(P.pop("from", 0)):int(P.pop("to", 9999))]
    tx, out, mx = P.pop("text", ""), P.pop("out", ""), int(P.pop("max", 14))
    T, G = {}, collections.defaultdict(list)
    for a in A:
        try:
            t = rcread.start(a, P); t = t[0] if isinstance(t, tuple) else t
        except Exception as e:
            print(a, type(e).__name__, str(e)[:100]); continue
        T[a] = t; G[tuple(rcread.L0_flags(a)[0])].append(a)
    R = {}
    for f, L in G.items():
        R.update(rcbatch.run([(a, T[a], int(a, 16), rctruth.size_of(a)) for a in L], list(f), per=40))
    s = lambda i: ("%s %s" % (i.mn, i.ops)).replace("dword ptr ", "").replace("qword ptr ", "q").replace("xmmword ptr ", "x").replace(" + ", "+")[:44]
    n = 0
    for a in A:
        if a not in R: continue
        r = R[a]; d = rcread.dist(r); n += d == 0
        print("==", a, rctruth.size_of(a), "rows", d if d < 1 << 19 else "ERR", (r.get("err") or "")[:100].replace("\n", " "), "fast" if any("fast" in f for f in rcread.L0_flags(a)[0]) else "")
        if 0 < d < 1 << 19:
            k = 0
            for tag, g, o in r.get("diff") or []:
                k += 1
                if k > mx: print("   .."); break
                print("   G " + " | ".join(s(x) for x in g[:9]) + (" .." if len(g) > 9 else "")); print("   O " + " | ".join(s(x) for x in o[:9]) + (" .." if len(o) > 9 else ""))
            if tx:
                t = T[a]; i = t.index("rt_fn("); print(t[t.rindex("\n", 0, i) + 1:])
    print(len(R), "compiled, exact", n)
    if out:
        json.dump({a: [rcread.dist(R[a]), T[a]] for a in R}, open(in_project("runs/low/%s.json") % out, "w"))
