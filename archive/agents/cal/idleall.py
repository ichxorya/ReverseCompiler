import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time
import rcsub
R = json.load(open(in_project("runs/low/first5.json"))); t0 = time.time()
A = [r[0] for r in R if r[2] is not None and rcsub.unused(r[0])]
json.dump(A, open(in_project("runs/low/cal_idleall.json"), "w"))
print(len(A), "of", len(R), "%.0f s" % (time.time() - t0), "missed", sum(bool(r[2]) for r in R if r[0] in set(A)))
