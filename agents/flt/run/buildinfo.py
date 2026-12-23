import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, struct, sys, collections
import pdbfull as P
from pathlib import Path
R = Path(__file__).resolve().parents[1]
M = P.MSF(R / "local/game/pdb_1_10_163/Fallout4.pdb")
ipi = M.stream(4)
h, tb, te = struct.unpack_from("<III", ipi, 4)
o = h; off = []
while o < len(ipi):
    n = struct.unpack_from("<H", ipi, o)[0]; off.append(o + 2); o += 2 + n
c = collections.Counter(struct.unpack_from("<H", ipi, x)[0] for x in off)
print("ipi records", {hex(k): v for k, v in c.items()})
bi = [i for i, x in enumerate(off) if struct.unpack_from("<H", ipi, x)[0] == 0x1603]
def s(i):
    if i < tb or i - tb >= len(off): return "?%x" % i
    x = off[i - tb]; k = struct.unpack_from("<H", ipi, x)[0]
    if k == 0x1605:
        sub = struct.unpack_from("<I", ipi, x + 2)[0]
        t = ipi[x + 6:ipi.index(b"\0", x + 6)].decode("latin1")
        return (s(sub) if sub else "") + t
    if k == 0x1604:
        n = struct.unpack_from("<I", ipi, x + 2)[0]
        return "".join(s(j) for j in struct.unpack_from("<%dI" % n, ipi, x + 6))
    return "k%x" % k
for i in bi[:4]:
    x = off[i]; n = struct.unpack_from("<H", ipi, x + 2)[0]; print([s(j)[:400] for j in struct.unpack_from("<%dI" % n, ipi, x + 4)])
