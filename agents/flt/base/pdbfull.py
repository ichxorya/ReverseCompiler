"""The full PDB of the 2019-10-20 PC development build (PC_PDB_2019, allowed by the standards for names and layouts):
per-function skeletons for the prompts (owner 2026-12-04).

The library's PDB facts (rc/pdbinfo.py) carry names only. The PDB itself (local/game/pc_dev_2019/Fallout4.pdb, private,
never packaged) also has every type record (1.3 million), every local with its type and frame offset, and the line
table of every function: which code offsets come from which source line, including the lines of inlined helpers in
their header files. 8,953 of the 9,123 open functions (2026-12-04) are tier "high": the same bytes as 1.10.163 up to
relocations, so their line tables and frames describe our target exactly.

  python rc/pdbfull.py build           index the debug file, write local/pdbfull/<addr>.json for every function in
                                       local/pdbfull_map.json (pairs of our address and the developer build's)
  python rc/pdbfull.py show <addr>     print the skeleton block of one function
  python rc/pdbfull.py type <name>     print one type's layout

Use: pdbfull.block(addr) -> prompt text or ""; pdbfull.line_marks(addr) -> {code offset: "File.cpp:123"}.
Only base file names leave this module (standards Q10: no internal paths in submissions)."""
import json
import os
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from rcpath import ROOT  # noqa: E402
PDB = ROOT / "local" / "game" / "pc_dev_2019" / "Fallout4.pdb"
OUT = ROOT / "local" / "pdbfull"
IMAGE_BASE = 0x140000000


# --------------------------------------------------------------------------- MSF

class MSF:
    def __init__(self, path):
        self.f = open(path, "rb")
        sb = self.f.read(56)
        if sb[:24] != b"Microsoft C/C++ MSF 7.00":
            raise ValueError("not an MSF 7.00 file")
        self.bs, _, _, ndir, _, bmap = struct.unpack("<6I", sb[32:56])
        nblk = (ndir + self.bs - 1) // self.bs
        self.f.seek(bmap * self.bs)
        dblocks = struct.unpack("<%dI" % nblk, self.f.read(4 * nblk))
        d = b"".join(self._blk(b) for b in dblocks)[:ndir]
        n = struct.unpack_from("<I", d, 0)[0]
        self.sizes = list(struct.unpack_from("<%dI" % n, d, 4))
        off = 4 + 4 * n
        self.blocks = []
        for s in self.sizes:
            k = 0 if s == 0xFFFFFFFF else (s + self.bs - 1) // self.bs
            self.blocks.append(struct.unpack_from("<%dI" % k, d, off))
            off += 4 * k

    def _blk(self, b):
        self.f.seek(b * self.bs)
        return self.f.read(self.bs)

    def stream(self, i):
        s = self.sizes[i]
        if s == 0xFFFFFFFF or i >= len(self.sizes):
            return b""
        out = bytearray()
        bl = self.blocks[i]
        j = 0
        while j < len(bl):                                  # read runs of consecutive blocks in one go
            k = j
            while k + 1 < len(bl) and bl[k + 1] == bl[k] + 1:
                k += 1
            self.f.seek(bl[j] * self.bs)
            out += self.f.read((k - j + 1) * self.bs)
            j = k + 1
        return bytes(out[:s])


def _numeric(b, o):
    """CodeView numeric leaf at b[o:] -> (value, new offset)."""
    v = struct.unpack_from("<H", b, o)[0]
    if v < 0x8000:
        return v, o + 2
    fmt = {0x8000: "<b", 0x8001: "<h", 0x8002: "<H", 0x8003: "<i", 0x8004: "<I", 0x8009: "<q", 0x800a: "<Q"}.get(v)
    if not fmt:
        return 0, o + 2
    return struct.unpack_from(fmt, b, o + 2)[0], o + 2 + struct.calcsize(fmt)


def _cstr(b, o):
    e = b.index(b"\0", o)
    return b[o:e].decode("latin-1"), e + 1


# --------------------------------------------------------------------------- types

BUILTIN = {0x00: "void", 0x03: "void", 0x08: "HRESULT", 0x10: "signed char", 0x20: "unsigned char", 0x70: "char",
           0x71: "wchar_t", 0x11: "short", 0x21: "unsigned short", 0x12: "long", 0x22: "unsigned long",
           0x13: "__int64", 0x23: "unsigned __int64", 0x74: "int", 0x75: "unsigned int", 0x76: "__int64",
           0x77: "unsigned __int64", 0x72: "short", 0x73: "unsigned short", 0x68: "signed char",
           0x69: "unsigned char", 0x40: "float", 0x41: "double", 0x42: "long double", 0x30: "bool", 0x31: "short",
           0x32: "int", 0x33: "__int64", 0x7a: "char16_t", 0x7b: "char32_t"}
BSIZE = {"void": 0, "HRESULT": 4, "signed char": 1, "unsigned char": 1, "char": 1, "wchar_t": 2, "short": 2,
         "unsigned short": 2, "long": 4, "unsigned long": 4, "__int64": 8, "unsigned __int64": 8, "int": 4,
         "unsigned int": 4, "float": 4, "double": 8, "long double": 8, "bool": 1, "char16_t": 2, "char32_t": 4}
UDT = (0x1504, 0x1505, 0x1506, 0x1507)


class Types:
    def __init__(self, msf):
        t = msf.stream(2)
        hsz, self.tb, self.te = struct.unpack_from("<III", t, 4)
        self.t = t
        self.offs = []
        o = hsz
        while o < len(t):
            ln = struct.unpack_from("<H", t, o)[0]
            self.offs.append(o + 2)
            o += 2 + ln
        self._full = None
        self._msf, self._ipi = msf, None

    def func_id(self, i):
        """IPI id (S_INLINESITE inlinee) -> 'Class::name' from LF_FUNC_ID (0x1601) / LF_MFUNC_ID (0x1602)."""
        if self._ipi is None:
            self._ipi = {}
            try:
                s = self._msf.stream(4)
                hsz, tb, _te = struct.unpack_from("<III", s, 4)
                o, ti = hsz, tb
                while o + 4 <= len(s):
                    ln, kind = struct.unpack_from("<HH", s, o)
                    if kind in (0x1601, 0x1602):
                        a, typ = struct.unpack_from("<II", s, o + 4)
                        nm, _ = _cstr(s, o + 12)
                        self._ipi[ti] = (kind, a, nm)
                    o, ti = o + 2 + ln, ti + 1
            except Exception:
                pass
        k = self._ipi.get(i)
        if not k:
            return None
        kind, a, nm = k
        if kind == 0x1602:
            try:
                return "%s::%s" % (self.decl(a), nm)
            except Exception:
                return nm
        return nm

    def rec(self, ti):
        if ti < self.tb or ti >= self.te:
            return None, b"", 0
        o = self.offs[ti - self.tb]
        ln = struct.unpack_from("<H", self.t, o - 2)[0]
        kind = struct.unpack_from("<H", self.t, o)[0]
        return kind, self.t, o + 2

    def udt(self, ti):
        """-> dict for LF_CLASS/STRUCTURE/UNION/ENUM (property, field list, size, name)."""
        kind, b, o = self.rec(ti)
        if kind in (0x1504, 0x1505):
            count, prop, field, derived, vshape = struct.unpack_from("<HHIII", b, o)
            size, o2 = _numeric(b, o + 16)
            name, _ = _cstr(b, o2)
            return {"kind": "class" if kind == 0x1504 else "struct", "prop": prop, "field": field, "size": size,
                    "name": name, "vshape": vshape}
        if kind == 0x1506:
            count, prop, field = struct.unpack_from("<HHI", b, o)
            size, o2 = _numeric(b, o + 8)
            name, _ = _cstr(b, o2)
            return {"kind": "union", "prop": prop, "field": field, "size": size, "name": name}
        if kind == 0x1507:
            count, prop, utype, field = struct.unpack_from("<HHII", b, o)
            name, _ = _cstr(b, o + 12)
            return {"kind": "enum", "prop": prop, "field": field, "utype": utype, "name": name,
                    "size": self.size(utype)}
        return None

    def full(self, ti):
        """the defining record of a forward reference (same name), or ti itself."""
        u = self.udt(ti)
        if not u or not (u["prop"] & 0x80):
            return ti
        if self._full is None:
            self._full = {}
            for i in range(self.tb, self.te):
                k, b, o = self.rec(i)
                if k in UDT:
                    v = self.udt(i)
                    if v and not (v["prop"] & 0x80):
                        self._full.setdefault((v["kind"] == "enum", v["name"]), i)
        return self._full.get((u["kind"] == "enum", u["name"]), ti)

    def size(self, ti):
        if ti < 0x1000:
            if ti & 0xf00:
                return 8
            return BSIZE.get(BUILTIN.get(ti & 0xff, ""), 0)
        kind, b, o = self.rec(ti)
        if kind == 0x1001:
            return self.size(struct.unpack_from("<I", b, o)[0])
        if kind == 0x1002:
            return 8
        if kind == 0x1503:
            return _numeric(b, o + 8)[0]
        if kind in UDT:
            u = self.udt(self.full(ti))
            return u["size"] if u else 0
        if kind == 0x1205:
            return self.size(struct.unpack_from("<I", b, o)[0])
        return 0

    def args(self, ti):
        kind, b, o = self.rec(ti)
        if kind != 0x1201:
            return []
        n = struct.unpack_from("<I", b, o)[0]
        return list(struct.unpack_from("<%dI" % n, b, o + 4))

    def decl(self, ti, inner=""):
        """C++ declaration of `inner` with type ti (inner may be "" for a bare type name)."""
        sp = (" " + inner) if inner and not inner.startswith(("[", "(")) else inner
        if ti < 0x1000:
            base = BUILTIN.get(ti & 0xff, "T%x" % ti)
            if ti & 0xf00:
                return self.decl(ti & 0xff, "*" + inner)
            return base + sp
        kind, b, o = self.rec(ti)
        if kind == 0x1001:
            u, attr = struct.unpack_from("<IH", b, o)
            q = ("const " if attr & 1 else "") + ("volatile " if attr & 2 else "")
            uk = self.rec(u)[0] if u >= 0x1000 else None
            if uk == 0x1002 or (u < 0x1000 and u & 0xf00):
                return self.decl(u, q.strip() + " " + inner if inner else q.strip())
            return q + self.decl(u, inner)
        if kind == 0x1002:
            u, attr = struct.unpack_from("<II", b, o)
            mode = (attr >> 5) & 7
            star = {0: "*", 1: "&", 4: "&&"}.get(mode, "*")
            if attr & (1 << 10):
                star += "const"
            if attr & (1 << 12):
                star += " __restrict"
            uk = self.rec(u)[0] if u >= 0x1000 else None
            core = star + (" " + inner if inner and star[-1].isalpha() else inner)
            if uk in (0x1503, 0x1008, 0x1009):
                core = "(" + core + ")"
            return self.decl(u, core)
        if kind == 0x1503:
            elem = struct.unpack_from("<I", b, o)[0]
            total = _numeric(b, o + 8)[0]
            es = self.size(elem) or 1
            return self.decl(elem, inner + "[%d]" % (total // es))
        if kind in (0x1008, 0x1009):
            if kind == 0x1008:
                rv, cc, fa, pc, al = struct.unpack_from("<IBBHI", b, o)
            else:
                rv, cls, this, cc, fa, pc, al, adj = struct.unpack_from("<IIIBBHIi", b, o)
            a = ", ".join(self.decl(x) for x in self.args(al)) or "void"
            return self.decl(rv, inner + "(" + a + ")")
        if kind in UDT:
            u = self.udt(ti)
            return (u["name"] if u else "?") + sp
        if kind == 0x1205:
            return self.decl(struct.unpack_from("<I", b, o)[0], inner)
        return "T%x" % ti + sp

    def fields(self, fl):
        """members of field list fl -> [(kind, ...)]"""
        kind, b, o = self.rec(fl)
        out = []
        if kind != 0x1203:
            return out
        end = self.offs[fl - self.tb] - 2 + 2 + struct.unpack_from("<H", self.t, self.offs[fl - self.tb] - 2)[0]
        while o < end:
            lk = struct.unpack_from("<H", b, o)[0]
            o += 2
            if lk == 0x150d:                                   # LF_MEMBER
                attr, typ = struct.unpack_from("<HI", b, o)
                off, o = _numeric(b, o + 6)
                name, o = _cstr(b, o)
                out.append(("member", name, typ, off))
            elif lk == 0x1400:                                 # LF_BCLASS
                attr, typ = struct.unpack_from("<HI", b, o)
                off, o = _numeric(b, o + 6)
                out.append(("base", typ, off))
            elif lk in (0x1401, 0x1402):                       # LF_VBCLASS / LF_IVBCLASS
                attr, bt, vbp = struct.unpack_from("<HII", b, o)
                _, o = _numeric(b, o + 10)
                _, o = _numeric(b, o)
                out.append(("vbase", bt))
            elif lk == 0x1409:                                 # LF_VFUNCTAB
                o += 6
                out.append(("vfptr",))
            elif lk == 0x150e:                                 # LF_STMEMBER
                attr, typ = struct.unpack_from("<HI", b, o)
                name, o = _cstr(b, o + 6)
                out.append(("static", name, typ))
            elif lk == 0x150f:                                 # LF_METHOD
                cnt, ml = struct.unpack_from("<HI", b, o)
                name, o = _cstr(b, o + 6)
                out.append(("methods", name, ml, cnt))
            elif lk == 0x1511:                                 # LF_ONEMETHOD
                attr, typ = struct.unpack_from("<HI", b, o)
                o += 6
                if ((attr >> 2) & 7) in (4, 6):
                    o += 4
                name, o = _cstr(b, o)
                out.append(("method", name, typ, attr))
            elif lk == 0x1510:                                 # LF_NESTTYPE
                typ = struct.unpack_from("<I", b, o + 2)[0]
                name, o = _cstr(b, o + 6)
                out.append(("nested", name, typ))
            elif lk == 0x1502:                                 # LF_ENUMERATE
                val, o = _numeric(b, o + 2)
                name, o = _cstr(b, o)
                out.append(("enumerate", name, val))
            elif lk == 0x1404:                                 # LF_INDEX: continuation
                nxt = struct.unpack_from("<I", b, o + 2)[0]
                out += self.fields(nxt)
                o += 6
            else:
                break
            while o < end and b[o] >= 0xf0:                    # LF_PAD
                o += b[o] & 0x0f
        return out

    def vmethods(self, ml, cnt):
        """[(attr, type)] of an LF_METHODLIST"""
        kind, b, o = self.rec(ml)
        out = []
        for _ in range(cnt):
            attr, typ = struct.unpack_from("<HxxI", b, o)
            o += 8
            if ((attr >> 2) & 7) in (4, 6):
                o += 4
            out.append((attr, typ))
        return out

    def layout(self, ti, depth_names=None):
        """text layout of a UDT: header line + one line per base / vfptr / field, offsets in hex."""
        ti = self.full(ti)
        u = self.udt(ti)
        if not u:
            return None
        if u["kind"] == "enum":
            vals = [(n, v) for k, n, v in [f for f in self.fields(u["field"]) if f[0] == "enumerate"]]
            body = ", ".join("%s = %d" % (n, v) for n, v in vals[:40]) + (" ..." if len(vals) > 40 else "")
            return "enum %s : %s { %s };" % (u["name"], self.decl(u["utype"]), body)
        lines = ["%s %s  // size 0x%x" % (u["kind"], u["name"], u["size"])]
        virt = []
        for f in self.fields(u["field"]):
            if f[0] == "base":
                lines.append("  +0x%x base %s" % (f[2], self.decl(f[1])))
            elif f[0] == "vbase":
                lines.append("  virtual base %s" % self.decl(f[1]))
            elif f[0] == "vfptr":
                lines.append("  +0x0 vtable pointer")
            elif f[0] == "member":
                kind, b, o = self.rec(f[2]) if f[2] >= 0x1000 else (None, b"", 0)
                if kind == 0x1205:
                    bt, ln, pos = struct.unpack_from("<IBB", b, o)
                    lines.append("  +0x%x %s : %d  // bits %d-%d" % (f[3], self.decl(bt, f[1]), ln, pos, pos + ln - 1))
                else:
                    lines.append("  +0x%x %s;" % (f[3], self.decl(f[2], f[1])))
            elif f[0] == "method" and ((f[3] >> 2) & 7) in (1, 4, 5, 6):
                virt.append(f[1])
            elif f[0] == "methods":
                if any(((a >> 2) & 7) in (1, 4, 5, 6) for a, _ in self.vmethods(f[2], f[3])):
                    virt.append(f[1])
        if virt:
            lines.append("  virtual: " + ", ".join(dict.fromkeys(virt)))
        return "\n".join(lines)

    def find(self, name):
        if self._full is None:
            self.full(self.tb) if self.te > self.tb else None
            if self._full is None:
                self._full = {}
                for i in range(self.tb, self.te):
                    k, b, o = self.rec(i)
                    if k in UDT:
                        v = self.udt(i)
                        if v and not (v["prop"] & 0x80):
                            self._full.setdefault((v["kind"] == "enum", v["name"]), i)
        return self._full.get((False, name)) or self._full.get((True, name))

    def referenced(self, ti, out, depth=1):
        """UDT type indices reached from ti (through pointers, modifiers, arrays), up to `depth` levels of fields."""
        seen = set()

        def walk(t, d):
            if t < 0x1000 or t in seen:
                return
            seen.add(t)
            kind, b, o = self.rec(t)
            if kind in (0x1001, 0x1002, 0x1205):
                walk(struct.unpack_from("<I", b, o)[0], d)
            elif kind == 0x1503:
                walk(struct.unpack_from("<I", b, o)[0], d)
            elif kind in UDT:
                f = self.full(t)
                if f not in out:
                    out.append(f)
                if d > 0:
                    u = self.udt(f)
                    if u and u["kind"] != "enum":
                        for x in self.fields(u["field"]):
                            if x[0] == "member":
                                walk(x[2], d - 1)
                            elif x[0] == "base":
                                walk(x[1], d - 1)
        walk(ti, depth)
        return out


# --------------------------------------------------------------------------- modules: procs, locals, lines

def _names(msf):
    info = msf.stream(1)
    o = 28
    sz = struct.unpack_from("<I", info, o)[0]
    buf = info[o + 4:o + 4 + sz]
    o += 4 + sz
    size, cap = struct.unpack_from("<II", info, o)
    o += 8
    nw = struct.unpack_from("<I", info, o)[0]
    words = struct.unpack_from("<%dI" % nw, info, o + 4)
    o += 4 + 4 * nw
    nd = struct.unpack_from("<I", info, o)[0]
    o += 4 + 4 * nd
    present = [i for i in range(cap) if words[i // 32] >> (i % 32) & 1] if nw else []
    for _ in present:
        k, v = struct.unpack_from("<II", info, o)
        o += 8
        nm, _ = _cstr(buf, k)
        if nm == "/names":
            s = msf.stream(v)
            ln = struct.unpack_from("<I", s, 8)[0]
            return s[12:12 + ln]
    return b""


def _sections(msf, dbi, hdr):
    modsz, secsz, secmap, srcinfo, tsm, mfc, dbghdr, ecsz = struct.unpack_from("<iiiiiiIi", dbi, 24)
    o = 64 + modsz + secsz + secmap + srcinfo + tsm + ecsz
    idx = struct.unpack_from("<%dH" % (dbghdr // 2), dbi, o)
    sh = msf.stream(idx[5])
    return [struct.unpack_from("<I", sh, i + 12)[0] for i in range(0, len(sh), 40)]


def modules(msf):
    dbi = msf.stream(3)
    modsz = struct.unpack_from("<i", dbi, 24)[0]
    off, out = 64, []
    while off < 64 + modsz:
        ss, sb, c11, c13 = struct.unpack_from("<HIII", dbi, off + 34)
        mn, o = _cstr(dbi, off + 64)
        on, o = _cstr(dbi, o)
        out.append({"module": mn, "obj": on, "stream": ss, "sym": sb, "c11": c11, "c13": c13})
        off = (o + 3) & ~3
    return dbi, out


def _cv_uint(b, i):
    """CodeView compressed unsigned integer -> (value, next index); (None, i) on a bad lead byte."""
    if i >= len(b):
        return None, i
    x = b[i]
    if x & 0x80 == 0:
        return x, i + 1
    if x & 0xC0 == 0x80 and i + 1 < len(b):
        return ((x & 0x3F) << 8) | b[i + 1], i + 2
    if x & 0xE0 == 0xC0 and i + 3 < len(b):
        return ((x & 0x1F) << 24) | (b[i + 1] << 16) | (b[i + 2] << 8) | b[i + 3], i + 4
    return None, i


def _cv_sint(v):
    return -(v >> 1) if v & 1 else v >> 1


def _site_ranges(s, start, end):
    """S_INLINESITE binary annotations -> ([[lo, hi), ...] code offsets in the parent function, first line delta).
    Opcodes (cvinfo.h BinaryAnnotationOpcode): 1 CodeOffset, 2 ChangeCodeOffsetBase, 3 ChangeCodeOffset,
    4 ChangeCodeLength, 5 ChangeFile, 6 ChangeLineOffset, 7 ChangeLineEndDelta, 8 ChangeRangeKind,
    9 ChangeColumnStart, 10 ChangeColumnEndDelta, 11 ChangeCodeOffsetAndLineOffset,
    12 ChangeCodeLengthAndCodeOffset, 13 ChangeColumnEnd. A code offset change starts a point; a length closes it,
    else the next point does. A length does not move the offset: the next delta counts from the previous range's
    start (2026-12-21: 13,598 of 13,598 range ends on retail instruction boundaries over 15 tier-high functions,
    7,092 when a length moved the offset; work/liftraise/deinline/ann_probe.py)."""
    b = s[start:end]
    i, off, line, line0 = 0, 0, 0, None
    pts = []                                           # [start, length or None]
    while i < len(b):
        op, i = _cv_uint(b, i)
        if not op:                                     # 0 = padding / end
            break
        if op in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13):
            v, i = _cv_uint(b, i)
            if v is None:
                break
            if op == 1:
                off = v
                pts.append([off, None])
            elif op == 3:
                off += v
                pts.append([off, None])
            elif op == 4:
                if pts and pts[-1][1] is None:
                    pts[-1][1] = v
            elif op == 6:
                line += _cv_sint(v)
                if line0 is None:
                    line0 = line
        elif op == 11:
            v, i = _cv_uint(b, i)
            if v is None:
                break
            off += v & 0xF
            line += _cv_sint(v >> 4)
            if line0 is None:
                line0 = line
            pts.append([off, None])
        elif op == 12:
            ln_, i = _cv_uint(b, i)
            d, i = _cv_uint(b, i)
            if ln_ is None or d is None:
                break
            off += d
            pts.append([off, ln_])
        else:
            break
    rg = []
    for k, (lo, n) in enumerate(pts):
        hi = lo + n if n is not None else (pts[k + 1][0] if k + 1 < len(pts) else None)
        if hi is None or hi <= lo:
            continue
        if rg and rg[-1][1] == lo:
            rg[-1][1] = hi
        else:
            rg.append([lo, hi])
    return rg, line0


def scan(msf, want=None):
    """{rva: proc dict} for every S_GPROC32 / S_LPROC32 (only rvas in `want` when given)."""
    dbi, mods = modules(msf)
    secs = _sections(msf, dbi, None)
    names = _names(msf)
    procs = {}
    for m in mods:
        if m["stream"] == 0xFFFF or m["sym"] <= 4:
            continue
        s = msf.stream(m["stream"])
        o, stack, cur = 4, [], None
        here = {}
        while o + 4 <= m["sym"]:
            ln, kind = struct.unpack_from("<HH", s, o)
            body = o + 4
            if kind in (0x1110, 0x110f, 0x1146, 0x1147):
                par, end, nxt, plen, ds, de, typ, poff, seg, fl = struct.unpack_from("<IIIIIIIIHB", s, body)
                name, _ = _cstr(s, body + 35)
                rva = secs[seg - 1] + poff if 0 < seg <= len(secs) else None
                cur = {"name": name, "type": typ, "len": plen, "rva": rva, "seg": seg, "off": poff,
                       "obj": m["obj"], "locals": [], "blocks": 0, "static": kind in (0x110f, 0x1146),
                       "callsites": []}
                stack.append(("proc", cur))
            elif kind in (0x1103,):                            # S_BLOCK32: keep the code range (scope placement)
                _, _, blen, boff, bseg = struct.unpack_from("<IIIIH", s, body)
                stack.append(("block", (boff, blen)))
                if cur:
                    cur["blocks"] += 1
            elif kind in (0x114d, 0x115d):                     # S_INLINESITE(2): locals inside belong to an inlinee
                inl_id = struct.unpack_from("<I", s, body + 8)[0]
                if cur is not None:                            # 2026-12-15: the site's code ranges (binary annotations)
                    ann = body + 12 + (4 if kind == 0x115d else 0)
                    depth = sum(1 for k, _ in stack if k == "inl")
                    parent = next((v[1] for k, v in reversed(stack) if k == "inl"), None)
                    rg, line0 = _site_ranges(s, ann, o + 2 + ln)
                    cur.setdefault("sites", []).append([inl_id, o, depth, parent, rg, line0])
                stack.append(("inl", [inl_id, o]))   # [inlinee ItemId, site record offset]
            elif kind == 0x114e:                               # S_INLINESITE_END
                if stack and stack[-1][0] == "inl":
                    stack.pop()
            elif kind in (0x1111, 0x110b) and cur is not None:  # S_REGREL32 / S_BPREL32
                if kind == 0x1111:
                    roff, typ, reg = struct.unpack_from("<iIH", s, body)
                    name, _ = _cstr(s, body + 10)
                else:
                    (roff, typ), reg = struct.unpack_from("<iI", s, body), -1
                    name, _ = _cstr(s, body + 8)
                blk = next((v for k, v in reversed(stack) if k == "block"), None)
                cur["locals"].append([name, typ, reg, roff, sum(1 for k, _ in stack if k == "block"),
                                      [v for k, v in stack if k == "inl"],
                                      [blk[0] - cur["off"], blk[1]] if blk else None])
            elif kind == 0x113e and cur is not None:           # S_LOCAL: named local with live ranges (optimised debug info)
                typ, lfl = struct.unpack_from("<IH", s, body)
                name, _ = _cstr(s, body + 6)
                cur.setdefault("reglocals", []).append(
                    [name, typ, lfl, [], [v for k, v in stack if k == "inl"], sum(1 for k, _ in stack if k == "block")])
            elif kind in (0x1141, 0x1142, 0x1143, 0x1144, 0x1145) and cur is not None and cur.get("reglocals"):
                end_rec = o + 2 + ln                           # S_DEFRANGE_*: where the last S_LOCAL lives
                if kind == 0x1144:                             # FRAMEPOINTER_REL_FULL_SCOPE: frame offset, whole scope
                    cur["reglocals"][-1][3].append(["frame", struct.unpack_from("<i", s, body)[0], None, None, []])
                else:
                    if kind == 0x1141:
                        reg, _a = struct.unpack_from("<HH", s, body); loc, p = REGNAME.get(reg, "r%d" % reg), body + 4
                    elif kind == 0x1143:
                        reg, _a, par = struct.unpack_from("<HHI", s, body)
                        loc, p = "%s@%d" % (REGNAME.get(reg, "r%d" % reg), par & 0xFFF), body + 8
                    elif kind == 0x1142:
                        loc, p = "frame%+#x" % struct.unpack_from("<i", s, body)[0], body + 4
                    else:                                       # REGISTER_REL: base register + offset (spilled)
                        breg, _f, boff = struct.unpack_from("<HHi", s, body)
                        loc, p = "%s%+#x" % (REGNAME.get(breg, "r%d" % breg), boff), body + 8
                    rs, rsec, rcb = struct.unpack_from("<IHH", s, p)
                    st = secs[rsec - 1] + rs - cur["rva"] if 0 < rsec <= len(secs) and cur.get("rva") is not None else None
                    gaps = [list(struct.unpack_from("<HH", s, q)) for q in range(p + 8, end_rec - 3, 4)]
                    cur["reglocals"][-1][3].append([loc, st, rcb, kind, gaps])
            elif kind == 0x1139 and cur is not None:           # S_CALLSITEINFO
                coff, sec, _, typ = struct.unpack_from("<IHHI", s, body)
                cur["callsites"].append([coff, typ])
            elif kind == 0x0006:                               # S_END
                if stack:
                    k, p = stack.pop()
                    if k == "proc":
                        if p["rva"] is not None and (want is None or p["rva"] in want):
                            here[(p["seg"], p["off"])] = p
                            procs[p["rva"]] = p
                        cur = next((q for kk, q in reversed(stack) if kk == "proc"), None)
            o += 2 + ln
        if not here or not m["c13"]:
            continue
        c = s[m["sym"] + m["c11"]:m["sym"] + m["c11"] + m["c13"]]
        files, o = {}, 0
        subs = []
        while o + 8 <= len(c):
            k, ln = struct.unpack_from("<II", c, o)
            subs.append((k, o + 8, ln))
            o = (o + 8 + ln + 3) & ~3
        for k, o, ln in subs:
            if k == 0xF4:
                p = o
                while p < o + ln:
                    noff, cs = struct.unpack_from("<IB", c, p)
                    nm, _ = _cstr(names, noff) if noff < len(names) else ("?", 0)
                    files[p - o] = re.split(r"[\\/]", nm)[-1]
                    p = (p + 6 + cs + 3) & ~3
        for k, o, ln in subs:
            if k != 0xF2:
                continue
            offc, segc, flags, cbc = struct.unpack_from("<IHHI", c, o)
            p = (seg_off := (segc, offc)) and o + 12
            proc = here.get(seg_off)
            if not proc:
                continue
            rows = proc.setdefault("lines", [])
            while p < o + ln:
                fid, nl, cb = struct.unpack_from("<III", c, p)
                q = p + 12
                for i in range(nl):
                    lo, lf = struct.unpack_from("<II", c, q + 8 * i)
                    rows.append([lo, files.get(fid, "?"), lf & 0xFFFFFF])
                p += cb
            rows.sort()
    return procs


# --------------------------------------------------------------------------- skeletons

REGS = {335: "rsp", 334: "rbp", 332: "rcx", 331: "rdx", 330: "rbx"}      # CV_AMD64 register ids (rsp=335)


def _regnames():
    """CV_AMD64 register ids -> names (cvconst.h)."""
    m = {}
    for i, n in enumerate("al cl dl bl ah ch dh bh ax cx dx bx sp bp si di eax ecx edx ebx esp ebp esi edi".split()):
        m[1 + i] = n
    for i in range(8):
        m[154 + i] = "xmm%d" % i
        m[252 + i] = "xmm%d" % (8 + i)
    for i, n in enumerate("sil dil bpl spl rax rbx rcx rdx rsi rdi rbp rsp".split()):
        m[324 + i] = n
    for i in range(8):
        m[336 + i], m[344 + i], m[352 + i], m[360 + i] = "r%d" % (8 + i), "r%db" % (8 + i), "r%dw" % (8 + i), "r%dd" % (8 + i)
    return m


REGNAME = _regnames()


def skeleton(T, p, main_file=None):
    """the prompt-facing record of one proc."""
    rv = None
    kind, b, o = T.rec(p["type"]) if p["type"] >= 0x1000 else (None, b"", 0)
    params, cls, this_t = [], None, None
    if kind == 0x1009:
        rv, cls, this_t, cc, fa, pc, al, adj = struct.unpack_from("<IIIBBHIi", b, o)
        params = T.args(al)
    elif kind == 0x1008:
        rv, cc, fa, pc, al = struct.unpack_from("<IBBHI", b, o)
        params = T.args(al)
    lines = p.get("lines") or []
    files = [f for _, f, _ in lines]
    main = main_file or (max(set(files), key=files.count) if files else None)
    seq, last = [], None
    for lo, f, ln in lines:
        key = (f, ln)
        if key != last:
            seq.append([lo, f, ln])
            last = key
    loc = []
    for rec in p["locals"]:
        name, typ, reg, roff, depth = rec[:5]
        x = {"name": name, "type": T.decl(typ, name), "frame": "%s%+#x" % (REGS.get(reg, "r%d" % reg), roff)
             if reg >= 0 else "%+#x" % roff, "depth": depth, "ti": typ, "size": T.size(typ)}
        if len(rec) > 5 and rec[5]:
            x["inlinee"] = rec[5]                              # nested inline sites, outer first: [IPI ItemId, site id]
        if len(rec) > 6 and rec[6]:
            x["block"] = rec[6]                                # [code offset in the function, length]
        loc.append(x)
    refs = []
    for t in ([cls] if cls else []) + ([rv] if rv else []) + params + [x["ti"] for x in loc]:
        if t:
            T.referenced(t, refs, depth=1)
    layouts = []
    for t in refs[:24]:
        lay = T.layout(t)
        if lay and "<lambda_" not in lay.split("\n")[0]:
            layouts.append(lay)
    return {
        "name": p["name"], "static": p["static"], "size": p["len"],
        "return": T.decl(rv) if rv else None,
        "class": T.decl(cls) if cls else None,
        "this_const": bool(this_t and T.rec(this_t)[0] == 0x1002 and "const" in T.decl(this_t)),
        "params": [T.decl(x) for x in params],
        "locals": [{k: v for k, v in x.items() if k != "ti"} for x in loc],
        # S_LOCAL + S_DEFRANGE_*: named locals with where they live over which code ranges (offsets in the
        # dev build's function): [location, start, length, record kind, gaps [[gap start, gap length]]]
        "reglocals": [dict({"name": n, "type": T.decl(t, n), "param": bool(fl & 1), "ranges": r},
                           **({"inlinee": inl, "inline": [T.func_id(i) for i, _ in inl]} if inl else {}),
                           **({"depth": d} if d else {}))
                      for n, t, fl, r, inl, d in p.get("reglocals") or []],
        # 2026-12-15: inline sites with their code ranges (S_INLINESITE binary annotations): which bytes of the
        # function each inlined helper produced. [code offsets lo, hi) in the dev build's function = retail's
        # for tier high. site = record offset (the reglocals' inlinee chain names the same ids), parent likewise.
        "sites": [{"helper": T.func_id(i), "id": i, "site": so, "depth": d, "parent": par, "ranges": rg,
                   "line": l0} for i, so, d, par, rg, l0 in p.get("sites") or []],
        "file": main, "obj": re.split(r"[\\/]", p["obj"])[-1],
        "lines": seq, "blocks": p["blocks"],
        "types": layouts,
    }


def _targets():
    """{address offset in the developer build: (our address, how sure the pairing is)}, from local/pdbfull_map.json"""
    return {int(d, 16): (a, t) for a, (d, t) in json.loads((ROOT / "local" / "pdbfull_map.json").read_text(encoding="utf-8")).items()}


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    msf = MSF(PDB)
    T = Types(msf)
    tg = _targets()
    procs = scan(msf, set(tg))
    n = 0
    for rva, (addr, tier) in tg.items():
        p = procs.get(rva)
        if not p:
            continue
        sk = skeleton(T, p)
        sk["tier"] = tier
        sk["dev_rva"] = "0x%x" % rva
        (OUT / ("%s.json" % addr)).write_text(json.dumps(sk), encoding="utf-8")
        n += 1
    print("skeletons", n, "of", len(tg), "targets;", len(procs), "procs found")


# --------------------------------------------------------------------------- prompt side (no PDB needed)

_CACHE = {}


def get(addr):
    try:
        a = "0x%x" % (addr if isinstance(addr, int) else int(str(addr), 16))
    except ValueError:
        return None
    if a not in _CACHE:
        if len(_CACHE) > 4096:
            _CACHE.clear()
        try:
            _CACHE[a] = json.loads((OUT / ("%s.json" % a)).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None                                    # not cached: a later build may write it
    return _CACHE[a]


def line_marks(addr):
    """{code offset: "File.cpp:123"} at each change of source line (the instruction listing can carry them)."""
    sk = get(addr)
    if not sk:
        return {}
    return {lo: "%s:%d" % (f, ln) for lo, f, ln in sk.get("lines") or []}


_THIS = {}


def _static_member(sk):
    """A class function without `this` (devcalls build's _hasthis.json; "static" in a skeleton means file-local)."""
    if "t" not in _THIS:
        try:
            _THIS["t"] = json.loads((OUT / "_hasthis.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _THIS["t"] = {}
    dv = sk.get("dev_rva")
    return bool(dv) and _THIS["t"].get("%x" % int(dv, 16)) == 0


def block(addr, max_chars=6000):
    sk = get(addr)
    if not sk:
        return ""
    trust = "same machine code as the target, so trust them" if sk.get("tier") == "high" else \
        "the code changed since, so treat them as hints"
    out = ["", "From the game's full debug symbols (the development build's PDB; %s):" % trust]
    if sk.get("return") is not None or sk.get("params"):
        out.append("- Exact types: returns %s; parameters (%s)%s%s." % (
            sk.get("return") or "void", ", ".join(sk.get("params") or []) or "none",
            ("; static member of %s (no this)" if _static_member(sk) else "; member of %s") % sk["class"]
            if sk.get("class") else "",
            " (const method)" if sk.get("this_const") else ""))
    if sk.get("locals"):
        loc = sorted(sk["locals"], key=lambda x: x["frame"])
        out.append("- Stack locals the compiler kept in the frame (declare these, with these types; "
                   "register-only locals are not listed):")
        for x in loc[:30]:
            out.append("    %s;   // %s%s" % (x["type"], x["frame"], ", inner block" if x.get("depth") else ""))
    ls = sk.get("lines") or []
    if ls:
        main = sk.get("file")
        mine = [ln for _, f, ln in ls if f == main]
        other = {}
        for lo, f, ln in ls:
            if f != main:
                other.setdefault(f, set()).add(ln)
        out.append("- Source: %s, lines %d-%d; %d line changes in the code; the listing below carries "
                   "`; File:line` marks where each line starts." % (main, min(mine) if mine else 0,
                                                                   max(mine) if mine else 0, len(ls)))
        if other:
            out.append("- Code inlined from other files (helpers or inline methods written there): %s." % "; ".join(
                "%s lines %s" % (f, ",".join(str(x) for x in sorted(v)[:12])) for f, v in list(other.items())[:10]))
    if sk.get("types"):
        out.append("- The game's layouts of the types it uses (offsets in hex):")
        for lay in sk["types"]:
            out.append("    " + lay.replace("\n", "\n    "))
    text = "\n".join(out)
    if len(text) > max_chars:
        text = text[:max_chars].rsplit("\n", 1)[0] + "\n    ... (more layouts cut)"
    return text


def main():
    a = sys.argv[1:]
    if not a or a[0] == "build":
        build()
    elif a[0] == "show":
        print(block(a[1], 100000) or "no skeleton")
    elif a[0] == "type":
        msf = MSF(PDB)
        T = Types(msf)
        ti = T.find(a[1])
        print(T.layout(ti) if ti else "not found")


if __name__ == "__main__":
    main()
