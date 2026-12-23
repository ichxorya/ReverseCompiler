"""vk.py VOCFILE ADDR ..: the type alternatives offered for the text a vocabulary walk ended with"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rcread, rctype
R = {r["addr"]: r for r in map(json.loads, open(in_project("runs/low/%s.jsonl") % sys.argv[1])) if "want" in r}
for a in sys.argv[2:]:
    s = rcread.Src(R[a]["text"]) if hasattr(rcread, "Src") else rcread.src(R[a]["text"])
    print(a, [n for _k, n, _f in rctype.alternatives(s)])
