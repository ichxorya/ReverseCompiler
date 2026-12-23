"""decsw.py N SEED [MIN MAX]: functions with a subtract chain (`dec r; je` / `sub r,imm8; je` behind a test or another step), rows of the first text"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random
import rcread, rcbatch, rcfn, rctruth, rclow
F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
lo, hi = (int(x) for x in (sys.argv[3:5] or (24, 900)))
F = [f for f in F if lo <= f[1] <= hi]; random.Random(int(sys.argv[2])).shuffle(F)
n = m = ok = 0
for va, z in F[:int(sys.argv[1])]:
    try: f = rcfn.Fn(va, z)
    except Exception: continue
    n += 1
    I = f.ins
    if not any(I[k].mn in ("dec", "sub") and I[k].ops[0].k == "r" and (I[k].mn == "dec" or I[k].ops[1].k == "i") and I[k + 1].mn == "je" and I[k - 1].mn == "je" for k in range(1, len(I) - 1)):
        continue
    m += 1; a = hex(va)
    try:
        t = rcread.start(a); r = rcbatch.run([(0, t, va, z)], list(rcread.L0_flags(a)[0]))[0]; d = rcread.dist(r)
    except Exception as e: t, d = "", type(e).__name__ + " " + str(e)[:60]
    ok += d == 0
    print(a, z, "rows", d, "switch" if "switch (" in t else "NO switch in the text", (r.get("err") or "")[:80])
print(n, "functions,", m, "with a subtract chain, exact", ok)
