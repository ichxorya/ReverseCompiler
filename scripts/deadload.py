"""deadload.py N SEED : loads whose register is written again in the same block without a read in between (dead loads of the game's code), by register pair"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import random
import re
import sys

import rccmp
import rctruth

F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
F = [(f["address"], f["size"]) for f in F if 24 <= f["size"] <= 900]
random.Random(int(sys.argv[2])).shuffle(F)
FAM = {}
for r in ("ax", "bx", "cx", "dx"):
    for n in ("r" + r, "e" + r, r, r[0] + "l", r[0] + "h"):
        FAM[n] = "r" + r
for r in ("si", "di", "bp"):
    for n in ("r" + r, "e" + r, r, r + "l"):
        FAM[n] = "r" + r
for k in range(8, 16):
    for n in ("r%d" % k, "r%dd" % k, "r%dw" % k, "r%db" % k):
        FAM[n] = "r%d" % k
RG = re.compile(r"\b(" + "|".join(sorted(FAM, key=len, reverse=True)) + r")\b")
C, X = collections.Counter(), collections.defaultdict(list)
n = 0
for a, z in F[:int(sys.argv[1])]:
    a = a if isinstance(a, str) else hex(a)
    try:
        G = rccmp.game(int(a, 16), z)
    except Exception:
        continue
    n += 1
    for i, x in enumerate(G):
        m = re.match(r"^(\w+), (qword|dword) ptr \[(.*)\]$", x.ops) if x.mn == "mov" else None
        if not m or m.group(1) not in FAM:
            continue
        d = FAM[m.group(1)]
        for y in G[i + 1:i + 12]:
            if y.mn[0] == "j" or y.mn in ("ret", "call"):
                if y.mn == "call" and d == "rax" and "rax" not in y.ops:
                    C["dead"] += 1
                break
            o = y.ops.split(", ", 1)
            R = [FAM[t] for t in RG.findall(y.ops)]
            if d not in R and y.mn not in ("cdq", "cqo", "mul", "div", "idiv", "rep", "cdqe"):
                continue
            w = y.mn in ("mov", "lea", "movzx", "movsx", "movsxd") and FAM.get(o[0]) == d and d not in [FAM[t] for t in RG.findall(o[1])] and len(o[0]) > 2 or \
                y.mn == "xor" and o[0] == o[1] and FAM.get(o[0]) == d
            if w:
                b = [FAM[t] for t in RG.findall(m.group(3))]
                k = "%s <- [%s]%s" % ("same" if b[:1] == [d] else d, "same" if b[:1] == [d] else "other", " after call" if i and G[i - 1].mn == "call" else "")
                C[k] += 1
                X[k].append(a)
            break
print(n, "functions")
for k, c in C.most_common(20):
    print("%5d %s  truth: %s" % (c, k, [a for a in X[k] if rctruth.has_truth(a)][:6]))
