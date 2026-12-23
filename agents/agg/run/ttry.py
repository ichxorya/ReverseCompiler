"""ttry.py ADDR < edits: 'old ==> new' lines applied to the TRUE source (blank line ends a variant): rows of each against the game (what does a detail of the true source decide?)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
from pathlib import Path
import rcprint, rccl, rctruth, rcfn, difflib, re
a = sys.argv[1]; d = rcprint.truth_cap(a); t = d["text"]
V, cur = [], []
for ln in sys.stdin.read().split("\n") + [""]:
    if ln.strip(): cur.append(ln)
    elif cur: V.append(cur); cur = []
def ins(text):
    r = rccl.compile_text(text, list(d["flags"])); f = (r.get("funcs") or {}).get(d["name"])
    if f is None:
        k = [n for n in (r.get("funcs") or {}) if d["name"].split("@")[0] in n]; f = r["funcs"][k[0]] if k else None
    return ([" ".join(i.text.split()) for i in f["ins"]], "") if f else (None, (r.get("out") or "")[:500])
base, e = ins(t); print("true source:", len(base or []), e)
for i, v in enumerate(V):
    q = t
    for ln in v:
        old, new = ln.split("==>"); old, new = old.strip().replace("\\n", "\n"), new.strip().replace("\\n", "\n")
        if old not in q: print("  not found:", old)
        q = q.replace(old, new)
    x, e = ins(q)
    if x is None: print("variant", i + 1, "error", e); continue
    n = 0
    D = []
    f = lambda s: re.sub(r"\$LN\d+@\w+|\$LN\d+", "L", s)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [f(y) for y in base], [f(y) for y in x], autojunk=False).get_opcodes():
        if tag != "equal": n += max(i2 - i1, j2 - j1); D.append("    %s | %s" % (" ; ".join(base[i1:i2])[:150], " ; ".join(x[j1:j2])[:150]))
    print("variant", i + 1, "rows", n); print("\n".join(D[:14]))
