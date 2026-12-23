"""two.py ADDR .. [t]: first text with exit=tail and exit='' : bytes, text of tail, differing rows of the wrong one"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, difflib
import rclow, rcread, rcbatch, rctruth, rcfn
W = [x.split("=") for x in sys.argv[1:] if "=" in x and "0x" not in x[:2]]
for a in [x for x in sys.argv[1:] if x.startswith("0x")]:
    size = rctruth.size_of(a); fl = list(rcread.L0_flags(a)[0]); print("=====", a, size)
    f = rcfn.Fn(int(a,16), size); st = {f.ins[b.start].addr for b in f.blocks}
    s = " | ".join(("*%x: " % (x.addr & 0xffff) if x.addr in st else "") + x.text for x in f.ins)
    print("  " + s.replace("ptr ", "").replace("qword ", "q").replace("dword ", "d").replace("byte ", "b").replace("0x14", "")[-1500:])
    T = {}
    for o in (sys.argv[1].split(",") if not sys.argv[1].startswith("0x") else ("tail", "")):
        try: t = rcread.start(a, {} if o == "start" else {"exit": o})
        except Exception as e: print(o, "ERR", e); continue
        t = t[0] if isinstance(t, tuple) else t
        i = t.index("rt_fn("); x = rcbatch.run([(0, t, int(a, 16), size)], fl)[0]
        T[o] = t[t.rindex("\n", 0, i) + 1:].split("\n")
        print("-- %r rows %s" % (o, rcread.dist(x)))
        for d in (x.get("diff") or [])[:12]:
            g = lambda I: "; ".join(str(i)[:60] for i in I)
            print("   %s | %s | %s" % (d[0], g(d[1])[:260], g(d[2])[:260]))
    if len(T) == 2:
        KK = list(T); T = {"tail": T[KK[0]], "": T[KK[1]]}
        print("\n".join(T["tail"][-34:])); print("   .. sep against tail:"); print("\n".join(l for l in difflib.unified_diff(T["tail"], T[""], lineterm="", n=1))[:900])
