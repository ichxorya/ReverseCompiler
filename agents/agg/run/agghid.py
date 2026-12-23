"""agghid.py: functions of the sample whose text always returns the parameter a0 or a1 and stores through it; what the debug record says about a hidden pointer"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections
import rclow
C, M, L, W = collections.Counter(), collections.Counter(), collections.defaultdict(list), collections.defaultdict(list)
for l in open(in_project("runs/low/agg_texts.jsonl"), encoding="utf-8"):
    a, z, rows, t = json.loads(l)
    if not t or "rt_fn(" not in t: continue
    R = set(re.findall(r"\breturn\b ?([^;]*);", t))
    if len(R) != 1 or not re.match(r"^\(s8\)a[01]$", next(iter(R))): continue
    v = next(iter(R))[4:]
    if re.search(r"(?m)^\s*(?:auto )?%s = " % v, t): continue
    st = len(re.findall(r"(?m)^\s*\*\(\w+\*\)(?:\(s8\)%s|\(\(s8\)%s \+ \d+i64\)) = " % (v, v), t))
    try: d = rclow.Lift(a, {}).dec; h = {True: "hidden", False: "no"}.get(getattr(d, "own_hidden", None), "?"); 
    except Exception as e: h = "err"
    if h == "no": h = "no record" if "params" not in (d.sk or {}) else "record"
    k = (v, "stores" if st else "none", h); C[k] += 1; M[k] += rows > 0
    W[" ".join(k)].append(a)
    if rows > 0: L[k].append((rows, z, a))
for k, n in C.most_common(): print(k, n, "missed", M[k], " ".join("%s/%d/%d" % (x[2], x[1], x[0]) for x in sorted(L[k])[:14]))
json.dump({" ".join(k): [x[2] for x in sorted(v)] for k, v in L.items()}, open(in_project("runs/low/agg_hid.json"), "w"))
json.dump(W, open(in_project("runs/low/agg_hidall.json"), "w"))
json.dump([a for k in W for a in W[k] if "a1 stores" in k or "hidden" in k], open(in_project("runs/low/agg_h3.json"), "w"))
