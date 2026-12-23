"""aggvar.py ADDR FILE.jsonl|made ALTNAMEPART < edits: 'old ==> new' lines (blank line ends a variant) applied to the text after the alternative: distance to the true list, rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections
from pathlib import Path
import rcread, rcbatch, rcfix, rcprint, rctruth, vocab
a, F, N = sys.argv[1:4]
t = rcread.start(a) if F == "made" else next(json.loads(l)["text"] for l in open(F, encoding="utf-8") if json.loads(l)["addr"] == a and json.loads(l).get("text"))
if N != "-":
    s = rcread.Src(t); t = next(f(s) for k, n, f in rcread.alternatives(s) if N in n and f(s) is not None).text()
d = rcfix.truth(a, "opt"); T = vocab.norm(rcprint.Canon(d["F"]).lines); z = rctruth.size_of(a)
V, cur = [("base", t)], []
for ln in sys.stdin.read().split("\n") + [""]:
    if ln.strip(): cur.append(ln)
    elif cur:
        q = t
        for x in cur:
            old, new = x.split("==>"); old, new = old.strip().replace("\\n", "\n"), new.strip().replace("\\n", "\n")
            if old not in q: print("not found:", old)
            q = q.replace(old, new)
        V.append((" | ".join(cur)[:110], q)); cur = []
G = vocab.lists([x for _n, x in V], d["flags"]); R = rcbatch.run([(i, x, int(a, 16), z) for i, (_n, x) in enumerate(V)], d["flags"])
for i, ((n, x), g) in enumerate(zip(V, G)):
    print("%-110s %s rows %s %s" % (n, vocab.dist(T, g) if g else None, rcread.dist(R[i]), str(R[i].get("err") or "")[:200]))
if "show" in sys.argv: print("\n".join(t.split("\n")[5:]))
