"""ab.py opt[,opt] ADDR ..: rows of the first text with and without options"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth
O = sys.argv[1].split(",")
for a in sys.argv[2:]:
    va, size = int(a, 16), rctruth.size_of(a)
    try: T = [rcread.start(a), rcread.start(a, {o: "0" for o in O})]
    except Exception as e:
        import traceback; print(a, traceback.format_exc()[-300:]); continue
    R = rcbatch.run([(i, t, va, size) for i, t in enumerate(T)], list(rcread.L0_flags(a)[0]))
    print(a, size, "with", rcread.dist(R[0]), "without", rcread.dist(R[1]), "" if T[0] != T[1] else "same text")
