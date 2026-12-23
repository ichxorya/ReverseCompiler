"""endl.py ADDR k=v POINT ..: jumps, labels and the last instructions of the list of the first text at points"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcil0, rcread
a = sys.argv[1]; o = dict(x.split("=") for x in sys.argv[2:] if "=" in x)
t = rcread.start(a, o); t = t[0] if isinstance(t, tuple) else t
for pt in [x for x in sys.argv[2:] if "=" not in x]:
    r = rcil0.capture(t, list(rcread.L0_flags(a)[0]), point=pt)["funcs"]
    for k, F in r.items():
        F = F if isinstance(F, dict) else F[-1]
        if "rt_fn" not in k: continue
        L = rcil0.lines(F, False); print("==", pt, len(L))
        for i, ln in enumerate(L):
            if i > len(L) - 14 or "@L" in ln or ln.strip().startswith("L") and ln.strip().endswith(":") or " t17 <-" in ln or " t1 <-" in ln: print("  ", ln[:90].replace("; line 1",""))
