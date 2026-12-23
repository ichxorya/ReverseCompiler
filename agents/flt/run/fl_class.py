"""fl_class.py: read-only float operands of the game against the debug information: literal (`__real@`) or an object of the source"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, struct, sys, collections, bisect
import rcpe
im = rcpe.image() if hasattr(rcpe, "image") else rcpe.PE()
S = json.load(open(in_project("data/flt_datasym.json")))
D = json.load(open(in_project("runs/low/fltlit.json")))
L = {int(a, 16): n for a, n in S["lit"].items()}
Y = {int(a, 16): v for a, v in S["sym"].items()}
K = sorted(Y)
def owner(a):
    i = bisect.bisect_right(K, a) - 1
    while i >= 0 and i > len(K) - 1 - len(K):
        z = Y[K[i]][1] or 0
        if K[i] <= a < K[i] + max(z, 1): return K[i]
        if a - K[i] > 4096: return None
        i -= 1
    return None
print("literals by width", collections.Counter(n.split("@")[0] + str(len(n.split("@")[1])) for n in L.values()))
for w in ("4", "8"):
    c = collections.Counter(); r = collections.Counter(); ex = collections.defaultdict(list)
    low = {}
    for t, n in D[w].items():
        low.setdefault(im.read(int(t, 16), int(w)), []).append((int(t, 16), n))
    for v in low.values(): v.sort()
    for t, n in D[w].items():
        a = int(t, 16)
        o = owner(a)
        k = "lit" if a in L else "sym" if o is not None else "?"
        first = low[im.read(a, int(w))][0][0] == a
        c[k, first] += 1; r[k, first] += n
        ex[k, first].append((n, t, struct.unpack("<f" if w == "4" else "<d", im.read(a, int(w)))[0], Y[o][0] if o else L.get(a), (Y[o][2], a - o) if o else ""))
    print("width", w, "addresses", dict(c), "references", dict(r))
    for k in ex:
        if k[0] != "lit" or not k[1]:
            print(k)
            for x in sorted(ex[k], key=lambda x: (-x[0], x[1]))[:45]: print("    ", x)
