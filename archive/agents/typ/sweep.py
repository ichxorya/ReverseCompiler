"""sweep.py FILE.jsonl|FILE.json OUT [ADDR.. | @LIST.json] [max=60]: every variable of the stored text with every other type (rctype.retype), one at a time:
rows before / after.  Shows which changes of a type leave a trace at all."""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, re, collections
from pathlib import Path
import rcread, rcbatch, rctruth, rctype
W = in_project("runs/low/")
TS = ("s1", "u1", "s2", "u2", "s4", "u4", "s8", "u8", "P")
def one(q):
    a, t, fl, size = q
    try:
        s = rcread.Src(t)
        J, nm = [(0, t, int(a, 16), size)], {0: ("", "", "")}
        V = [m.group(1) for d in s.decl for m in [re.search(r"\b(v\d+);$", d)] if m] + list(s.formals())
        for v in V:
            T0 = rctype.of(s, v)
            if T0 is None: continue
            for T in TS:
                o = rctype.retype(v, T)(s)
                if o is not None:
                    nm[len(J)] = (v, T0, T); J.append((len(J), o.text(), int(a, 16), size))
        r = rcbatch.run(J, fl)
        d0 = rcread.dist(r[0]); out = []
        for k in range(1, len(J)):
            d = rcread.dist(r[k])
            out.append((nm[k][0], nm[k][1], nm[k][2], d if d < 1 << 20 else (r[k].get("err") or "")[-120:]))
        return a, d0, out
    except Exception as e:
        return a, None, "%s: %s" % (type(e).__name__, str(e)[:200])
if __name__ == "__main__":
    A = [x for x in sys.argv[3:] if x[:2] == "0x"]; o = dict(x.split("=") for x in sys.argv[3:] if "=" in x)
    for x in sys.argv[3:]:
        if x[0] == "@": A += json.load(open(x[1:]))
    f = sys.argv[1]; B = {}
    if f.endswith(".jsonl"):
        for l in open(W + f, encoding="utf-8"):
            r = json.loads(l)
            if r.get("text"): B[r["addr"]] = (r["text"], r["flags"] if isinstance(r.get("flags"), list) else (r.get("flags") or "").split() or None, r.get("rows"))
    else:
        for a, (d, t, e) in json.load(open(W + f)).items():
            if t: B[a] = (t, None, d)
    J = [(a, B[a][0], B[a][1] or list(rcread.L0_flags(a)[0]), rctruth.size_of(a)) for a in (A or B) if a in B and B[a][2] not in (0, None) and B[a][2] <= int(o.get("max", 60))]
    import heavy
    if len(J) > 8: heavy.turn()
    from concurrent.futures import ProcessPoolExecutor
    t0 = time.time(); R = {}
    with ProcessPoolExecutor(2) as ex:
        for a, d0, L in ex.map(one, J, chunksize=1):
            R[a] = [d0, L]
            if d0 is None or isinstance(L, str): print(a, L); continue
            bad = [x for x in L if isinstance(x[3], str)]
            low = sorted([x for x in L if not isinstance(x[3], str) and x[3] < d0], key=lambda x: x[3])
            print(a, "rows", d0, "changes", len(L), "do not compile", len(bad), bad[:1] if bad else "", "| lower:", " ".join("%s:%s>%s=%d" % tuple(x) for x in low[:8]), flush=True)
    json.dump(R, open(W + sys.argv[2] + ".json", "w"))
    print("%.0f s" % (time.time() - t0))
