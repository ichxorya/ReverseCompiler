"""disa.py ADDR ..: the game's instructions with block borders"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcdec
for a in sys.argv[1:]:
    fn = rcdec.Dec(a, {"join": 1}).fn
    print("==", a)
    T = {x.ops[0].val for x in fn.ins if x.mn[0] == "j" and x.ops and x.ops[0].k == "i"}
    for x in fn.ins: print("%s %x %s" % (">" if x.addr in T else " ", x.addr & 0xffffff, x.text))
