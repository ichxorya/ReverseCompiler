"""shape.py FILE.cpp [flags]: the address shape GetShapeAndOffset 10055b00 writes for every memory access MapPointsAtSets 100541f0 numbers,
with the access' set number"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rctrace
def run(text, flags=("/O2",)):
    t = rctrace.Tracer(); out = []; S = {"in": 0}
    def me(t, c): S["in"] = 1; out.append("-- function"); return 1
    def ml(t, c, s): S["in"] = 0
    def ge(t, c):
        return (c.ecx, c.edx, t.arg(c, 0), t.arg(c, 1), t.arg(c, 2)) if S["in"] else None
    def gl(t, c, s):
        if not s: return
        b, st, n, off, cnt = s
        k = t.u8(b + 0xc); op = t.u32(b + 8)
        sym = t.u32(b + 0x24) if k in (1, 2) else 0
        name = "".join(chr(t.u8(st + i)) for i in range(min(60, t.u32(n)))) if c.eax else "-"
        out.append("  base kind %d op %x sym %x (+18 %x flags %02x %02x)  -> %d %r off %d parts %d" % (k, op, sym, t.u32(sym + 0x18) if sym else 0, t.u8(sym + 9) if sym else 0, t.u8(sym + 10) if sym else 0, c.eax & 0xff, name, t.i32(off), t.u32(cnt)))
    t.on("MapPointsAtSets", enter=me, leave=ml); t.on("GetShapeAndOffset", enter=ge, leave=gl)
    r = t.run(text, list(flags)); return out, r
if __name__ == "__main__":
    out, r = run(open(sys.argv[1]).read(), sys.argv[2].split(",") if len(sys.argv) > 2 else ("/O2",)); print("\n".join(out))
