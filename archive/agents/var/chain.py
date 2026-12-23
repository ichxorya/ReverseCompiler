"""chain.py KIND ADDR ..: replays the solving chain of the search on the first text, with and without the links KIND"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rcread, rcalt, rcbatch, rctruth, io, contextlib
K, A = sys.argv[1], sys.argv[2:]; sys.argv = ["kindex", K, "99"]
with contextlib.redirect_stdout(io.StringIO()): import kindex
def play(a, C, drop):
    ax = next((x for x in kindex.seen[a]["log"][-1] if isinstance(x, dict)), {})
    try: s = rcread.Src(rcread.rclow.text(a, dict(rcread.axis0(a), **ax)) if hasattr(rcread, "axis0") else rcread.start(a, ax))
    except Exception as e: return "err " + str(e)[:40]
    for n in C:
        if drop and n.startswith(K): continue
        g = next((g for k, m, g in rcalt.alternatives(s) if m == n), None)
        r = None
        try: r = g(s) if g else None
        except Exception: pass
        if r is None: return "gone: " + n[:40]
        s = r
    return s.text()
if __name__ == "__main__":
    for a in A:
        a = a if a in kindex.seen else a.replace("0x", ""); r = kindex.seen[a]; C = r["log"][-1][2]
        T = {"with": play(a, C, False), "without": play(a, C, True), "first": rcread.start(a)}
        B = [(k, t, int(a, 16), rctruth.size_of(a)) for k, t in T.items() if "\n" in t]
        X = rcbatch.run(B, list(rcread.L0_flags(a)[0]))
        print(a, {k: rcread.dist(X[k]) if k in X else T[k] for k in T}, len(C), "links")
