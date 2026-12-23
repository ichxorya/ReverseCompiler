"""firstof.py OUT ADDR..|@LIST.json [k=v ..]: first texts of a list with the present copy -> runs/low/OUT.json (format of first.py)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time
from concurrent.futures import ProcessPoolExecutor
def one(a):
    a, o = a
    import rcread, rcbatch, rctruth, rclow
    size = rctruth.size_of(a)
    try:
        t = rcread.start(a, o)
    except rclow.Unsupported as e:
        return [a, size, None, "unsupported " + str(e)[:80], []]
    except Exception as e:
        return [a, size, None, "%s %s" % (type(e).__name__, str(e)[:80]), []]
    x = rcbatch.run([(0, t, int(a, 16), size)], list(rcread.L0_flags(a)[0]))[0]
    d = rcread.dist(x)
    s = lambda i: "%x %s %s" % (i.addr, i.mn, i.ops)
    return [a, size, d if d < 1 << 20 else None, (x.get("err") or "")[:200], [[t0, list(map(s, G)), list(map(s, O))] for t0, G, O in x.get("diff") or []]]
if __name__ == "__main__":
    out = sys.argv[1]; A, o = [], {}
    for x in sys.argv[2:]:
        if x[0] == "@": A += json.load(open(x[1:]))
        elif "=" in x: k, v = x.split("=", 1); o[k] = v
        else: A.append(x)
    t0 = time.time()
    if len(A) > 100:
        import heavy; heavy.turn()
    with ProcessPoolExecutor(2) as ex:
        R = list(ex.map(one, [(a, o) for a in A], chunksize=4))
    json.dump(R, open(in_project("runs/low/%s.json") % out, "w"))
    print(len(R), "functions, exact", sum(r[2] == 0 for r in R), "no text", sum(r[2] is None for r in R), "%.0f s" % (time.time() - t0))
