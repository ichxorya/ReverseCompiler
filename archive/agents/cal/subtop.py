"""subtop.py LIST.json: rcsub.tried on the first text with and without the early definition: rows of the text, best with, best without"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time
import rcread, rcsub, rcbatch, rctruth
A = json.load(open(sys.argv[1])); R = []; t0 = time.time(); T = [0.0, 0.0]
for a in A:
    try:
        t, f = rcread.start(a), list(rcread.L0_flags(a)[0]); z = rctruth.size_of(a)
        d = rcread.dist(rcbatch.run([("t", t, int(a, 16), z)], f)["t"])
        if not d: R.append((a, z, 0, 0, 0, "")); continue
        w = []
        for k, on in enumerate((True, False)):
            rcsub.TOP = on; t1 = time.time(); L = rcsub.tried(t, a, f, z); T[k] += time.time() - t1
            w.append((L[0][0], L[0][2]) if L else (d, ""))
        R.append((a, z, d, w[0][0], w[1][0], w[0][1]))
    except Exception as e:
        print(a, type(e).__name__, str(e)[:100]); continue
    if time.time() - t0 > float(sys.argv[2]) if len(sys.argv) > 2 else False: break
M = [r for r in R if r[2]]
print("%d functions, first text exact %d, missed %d; one variable makes exact: with early %d, without %d; fewer rows than the text: %d, %d; early better %d; seconds %.0f, %.0f" % (
    len(R), sum(r[2] == 0 for r in R), len(M), sum(r[3] == 0 for r in M), sum(r[4] == 0 for r in M), sum(r[3] < r[2] for r in M), sum(r[4] < r[2] for r in M), sum(r[3] < r[4] for r in M), T[0], T[1]))
for r in sorted(M, key=lambda r: r[3] - r[4]):
    if r[3] < r[4]: print(r)
