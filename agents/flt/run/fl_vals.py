"""fl_vals.py: values of read-only floats that stand at more than one address, with the number of references of each address"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, struct, sys, collections
import rcpe
im = rcpe.image() if hasattr(rcpe, "image") else rcpe.PE()
D = json.load(open(in_project("runs/low/fltlit.json")))
for w in ("4", "8"):
    V = collections.defaultdict(list)
    for t, n in D[w].items():
        V[im.read(int(t, 16), int(w))].append((int(t, 16), n))
    print(w, len(D[w]), len(V))
    for v, L in V.items():
        if len(L) > 1:
            L.sort()
            print("  %-14.8g" % struct.unpack("<f" if w == "4" else "<d", v)[0], [(hex(a), n) for a, n in L])
    A = sorted(int(t, 16) for t in D[w])
    print(" range", hex(A[0]), hex(A[-1]))
    # neighbours: is the literal pool one run?
    R, run = [], [A[0]]
    for a in A[1:]:
        if a - run[-1] > 0x400:
            R.append((hex(run[0]), hex(run[-1]), len(run))); run = [a]
        else:
            run.append(a)
    R.append((hex(run[0]), hex(run[-1]), len(run)))
    print(" runs", R[:60])
