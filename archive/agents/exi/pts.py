"""pts.py FILE.cpp NAME POINT ..: the instruction list of one probe function at several points (compact)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcil0
t = open(sys.argv[1]).read()
for pt in sys.argv[3:]:
    r = rcil0.capture(t, rcil0.DEFAULT_FLAGS, point=pt)
    r = r["funcs"]
    for k, F in r.items():
        F = F if isinstance(F, dict) else F[-1]
        if sys.argv[2] in k:
            print("==", pt, k)
            for ln in rcil0.lines(F, False): print("  ", ln[:150])
