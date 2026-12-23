"""tup.py ADDR LO HI < 'old ==> new' lines: the allocator's tuple list of the first text and of the changed one"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcread, rcreg, rcncol, rctruth
a, lo, hi = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
t = rcread.start(a); q = t
for ln in sys.stdin.read().split("\n"):
    if "==>" in ln:
        o, n = [x.strip().replace("\\n", "\n") for x in ln.split("==>")]
        if o not in q: print("not found", o)
        q = q.replace(o, n)
va, size = int(a, 16), rctruth.size_of(a); fl = list(rcread.L0_flags(a)[0])
for x in (t, q) if q != t else (t,):
    f = rcreg.record([(0, x, va, size)], fl)[0]; print("---- tuples", f["n"])
    for r in f["tuples"][lo - 1:hi]: print(rcncol.fmt_tuple(r))
