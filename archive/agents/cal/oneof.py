"""oneof.py DIR SECS ADDR: the whole reader on one function with the modules of DIR, one process, result as a line on stdout"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
DIR = sys.argv[1].replace("\\", "/").rstrip("/"); sys.path.insert(0, DIR)
import rcread
r = rcread.one((sys.argv[3], {"secs": float(sys.argv[2]), "tops": 2}))
D = sorted({m.__file__.replace("\\", "/").rsplit("/", 1)[0].lower() for n, m in list(sys.modules.items()) if n.startswith("rc") and getattr(m, "__file__", None)})
assert D == [DIR.lower()], D
print(DIR.rsplit("/", 1)[1], r["addr"], "first", r.get("low"), "rows", r.get("rows"), "%.0f s" % (r.get("sec") or 0), "texts", r.get("n"), str(r.get("how"))[:200])
