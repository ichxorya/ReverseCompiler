"""fpruns.py: which part of the code comes from which command line -> data/flt_fpruns.json: [[start, end, key]], key = "fast" / "precise" /
"?" + " GS" + " O1"; from the section contributions of the game's debug information and flt_mods.json (modflags.py)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, struct, sys, collections
import pdbfull as P
from pathlib import Path
R = Path(__file__).resolve().parents[1]
M = P.MSF(R / "local/game/pdb_1_10_163/Fallout4.pdb")
dbi, mods = P.modules(M)
SEC = P._sections(M, dbi, None)
E = json.load(open(R / "data/flt_mods.json"))
modsz, secsz = struct.unpack_from("<ii", dbi, 24)
o = 64 + modsz
ver = struct.unpack_from("<I", dbi, o)[0]
print(hex(ver), secsz)
step = 28 if ver == 0xF12EBA2D else 32
rows = []
for p in range(o + 4, o + secsz - step + 1, step):
    sec, off, size, ch, mod = struct.unpack_from("<HxxiiIH", dbi, p)
    if ch & 0x20000000 and 0 < sec <= len(SEC):
        rows.append((0x140000000 + SEC[sec - 1] + off, size, mod))
rows.sort()
def key(m):
    e = E[m]
    f = e["flags"]
    if f is None:
        return "? " + (e["mod"].replace("\\", "/").split("/")[-1])[:40]
    w = f.split()
    fp = "fast" if "-fp:fast" in w else "precise"
    return fp + (" GS" if "-GS" in w else "") + (" O1" if "-O1" in w or "-Os" in w else "") + (" Od" if "-Od" in w else "")
c, b = collections.Counter(), collections.Counter()
run = []
for a, z, m in rows:
    k = key(m)
    c[k] += 1; b[k] += z
    if run and run[-1][2] == k and a - run[-1][1] < 64:
        run[-1][1] = a + z
    else:
        run.append([a, a + z, k])
print(len(rows), "code contributions,", len(run), "runs")
for k, n in c.most_common(40): print("%-46s %7d %9d B" % (k, n, b[k]))
json.dump(run, open(R / "data/flt_fpruns.json", "w"))
import bisect
S = [r[0] for r in run]
for a in ("0x1428edd00", "0x1420ff4b0", "0x141c6cc00", "0x140297bd0", "0x141b05880", "0x142aef1d0", "0x1416f15b0", "0x14150eb00", "0x141a3c440", "0x1423d0830", "0x14245a270", "0x1409be180", "0x140217400"):
    i = bisect.bisect_right(S, int(a, 16)) - 1
    print(a, run[i][2] if run[i][0] <= int(a, 16) < run[i][1] else None)
