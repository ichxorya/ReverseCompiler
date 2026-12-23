"""fpmark.py [N]: functions with a true source and a float compare: does the pair (relation, jump) tell /fp:fast from /fp:precise?
LoCmp 101860b0: precise = == / != with a parity jump; an ordered relation whose jump was turned round (if (C) S) ends as jb / jbe, one that was not as ja / jae;
fast = no parity jump, relation and operands as written (a constant or memory operand goes to the right)."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import random
import sys

import rcbase
import rcfn
import rctruth

F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F if 24 <= f["size"] < 4000]
random.Random(3).shuffle(F)
n = int(sys.argv[1]) if len(sys.argv) > 1 else 400
C, ex, seen = collections.Counter(), collections.defaultdict(list), 0
for va, size in F:
    if seen >= n:
        break
    try:
        f = rcfn.Fn(va, size)
    except Exception:
        continue
    I = f.ins
    K = [k for k, i in enumerate(I) if i.mn in ("comiss", "comisd", "ucomiss", "ucomisd")]
    if not K:
        continue
    a = hex(va)
    try:
        if not rctruth.has_truth(a):
            continue
        fl = rcbase.flags_for(a)
    except Exception:
        continue
    seen += 1
    fast = "fast" if "/fp:fast" in fl else "precise"
    M = set()
    for k in K:
        j = next((x for x in I[k + 1:k + 5] if x.mn[0] == "j" or x.mn.startswith(("set", "cmov"))), None)
        if j is None:
            continue
        if I[k].mn[0] == "u":
            M.add("eq parity" if j.mn in ("jp", "jnp") else "eq plain")
        elif j.mn[0] == "j":
            fwd = (getattr(j.ops[0], "target", None) or int(j.text.split()[-1], 16)) > j.addr
            M.add(("fwd " if fwd else "back ") + ("jb*" if j.mn in ("jb", "jbe") else "ja*" if j.mn in ("ja", "jae") else j.mn))
        else:
            M.add("value")
    for m in M:
        C[fast, m] += 1
        ex[fast, m].append(a)
    C[fast, "ALL"] += 1
print(seen)
for (q, m), c in sorted(C.items(), key=lambda x: (x[0][1], x[0][0])):
    print("%-8s %-12s %4d  %s" % (q, m, c, " ".join(ex[q, m][:4])))
