"""fl_rand.py N SEED OUT [MIN MAX]: N random functions with scalar float code (movss / addss / comiss .., not only xmm copies of structs) -> runs/low/OUT.json"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, re
import rcfn, rctruth, capstone
N, seed, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]; lo, hi = (int(x) for x in (sys.argv[4:6] or (24, 900)))
F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
F = [f for f in F if lo <= f[1] <= hi]; random.Random(seed).shuffle(F)
import rclow
im = rcfn.Fn(F[0][0], F[0][1]).im
cs = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
W = re.compile(r"(ss|sd|ps|pd)$")
A, seen = [], 0
for va, z in F:
    seen += 1
    k = 0
    for _a, _n, m, o in cs.disasm_lite(im.read(va, z), va):
        if W.search(m) and m[:4] not in ("movu", "movs", "movd", "movq", "mova") and "xmm" in o or m in ("cvttss2si", "cvtsi2ss", "cvtdq2ps"): k += 1
        elif m == "movss" and "rip" in o: k += 1
    if k:
        A.append(hex(va))
        if len(A) == N: break
print(len(A), "of", seen, "functions have float code")
json.dump(A, open(in_project("runs/low/%s.json") % out, "w"))
