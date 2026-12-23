"""subx.py ADDR < texts separated by a line '====': whole texts (from the line with the signature or struct on; the head of the first text is put in front), rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth
a = sys.argv[1]; t = rcread.start(a, {}); s = rcread.Src(t); h = "\n".join(s.head[:-1]) + "\n"
T = [("base", t)] + [(i + 1, h + x.strip() + "\n") for i, x in enumerate(sys.stdin.read().split("====")) if x.strip()]
va, size = int(a, 16), rctruth.size_of(a)
R = rcbatch.run([(k, q, va, size) for k, q in T], list(rcread.L0_flags(a)[0]))
for k, q in T:
    print("==", k, rcread.dist(R[k]), str(R[k].get("err") or "")[:300])
    for d in R[k].get("diff") or [] if "diff" in sys.argv else []: print("   %s | %s | %s" % (d[0], "; ".join(str(i)[:60] for i in d[1])[:200], "; ".join(str(i)[:60] for i in d[2])[:200]))
