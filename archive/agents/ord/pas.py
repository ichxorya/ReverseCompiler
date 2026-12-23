"""pas.py ADDR: who makes the alias classes (ItfNewPASAux: value id, offset, size, class, parent) in the first text's compile"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, bisect, collections
import rcread, rctrace, rcil
F = sorted((int(l.split("\t")[0], 16), l.split("\t")[2]) for l in open(in_project("local/c2decomp/functions.tsv")) if l[:1] == "1")
def who(va):
    i = bisect.bisect_right(F, (va, "~")) - 1; return F[i][1]
a = None
if sys.argv[1].startswith("0x"):
    a = sys.argv[1]; t0 = rcread.start(a, {}); t0 = t0[0] if isinstance(t0, tuple) else t0; fl = list(rcread.L0_flags(a)[0])
else: t0 = open(sys.argv[1]).read(); fl = ["/O2", "/GS-", "/MD", "/GR"]
t = rctrace.Tracer(); il = rcil.IL(t); R = []
def nm(t):
    try: return t.cstr(t.u32(t.u32(il.func()) + 4), 200)
    except Exception: return "?"
def e(t, c):
    st = [t.u32(c.esp + 4 * i) for i in range(60)]; ch = []
    for x in st:
        v = x - t.delta
        if 0x10041000 <= v < 0x10260000:
            w = who(v)
            if not ch or ch[-1] != w: ch.append(w)
    return (nm(t), c.ecx, c.edx, st[1:5], ch[:6])
t.on("ItfNewPASAux", enter=e, leave=lambda t, c, s: R.append((s, c.eax)))
r_ = t.run(t0, fl); print(r_["rc"], len(R), t.hits, r_.get("out", "")[:300])
for s, r in R:
    print(s[0][:8], "id %d off %d size %d pas %d from %d new %d -> %d" % (s[1], s[2] - (s[2] >> 31 << 32), s[3][0], s[3][1], s[3][2], s[3][3], r), " < ".join(s[4]))
