"""aggruns.py: runs of stores to neighbouring places in the stored first texts: what stands on the right (V variable read once, W variable read more, C copy of memory, K constant, E expression)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections
import rcread
SZ = {"s1": 1, "u1": 1, "s2": 2, "u2": 2, "s4": 4, "u4": 4, "f4": 4, "s8": 8, "u8": 8, "f8": 8, "P": 8, "__m128": 16}
ST = re.compile(r"^\*\((\w+)\*\)\(?(.*?)\)? = (.*);$")
def place(t, x):
    m = re.match(r"^\(\(s8\)(\w+) \+ (-?\d+)i64\)$", x) or re.match(r"^\(s8\)(\w+)$", x)
    return (m.group(1), int(m.group(2)) if m.lastindex > 1 else 0) if m else None
C, M, E = collections.Counter(), collections.Counter(), collections.defaultdict(list)
for l in open(in_project("runs/low/agg_texts.jsonl"), encoding="utf-8"):
    a, z, rows, t = json.loads(l)
    if not t: continue
    s = rcread.Src(t); n = collections.Counter(re.findall(r"\bv\d+\b", "\n".join(s.body)))
    d = collections.Counter(m.group(1) for ln in s.body for m in [re.match(r"^(?:auto )?(v\d+) = ", ln)] if m)
    runs, cur = [], None
    for ln in s.body:
        m = re.match(r"^\*\((\w+)\*\)(\(\(s8\)\w+ \+ -?\d+i64\)|\(s8\)\w+) = (.*);$", ln)
        p = place(m.group(1), m.group(2)) if m and m.group(1) in SZ else None
        if p is None: cur = None; continue
        w, r = SZ[m.group(1)], m.group(3)
        r0 = re.sub(r"^(?:\((?:P|[suf]\d)\))+", "", r)
        k = ("V" if re.match(r"^v\d+$", r0) and n[r0] == 2 and d[r0] == 1 else "W" if re.match(r"^[va]\d+$", r0) else
             "K" if re.match(r"^-?[\d.]+\w*$", r0) else "C" if re.match(r"^\*\((\w+)\*\)(\(\(s8\)\w+ \+ -?\d+i64\)|\(s8\)\w+)$", r0) else "E")
        x = (m.group(1), p, k)
        if cur and cur[-1][1][0] == p[0] and cur[-1][1][1] + SZ[cur[-1][0]] == p[1]: cur.append(x)
        else: cur = [x]; runs.append(cur)
    K = set()
    for r in runs:
        if len(r) > 1:
            T = {x[0] for x in r}; ty = "f4" if T == {"f4"} else "m128" if T == {"__m128"} else "i4" if T <= {"s4", "u4"} else "i8" if T <= {"s8", "u8", "P"} else "mix"
            K.add("%s %s" % (ty, "".join(x[2] for x in r)[:6]))
    for k in K:
        C[k] += 1; M[k] += rows > 0
        if rows > 0: E[k].append((rows, z, a))
for k, n in C.most_common(70):
    print("%-14s %4d missed %4d  %s" % (k, n, M[k], " ".join("%s/%d/%d" % (x[2], x[1], x[0]) for x in sorted(E[k])[:8])))
json.dump({k: [x[2] for x in sorted(v)] for k, v in E.items()}, open(in_project("runs/low/agg_runs.json"), "w"))
