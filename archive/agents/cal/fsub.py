"""fsub.py ADDR [k=v ..] [diff] < variants: like vsub.py on the FIRST text of the present copy (options k=v for the reader)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, os
import rcread, rctruth
a = sys.argv[1]
o = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x)
t = rcread.start(a, o)
p = in_project("runs/low/cal_fsub_%d.jsonl") % os.getpid()
open(p, "w", encoding="utf-8").write(json.dumps(dict(addr=a, size=rctruth.size_of(a), text=t, flags=list(rcread.L0_flags(a)[0]))) + "\n")
sys.argv = ["vsub.py", a, "f=" + p] + [x for x in sys.argv[2:] if "=" not in x]
try:
    exec(open(_here + "/vsub.py", encoding="utf-8").read())
finally:
    os.remove(p)
