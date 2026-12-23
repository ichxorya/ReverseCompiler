"""fparent.py: every function with C++ exception tables -> the cleanup pieces and catch pieces it owns; how many functions of the index they are"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, collections, time
import rceh
F = json.load(open(in_project("local/f4check/function_index.json"), encoding="utf-8"))["functions"]
A = {(int(f["address"], 16) if isinstance(f["address"], str) else f["address"]): f for f in F}
t0 = time.time(); P = {}; C = collections.Counter(); par = {}
for va, f in A.items():
    try: i = rceh.info(va)
    except Exception as e: C["bug " + type(e).__name__] += 1; continue
    if not i: continue
    par[va] = i
    for k, (to, act) in enumerate(i["states"]):
        if act: P.setdefault(act, []).append((f["size"], va, "cleanup", k))
    for q, (lo, hi, chi, hs) in enumerate(i["tries"]):
        for h in hs: P.setdefault(h[3], []).append((f["size"], va, "catch", q))
K = collections.Counter(); S = collections.Counter(); kinds = collections.Counter()
for v, L in P.items():
    k = L[0][2]; K[k, "in the index" if v in A else "not in the index"] += 1; S[k, len(L) > 1] += 1
    if v in A: kinds[A[v]["kind"]] += 1
print("%d functions, %d with tables, %.0f s" % (len(A), len(par), time.time() - t0)); print(dict(C)); print(dict(K)); print("used by several parents:", dict(S)); print(kinds)
import rcfn
n = 0; other = []
for va, f in A.items():
    if va in P or f["size"] > 200: continue
    try: b = rceh.rcpe.image().read(va, 9)
    except Exception: continue
    if b[:2] == b"\x40\x55" and b[2:5] == b"\x48\x83\xec" and b[6:9] == b"\x48\x8b\xea": n += 1; other.append(hex(va))
print("functions that look like a piece but have no parent:", n, other[:6])
json.dump({"0x%x" % v: ["0x%x" % min(L)[1], min(L)[2], min(L)[3], len(L)] for v, L in P.items()}, open(in_project("data/ehparent.json"), "w"))
