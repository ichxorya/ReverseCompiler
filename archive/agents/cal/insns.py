"""dis.py ADDR [lo hi]: the game's instructions (last four digits lo..hi)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcfn, rctruth
a = int(sys.argv[1], 16)
F = rcfn.Fn(a, rctruth.size_of(hex(a)))
lo, hi = (int(sys.argv[2], 16), int(sys.argv[3], 16)) if len(sys.argv) > 3 else (0, 0xffff)
for i in F.ins:
    if lo <= i.addr & 0xffff <= hi: print("%x %s" % (i.addr & 0xffff, i.text))
