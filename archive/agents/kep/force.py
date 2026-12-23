import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcforce, rcread, rctruth
if __name__ == "__main__":
    for a in sys.argv[1:]:
        t = rcread.start(a); R = rcforce.sweep(t, list(rcread.L0_flags(a)[0]), int(a, 16), rctruth.size_of(a))
        print("==", a)
        for r in sorted(R if isinstance(R, list) else R[0], key=lambda r: r[0])[:12]: print("  ", r)
