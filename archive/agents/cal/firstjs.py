"""firstjs.py OUT.jsonl ADDR..|@LIST.json [k=v ..]: the first text of each function as a record like oneall's (addr, size, flags, text, rows), exact ones left out"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time
import rcread, rcbatch, rctruth
O = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x)
A = []
for x in sys.argv[2:]:
    if x[0] == "@": A += json.load(open(x[1:]))
    elif x[:2] == "0x": A.append(x)
t0, n, ex = time.time(), 0, 0
with open(in_project("runs/low/") + sys.argv[1], "w", encoding="utf-8") as h:
    for a in A:
        z = rctruth.size_of(a)
        try:
            x = rcread.start(a, O)
            fl = list(rcread.L0_flags(a)[0])
            r = rcbatch.run([(0, x, int(a, 16), z)], fl)[0]
        except Exception as e:
            continue
        d = rcread.dist(r); n += 1
        if d == 0: ex += 1; continue
        h.write(json.dumps({"addr": a, "size": z, "flags": fl, "text": x, "rows": d}) + "\n")
print("%d first texts, %d exact, %.0f s" % (n, ex, time.time() - t0))
