import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, time, os
os.environ["RC_REG"] = sys.argv[1]
import rcread
for a in sys.argv[2:]:
    r = rcread.one((a, {"secs": 5, "tops": 1})); print(sys.argv[1], a, r.get("size"), "low", r.get("low"), "rows", r.get("rows"), "n", r.get("n"), "s", r.get("sec"), r.get("log"), r.get("bug", ""), r.get("tb",""))
