import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rclow, rcszo
o = rcszo.Rules.argbytes
def f(self):
    for i in self.order:
        for s in self.B[i].S:
            for n in s.nodes():
                if n.op == "call":
                    print("call", n.x.get("t") and hex(n.x["t"]), n.x["ts"])
                    for a in n.a:
                        print("    ", a, a.op, a.x, a.T, [(d.loc, d.size, d.entry, d.st and repr(d.st.e), d.st and d.st.e.T) for d in (a.d or [])])
    r = o(self); print("argn", self.argn); return r
rcszo.Rules.argbytes = f
for x in sys.argv[1:]: rclow.Lift(x)
