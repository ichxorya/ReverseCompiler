"""changed.py OPT=VALUE @LIST.json|ADDR..|N SEED: addresses whose first text changes with the option, rows default / with (one line each)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random
import rcread, rcbatch, rctruth, rclow
O = dict(x.split("=", 1) for x in sys.argv[1].split(",")); R = sys.argv[2:]
if R[0][:2] == "0x" or R[0][0] == "@":
    A = [x for a in R for x in (json.load(open(a[1:])) if a[0] == "@" else [a])]
for a in A:
    z = rctruth.size_of(a)
    try:
        x, y = rcread.start(a), rcread.start(a, O)
    except Exception as e:
        continue
    if x == y: continue
    r = rcbatch.run([(0, x, int(a, 16), z), (1, y, int(a, 16), z)], list(rcread.L0_flags(a)[0]))
    print(a, z, rcread.dist(r[0]), rcread.dist(r[1]))
