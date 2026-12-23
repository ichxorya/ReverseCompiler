"""calls.py ADDR..: every call of the function as the lifter sees it: target, source of the signature, arguments taken, what lies in the
argument registers behind them, the axes"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rclow, rcread
for a in sys.argv[1:]:
    L = rclow.Lift(a, {})
    print("==", a, "params", L.params, "ret", L.ret, "extra", L.extra)
    for c in L.dec.calls:
        s = c.x.get("sig") or {}
        print("   call %x -> %s src %s sig %s args %d nsig %s" % (L.ins[c.ins].addr & 0xffff, "%x" % c.x["target"] if c.x["target"] else "ind", s.get("src"),
              "".join(k[0] for k in s.get("args", [])), len(L.args[c.ins]), c.x.get("nsig")))
    print("   axes", {k: v for k, v in rclow.axes(L).items() if k not in ("vars", "form")})
