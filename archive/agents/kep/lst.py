import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcfn, rctruth
for a in sys.argv[1:]:
    F = rcfn.Fn(int(a, 16), rctruth.size_of(a)); print("==", a, " | ".join("%x %s" % (y.addr & 0xffff, y.text.replace("qword ptr ", "q").replace("dword ptr ", "d").replace("byte ptr ", "b")) for y in F.ins))
