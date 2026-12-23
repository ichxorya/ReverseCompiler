"""truth1.py ADDR .. [full]: body of the true source (nothing when none is known)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, re
import rcprint
def body(t, nm):
    n = re.match(r"\?+(?:0|1|_\w)?(\w+)@", nm); n = n.group(1) if n else nm
    for m in reversed(list(re.finditer(r"\b%s\b\s*\(" % re.escape(n), t))):
        k = m.start(); j = t.find("{", k); s = t.find(";", k)
        if j >= 0 and (s < 0 or j < s):
            a = t.rfind("\n", 0, k) + 1; d = 0
            for e in range(j, len(t)):
                d += (t[e] == "{") - (t[e] == "}")
                if d == 0: return t[a:e + 1]
    return t[-1500:]
for a in sys.argv[1:]:
    if a == "full": continue
    q = rcprint.truth_cap(a); print("=" * 15, a)
    if not q: print("no true source"); continue
    print(q["text"] if "full" in sys.argv else re.sub(r"\n\s*\n", "\n", body(q["text"], q["name"])))
