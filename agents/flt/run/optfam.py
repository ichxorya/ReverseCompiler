"""optfam.py RESULT.json (flmulti out=) [SEEN.json ..]: every option against the default, over all functions and over the families (same mnemonics) no SEEN list holds"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rcpe, rctruth
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
md = Cs(CS_ARCH_X86, CS_MODE_64); im = rcpe.image()
key = lambda a: tuple(x[2] for x in md.disasm_lite(im.read(int(a, 16), rctruth.size_of(a)), int(a, 16)))
Q = json.load(open(in_project("runs/low/%s.json") % sys.argv[1]))
seen = {key(a) for f in sys.argv[2:] for a in json.load(open(f))}
D = {a: r for a, r in Q["D"].items() if all(isinstance(x, int) for x in r)}
K = {a: key(a) for a in D}
for n, A in (("all", list(D)), ("families not seen", [a for a in D if K[a] not in seen])):
    print("%s: %d functions, exact %d" % (n, len(A), sum(D[a][0] == 0 for a in A)))
    for i, o in enumerate(Q["opts"], 1):
        P = [(D[a][0], D[a][i]) for a in A if D[a][0] != D[a][i]]
        print("   %-8s rows differ %3d: exact with the default / with this %d / %d, default has fewer rows %d, more %d, sum of rows %d / %d" % (
            o, len(P), sum(x == 0 for x, _y in P), sum(y == 0 for _x, y in P), sum(x < y for x, y in P), sum(x > y for x, y in P), sum(min(D[a][0], 400) for a in A), sum(min(D[a][i], 400) for a in A)))
