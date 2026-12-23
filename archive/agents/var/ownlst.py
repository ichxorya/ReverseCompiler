"""ownlst.py ADDR ..: rows of the first text and of every single `own w v` form"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rcalt
from alttest import *
if __name__ == "__main__":
    import rctruth
    A = sys.argv[1:][:60]
    H = [(int(a, 16), rctruth.size_of(a)) for a in A]
    for a, z, b, q in f(H): print(a, z, "first", b, " ", {k: r for k, r in q.items() if k[:3] == "own"})
