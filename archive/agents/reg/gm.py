import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rclow
L = rclow.Lift(sys.argv[1], {}); print("early", L.early(), "keeps", L.keeps)
for i, x in enumerate(L.ins): print(i, L.blk[i], str(x)[:80], "<-", ) if False else print(i, "b%d" % L.blk[i], str(x)[:78], L.chosen(i) or "", "win" if L.window("rax", i) else "")
