"""bigskel.py OUT [MIN MAX]: for the misses of a first-text run (first.py writes OUT_skel.json): instructions left when registers, frame offsets and order are
ignored over the whole function, and which of them are too many / missing, counted once per function."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import statistics
import sys

W = in_project("runs/low/")
R = json.load(open(W + sys.argv[1] + ".json"))
K = json.load(open(W + sys.argv[1] + "_skel.json"))
lo, hi = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (0, 1 << 30)
T, C, ex = [], [collections.Counter(), collections.Counter()], collections.defaultdict(list)
for a, size, rows, err, d in R:
    if not rows or not lo <= size <= hi or a not in K:
        continue
    k = K[a]
    T.append((max(k[2], k[3]), rows, size, a))
    for j in (0, 1):
        for x in k[j]:
            C[j][x] += 1; ex[j, x].append(a)
n = len(T)
print(n, "misses; rows median", statistics.median(t[1] for t in T), "| without registers, frame, order median", statistics.median(t[0] for t in T),
      "| share of the instructions", round(statistics.median(t[0] / (t[2] / 4.2) for t in T), 3))
b = collections.Counter("0" if t[0] == 0 else "1-3" if t[0] < 4 else "4-10" if t[0] < 11 else "11-25" if t[0] < 26 else "26-60" if t[0] < 61 else "more" for t in T)
print(dict(b)); print("nearest", sorted(T)[:14])
for j, nm in ((0, "only in the game"), (1, "only in ours")):
    print("==", nm)
    for k, c in C[j].most_common(int(sys.argv[4]) if len(sys.argv) > 4 else 34):
        print("  %3d %-46s %s" % (c, k[:46], " ".join(ex[j, k][:3])))
