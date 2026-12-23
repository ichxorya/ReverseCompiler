"""narrowand.py OUT[,OUT] : functions of stored first-text runs where the game keeps a 4-byte load / and and the text gives a byte-size one
(or the other way round), with the rows left"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json
import re
import sys

W = in_project("runs/low/")
wide, narrow = [], []
for q in sys.argv[1].split(","):
    for r in json.load(open(W + q + ".json")):
        if not r[2] or not isinstance(r[4], list):
            continue
        G = [x for t in r[4] for x in t[1]]
        O = [x for t in r[4] for x in t[2]]
        g = [x for x in G if re.search(r" (and|test) (eax|ecx|edx|ebx|esi|edi|ebp|r\d+d), ", x)]
        o = [x for x in O if re.search(r" (and|test) (al|cl|dl|bl|sil|dil|bpl|r\d+b), ", x)]
        g2 = [x for x in G if re.search(r" (and|test) (al|cl|dl|bl|sil|dil|bpl|r\d+b), ", x)]
        o2 = [x for x in O if re.search(r" (and|test) (eax|ecx|edx|ebx|esi|edi|ebp|r\d+d), ", x)]
        if g and o:
            wide.append((r[2], r[1], r[0], g[0], o[0]))
        elif g2 and o2:
            narrow.append((r[2], r[1], r[0], g2[0], o2[0]))
for name, L in (("game keeps 4 bytes, ours a byte", wide), ("game a byte, ours 4 bytes", narrow)):
    print(name, len(L))
    for x in sorted(L)[:14]:
        print("   rows %3d size %4d %s   G%s   O%s" % (x[0], x[1], x[2], x[3][:38], x[4][:38]))
