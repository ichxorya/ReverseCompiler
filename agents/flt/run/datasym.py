"""datasym.py: every data symbol of the game's debug information with its address: public names (S_PUB32) and typed globals / statics (S_GDATA32,
S_LDATA32, also those of the module streams) -> data/flt_datasym.json {"lit": {addr: name}, "sym": {addr: [name, size, type kind, global]}}
`__real@xxxxxxxx` is the name the compiler gives the storage of a float literal: every other read-only place is an object of the source"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, struct, sys, collections
import pdbfull as P
from pathlib import Path
R = Path(__file__).resolve().parents[1]
M = P.MSF(R / "local/game/pdb_1_10_163/Fallout4.pdb")
dbi, mods = P.modules(M)
SEC = P._sections(M, dbi, None)
T = P.Types(M) if hasattr(P, "Types") else None
srs = struct.unpack_from("<H", dbi, 20)[0]                    # symbol record stream
B = 0x140000000


def recs(s, o=0, end=None):
    end = len(s) if end is None else end
    while o + 4 <= end:
        n, k = struct.unpack_from("<HH", s, o)
        yield k, o + 4, n - 2
        o += 2 + n


lit, sym, pub = {}, {}, {}
cnt = collections.Counter()


def data(s, o, n, glob, mod):
    ti, off, seg = struct.unpack_from("<IIH", s, o)
    if not 0 < seg <= len(SEC):
        return
    a = B + SEC[seg - 1] + off
    e = s.index(b"\0", o + 10)
    nm = s[o + 10:e].decode("latin1")
    old = sym.get(a)
    if old is None or (glob and not old[2]):
        sym[a] = [nm, ti, glob]


s = M.stream(srs)
for k, o, n in recs(s):
    cnt[hex(k)] += 1
    if k == 0x110E:
        fl, off, seg = struct.unpack_from("<IIH", s, o)
        if 0 < seg <= len(SEC) and not fl & 2:
            nm = s[o + 10:s.index(b"\0", o + 10)].decode("latin1")
            a = B + SEC[seg - 1] + off
            if nm.startswith(("__real@", "__xmm@", "__mask@")):
                lit[a] = nm
            else:
                pub.setdefault(a, nm)
    elif k in (0x110C, 0x110D):
        data(s, o, n, k == 0x110D, None)
print(cnt.most_common(12), len(lit), len(sym), len(pub))
for m in mods:
    if m["stream"] == 0xFFFF or m["sym"] <= 4:
        continue
    q = M.stream(m["stream"])
    for k, o, n in recs(q, 4, m["sym"]):
        if k in (0x110C, 0x110D):
            cnt["mod" + hex(k)] += 1
            data(q, o, n, k == 0x110D, m)
print(cnt.most_common(16), len(sym))
size = {}
tp = {}
for a, (nm, ti, g) in sym.items():
    if ti not in size:
        try:
            size[ti] = T.size(ti)
        except Exception:
            size[ti] = None
        try:
            tp[ti] = T.decl(ti)
        except Exception:
            tp[ti] = "?"
out = {"lit": {hex(a): n for a, n in sorted(lit.items())}, "sym": {hex(a): [v[0], size[v[1]], tp[v[1]], int(v[2])] for a, v in sorted(sym.items())},
       "pub": {hex(a): n for a, n in sorted(pub.items()) if a not in sym}}
json.dump(out, open(R / "data/flt_datasym.json", "w"))
print(len(out["lit"]), len(out["sym"]), len(out["pub"]))
