import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcread, rctrace, rcil, struct
a = sys.argv[1]
if a.startswith("0x"):
    t0 = rcread.start(a, {}); t0 = t0[0] if isinstance(t0, tuple) else t0; fl = list(rcread.L0_flags(a)[0])
else: t0 = open(a).read(); fl = ["/O2", "/GS-", "/MD", "/GR"]
t = rctrace.Tracer(); il = rcil.IL(t); R = []; last = {}
def st(t, c, w):
    T = t.tls(); hi, lo = t.u32(T + 0xebc4), t.u32(T + 0xec48); ref = t.u32(T + 0xec70)
    if last.get(t.tid) != (hi, lo): R.append((t.tid, w, lo, hi, ref)); last[t.tid] = (hi, lo)
for n in sys.argv[2].split(","):
    t.on(n, enter=lambda t, c, n=n: st(t, c, n + ":enter") or 1, leave=lambda t, c, s, n=n: st(t, c, n + ":leave"))
r = t.run(t0, fl); print(r["rc"], t.hits)
for x in R: print(x)
