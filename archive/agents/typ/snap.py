"""snap.py N: frozen copy of rc/ and run/ as rcN/ and runN/ (paths rewritten), so that a measurement does not see later edits"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, shutil, re
from pathlib import Path
R = Path(in_project("agents/typ")); n = sys.argv[1]
for d in ("rc", "run"):
    q = R / (d + n)
    if q.exists(): shutil.rmtree(q)
    shutil.copytree(R / d, q, ignore=shutil.ignore_patterns("__pycache__"))
    for p in q.glob("*.py"):
        b = p.read_bytes()
        c = re.sub(rb'(ag/typ/)(rc|run)(?=["/])', lambda m: m.group(1) + m.group(2) + n.encode(), b)
        c = re.sub(rb'(parents\[1\] / ")rc(?=")', lambda m: m.group(1) + b"rc" + n.encode(), c)
        if c != b: p.write_bytes(c)
print("ok")
