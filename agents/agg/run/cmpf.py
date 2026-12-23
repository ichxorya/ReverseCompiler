"""cmpf.py OLD NEW: two result files of first.py compared: exact, gained, lost, rows, by size class"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, sys
D = in_project("runs/low/")
A, B = ({x[0]: x for x in json.load(open(D + n + ".json"))} for n in sys.argv[1:3])
K = [k for k in A if k in B]
ex = lambda x: x[2] == 0
f = lambda x: 1 << 20 if x[2] is None else x[2]
print(len(K), "exact before", sum(ex(A[k]) for k in K), "now", sum(ex(B[k]) for k in K), "= %.1f %%" % (100 * sum(ex(B[k]) for k in K) / max(1, len(K))))
lost = sorted((f(B[k]), k, B[k][1], (B[k][3] or "")[:50]) for k in K if ex(A[k]) and not ex(B[k]))
print("gained", sum(ex(B[k]) and not ex(A[k]) for k in K), "lost", len(lost), lost[:50])
W = sorted(((f(A[k]), f(B[k]), k) for k in K if f(B[k]) > f(A[k]) and not ex(A[k])), key=lambda t: t[0] - t[1])
print("fewer rows", sum(f(B[k]) < f(A[k]) for k in K), "more", sum(f(B[k]) > f(A[k]) for k in K), W[:16])
for lo, hi in ((24, 32), (32, 60), (60, 120), (120, 300), (300, 901)):
    Q = [k for k in K if lo <= A[k][1] < hi]
    if Q: print("%d-%d: %d functions, %.1f -> %.1f %%" % (lo, hi, len(Q), 100 * sum(ex(A[k]) for k in Q) / len(Q), 100 * sum(ex(B[k]) for k in Q) / len(Q)))
