"""drow.py FIRST.json ADDR ..: the stored differing rows of these functions (game | ours), short"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
R = {r[0]: r for r in json.load(open(in_project("runs/low/%s.json") % sys.argv[1]))}
for a in sys.argv[2:]:
    r = R[a]; print("==", a, r[1], "B rows", r[2])
    for tag, G, O in r[4]:
        g = "; ".join(x.split(None, 1)[1] for x in G); o = "; ".join(x.split(None, 1)[1] for x in O)
        print("   %-8s %-70s | %s" % (tag, g[:200], o[:200]))
