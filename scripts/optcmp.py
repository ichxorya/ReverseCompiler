"""optcmp.py OPT=VALUE[,OPT=VALUE..] ADDR..|@LIST.json|N SEED [MIN MAX] [text=1]: the first text with these options against the default: rows of both, for the functions
whose text changes.  One process, no lock: for looking; opttest.py measures"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, time
import rcread, rcbatch, rctruth, rclow
O = dict(x.split("=", 1) for x in sys.argv[1].split(",")); R = [x for x in sys.argv[2:] if x != "text=1"]; TX = "text=1" in sys.argv
if R[0][:2] == "0x" or R[0][0] == "@":
    A = [x for a in R for x in (json.load(open(a[1:])) if a[0] == "@" else [a])]
else:
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    lo, hi = (int(x) for x in (R[2:4] or (24, 900)))
    F = [f for f in F if lo <= f[1] <= hi]; random.Random(int(R[1])).shuffle(F); A = [hex(a) for a, z in F[:int(R[0])]]
S = []; t0 = time.time()
for a in A:
    z = rctruth.size_of(a)
    try:
        x, y = rcread.start(a), rcread.start(a, O)
    except rclow.Unsupported as e: continue
    except Exception as e:
        print(a, type(e).__name__, str(e)[:120]); continue
    if x == y: continue
    r = rcbatch.run([(0, x, int(a, 16), z), (1, y, int(a, 16), z)], list(rcread.L0_flags(a)[0]))
    d = [rcread.dist(r[i]) for i in (0, 1)]; S.append((a, z, d[0], d[1]))
    if len(A) < 60 or TX: print(a, z, "default", d[0], "with", sys.argv[1], d[1], r[0].get("err") or "", r[1].get("err") or "")
    if TX: print("\n".join(x.split("\n")[8:]))
n = len(S)
print("%d functions, %d texts change, %.0f s; exact: default %d, with the options %d; default has fewer rows %d, more %d" % (len(A), n, time.time() - t0, sum(s[2] == 0 for s in S),
      sum(s[3] == 0 for s in S), sum(s[2] < s[3] for s in S), sum(s[2] > s[3] for s in S)))
print("exact only by default:", [s for s in S if s[2] == 0 and s[3]][:14]); print("exact only with the options:", [s for s in S if s[3] == 0 and s[2]][:14])
if len(A) >= 60: json.dump(S, open(in_project("runs/low/optcmp_%s.json") % sys.argv[1].replace("=", "").replace(",", "_"), "w"))   # optcmp_last: all changed functions
