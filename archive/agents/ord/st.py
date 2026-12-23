import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
sys.path[:0] = [in_project("rc"),_here]
import schedtest
for a in sys.argv[1:]: print(schedtest.one(a))
