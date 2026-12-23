import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rclow, rcread
for a in sys.argv[1:]:
    if a[0] != "0": print("=====", a); continue
    A, B = rcread.start(a, {"whole": "0"}).split("\n"), rcread.start(a).split("\n")
    n = [x.strip() for x in B if x not in A and "*(C" in x or x not in A and "*(B" in x or x not in A and "__m128" in x]
    I = rclow.Lift(a, {}).ins; out = []
    for i, x in enumerate(I):
        if x.mn.startswith("mov") and x.ops[0].k == "m" and x.ops[1].k == "r":
            r = x.ops[1].reg
            j = next((j for j in range(i - 1, max(-1, i - 8), -1) if I[j].ops and I[j].ops[0].k == "r" and I[j].ops[0].reg == r), None)
            if j is not None and I[j].mn.startswith("mov") and I[j].ops[1].k == "m": out.append("%d:%d %s" % (j, i, r))
    print(a, n[:3], " | ".join(out[:14]))
