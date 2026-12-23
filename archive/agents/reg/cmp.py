"""cmp.py ADDR ..: compact view of the root: instructions around it, game beside ours, and the reason"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcread, rcreg, rctruth
for a in sys.argv[1:]:
    t = rcread.start(a, {"whole": "0", "rank": "0", "stay": "0", "keep": "0", "early": "0", "zero": "0"}); size = rctruth.size_of(a)
    r = rcreg.study([(0, t, int(a, 16), size)], list(rcread.L0_flags(a)[0]))[0]
    print("####", a, size, r.get("why", ""), end=" ")
    if not r.get("reg"): print(); continue
    print(rcreg.reason(r))
    if r["root"] is None: continue
    if "at" not in r: continue
    d = r["rec"]["order"][r["root"]]; at = r["at"]
    M = rcreg.pairing(r["G"], r["O"])
    for i in range(max(0, at - 7), min(len(r["O"]), at + 8)):
        g, o = rcreg.body(r["G"][i]), rcreg.body(r["O"][i])
        print("   %3d %-42s %s" % (i, o, "" if rcreg.toks(o) == rcreg.toks(g) and rcreg.plainkey(r["G"][i]) == rcreg.plainkey(r["O"][i]) else g))
