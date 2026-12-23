"""modflags.py: the compiler's command line of every object file (LF_BUILDINFO, S_BUILDINFO 0x114c, S_COMPILE3 0x113c of the game's debug
information) and the functions that come from it (section contributions) -> runs/low/flt_modflags.json"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, struct, sys, collections, re, bisect
import pdbfull as P
from pathlib import Path
R = Path(__file__).resolve().parents[1]
M = P.MSF(R / "local/game/pdb_1_10_163/Fallout4.pdb")
ipi = M.stream(4)
h, tb, te = struct.unpack_from("<III", ipi, 4)
o = h; off = []
while o < len(ipi):
    n = struct.unpack_from("<H", ipi, o)[0]; off.append(o + 2); o += 2 + n
def s(i):
    if i < tb or i - tb >= len(off): return ""
    x = off[i - tb]; k = struct.unpack_from("<H", ipi, x)[0]
    if k == 0x1605:
        sub = struct.unpack_from("<I", ipi, x + 2)[0]
        t = ipi[x + 6:ipi.index(b"\0", x + 6)].decode("latin1")
        return (s(sub) if sub else "") + t
    if k == 0x1604:
        n = struct.unpack_from("<I", ipi, x + 2)[0]
        return "".join(s(j) for j in struct.unpack_from("<%dI" % n, ipi, x + 6))
    return ""
def build(i):
    x = off[i - tb]; n = struct.unpack_from("<H", ipi, x + 2)[0]
    return [s(j) for j in struct.unpack_from("<%dI" % n, ipi, x + 4)]
dbi, mods = P.modules(M)
out = []
C = collections.Counter(); ver = collections.Counter(); nob = collections.Counter()
for k, m in enumerate(mods):
    e = {"obj": m["obj"], "mod": m["module"], "flags": None, "ver": None, "lang": None, "cf": None}
    if m["stream"] != 0xFFFF and m["sym"] > 4:
        q = M.stream(m["stream"]); o = 4
        while o + 4 <= m["sym"]:
            n, t = struct.unpack_from("<HH", q, o)
            if t == 0x114C:
                b = build(struct.unpack_from("<I", q, o + 4)[0])
                a = re.sub(r'-(?:I|D|external:I|FI)\s*(?:"[^"]*"|\S+)', "", b[4]) if len(b) > 4 else ""
                a = re.sub(r'-(?:D|I)"[^"]*"', "", a)
                e["flags"] = " ".join(a.split()); e["src"] = b[2]
            elif t == 0x113C:
                fl, mc, f1, f2, f3, f4, b1, b2, b3, b4 = struct.unpack_from("<IHHHHHHHHH", q, o + 4)
                e["ver"] = "%d.%d.%d.%d" % (b1, b2, b3, b4); e["lang"] = fl & 0xFF; e["cf"] = fl >> 8
                nm = q[o + 4 + 22:q.index(b"\0", o + 4 + 22)].decode("latin1"); e["comp"] = nm
            o += 2 + n
    out.append(e)
    if e["flags"] is not None: C[e["flags"]] += 1
    else: nob[(e["ver"], e["lang"], e["cf"])] += 1
    ver[(e["ver"], e["lang"])] += 1
print(len(mods), "modules;", sum(C.values()), "with a command line")
json.dump(out, open(R / "data/flt_mods.json", "w"))
for f, n in C.most_common(60): print(n, f[:330])
print(ver.most_common(30)); print(nob.most_common(30))
