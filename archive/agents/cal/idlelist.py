"""idlelist.py FILE.json OUT.json MAXROWS N: functions of the list (missed, at most MAXROWS rows) whose bytes save a register nothing names (rcsub.unused), the first N in random order"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, time
import rcsub
R = [r for r in json.load(open(in_project("runs/low/") + sys.argv[1])) if r[2] and r[2] <= int(sys.argv[3])]
random.Random(77).shuffle(R); out = []; t0 = time.time(); n = 0
for r in R:
    n += 1
    if rcsub.unused(r[0]): out.append(r[0])
    if len(out) >= int(sys.argv[4]) or time.time() - t0 > 60: break
json.dump(out, open(in_project("runs/low/") + sys.argv[2], "w"))
print("%d of %d looked at, %d with such a register, %.0f s" % (n, len(R), len(out), time.time() - t0))
