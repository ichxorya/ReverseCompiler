"""retp.py ADDR..: the returns when exits() starts: value, setters of its variable, hand-over register"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rclow
O = rclow.Lift.exits
def E(self):
    self.scan()
    for i in self.order:
        for s in self.B[i].S:
            if s.kind == "ret" and s.e is not None:
                D = [self.show(d, {}) for _, d in [(i, d) for i in self.order for d in self.B[i].S if d.kind == "def" and d.d == s.e.x]] if s.e.op == "r" else []
                print("  block", i, "pred", self.B[i].pred, "alone", len(self.B[i].S) == 1, "value", self.show(s, {}), "from", self.handover(s)[1], "set by", D[:6])
    return O(self)
rclow.Lift.exits = E
for a in sys.argv[1:]:
    print(a); rclow.Lift(a, {})
