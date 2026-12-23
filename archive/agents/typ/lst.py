"""dis.py ADDR [k=v ..]: the game's instructions beside the first text (short head)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcfn, rctruth, rcread, rcbatch
for a in [x for x in sys.argv[1:] if x[:2] == "0x"]:
    o = dict(x.split("=") for x in sys.argv[1:] if "=" in x); z = rctruth.size_of(a)
    f = rcfn.Fn(int(a, 16), z)
    print("=" * 10, a, z, "B")
    st = {b.start for b in f.blocks}
    for k, x in enumerate(f.ins): print("%s%3d %x %s" % ("-" if k in st else " ", k, x.addr & 0xffff, x.text))
    t = rcread.start(a, o); fl = list(rcread.L0_flags(a)[0])
    i = t.index("rt_fn("); print(t[t.rindex("\n", 0, i) + 1:])
    r = rcbatch.run([(0, t, int(a, 16), z)], fl)[0]; print("rows", rcread.dist(r), (r.get("err") or "")[:200])
    for d in r.get("diff") or []:
        g = lambda I: "; ".join(str(i)[10:70] for i in I)
        print("   %s | %s | %s" % (d[0], g(d[1]), g(d[2])))
