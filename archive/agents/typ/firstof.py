"""firstof.py OUT @LIST.json|ADDR.. [k=v ..]: rows of the present first text (start) of these functions -> runs/low/OUT.json {addr: [rows, text]}"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time
import rcread, rcbatch, rctruth
def one(q):
    a, o = q
    try:
        t = rcread.start(a, o); t = t[0] if isinstance(t, tuple) else t
        r = rcbatch.run([(0, t, int(a, 16), rctruth.size_of(a))], list(rcread.L0_flags(a)[0]))[0]
        d = rcread.dist(r)
        return a, d if d < 1 << 20 else None, t, (r.get("err") or "")[:200]
    except Exception as e:
        return a, None, None, "%s: %s" % (type(e).__name__, str(e)[:120])
if __name__ == "__main__":
    A = [x for x in sys.argv[2:] if "=" not in x and x[0] != "@"]; o = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x)
    for x in sys.argv[2:]:
        if x[0] == "@": A += json.load(open(x[1:]))
    t0 = time.time(); out = {}
    if len(A) > 100:
        import heavy; heavy.turn()
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(2) as ex:
        for a, d, t, e in ex.map(one, [(a, o) for a in A], chunksize=2):
            out[a] = [d, t, e]
    json.dump(out, open(in_project("runs/low/%s.json") % sys.argv[1], "w"))
    for a in A: print(a, rctruth.size_of(a), out[a][0], out[a][2][:120])
    print("exact", sum(v[0] == 0 for v in out.values()), "of", len(out), "%.0f s" % (time.time() - t0))
