import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, traceback
import rcext; P = rcext.use("assimp"); import rcread, rcbatch
R = [r for r in json.load(open(in_project("runs/low/ext_t2.json"))) if r[3] == "no result"]
B = [(a, rcread.start(a), int(a, 16), n) for a, n in ((r[0].split(":")[1], r[1]) for r in R)]
try: rcbatch.run(B, P.flags)
except Exception: traceback.print_exc()
for q, a in (("squirrel", 0x1400036a0), ("cegui", 0x140168b90)):
    P = rcext.use(q); t = rcread.start(hex(a)); r = rcbatch.run([(0, t, a, P.sizes[a])], P.flags)[0]
    for d in r["diff"]:
        if d[0] == "target" and "lea" in str(d[1]): print(q, d, [(x[2], x[3].name, x[4]) for x in d[2][0].relocs], "%x" % d[1][0].target, P.image().read(d[1][0].target, 40), [n for n, v in P.symbols.items() if v == d[1][0].target][:2])
