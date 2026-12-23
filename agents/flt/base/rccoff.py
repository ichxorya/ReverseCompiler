"""COFF object reader for the comparer: sections, symbols and relocations of an x64 .obj written by cl.

Only what rc/rcbench.py needs: where a function's bytes are, which symbol each relocated field of an
instruction names, and the bytes of a constant the compiler emitted into the object (float / xmm literals, strings).
"""
import struct


class Sym:
    __slots__ = ("name", "value", "sec", "type", "cls", "naux", "index")

    def __init__(self, name, value, sec, typ, cls, naux, index):
        self.name, self.value, self.sec, self.type, self.cls, self.naux, self.index = name, value, sec, typ, cls, naux, index

    def __repr__(self):
        return "Sym(%s sec %d +%x)" % (self.name, self.sec, self.value)


class Sec:
    __slots__ = ("name", "data", "relocs", "flags", "index")

    def __init__(self, name, data, relocs, flags, index):
        self.name, self.data, self.relocs, self.flags, self.index = name, data, relocs, flags, index


class Obj:
    def __init__(self, b):
        self.b = b
        mach, nsec, _ts, symptr, nsym, opt, _ch = struct.unpack_from("<HHIIIHH", b, 0)
        if mach != 0x8664:
            raise ValueError("not an x64 object (machine %x)" % mach)
        strtab = symptr + nsym * 18

        def sname(raw):
            if raw[:4] == b"\0\0\0\0":
                o = struct.unpack_from("<I", raw, 4)[0]
                e = b.index(b"\0", strtab + o)
                return b[strtab + o:e].decode("latin-1")
            return raw.rstrip(b"\0").decode("latin-1")

        self.syms = {}                       # index -> Sym
        self.by_name = {}
        i = 0
        while i < nsym:
            raw = b[symptr + i * 18:symptr + i * 18 + 18]
            value, sec, typ, cls, naux = struct.unpack_from("<IhHBB", raw, 8)
            s = Sym(sname(raw[:8]), value, sec, typ, cls, naux, i)
            self.syms[i] = s
            if cls in (2, 3) and s.name not in self.by_name:
                self.by_name[s.name] = s
            i += 1 + naux
        self.secs = []
        o = 20 + opt
        for k in range(nsec):
            name = b[o:o + 8]
            vsz, va, rsz, rptr, relptr, _ln, nrel, _nln, flags = struct.unpack_from("<IIIIIIHHI", b, o + 8)
            if name[:1] == b"/":
                so = int(name[1:].rstrip(b"\0"))
                e = b.index(b"\0", strtab + so)
                nm = b[strtab + so:e].decode("latin-1")
            else:
                nm = name.rstrip(b"\0").decode("latin-1")
            data = b[rptr:rptr + rsz] if rptr and not flags & 0x80 else b"\0" * rsz
            rel = []
            cnt, rp = nrel, relptr
            if flags & 0x01000000 and nrel == 0xffff:            # IMAGE_SCN_LNK_NRELOC_OVFL
                cnt = struct.unpack_from("<I", b, relptr)[0] - 1
                rp = relptr + 10
            for r in range(cnt):
                rva, sidx, rtyp = struct.unpack_from("<IIH", b, rp + r * 10)
                rel.append((rva, sidx, rtyp))
            self.secs.append(Sec(nm, data, sorted(rel), flags, k + 1))
            o += 40

    def func(self, name):
        """(section, offset) of a function symbol"""
        s = self.by_name.get(name)
        if not s or s.sec <= 0:
            return None
        return self.secs[s.sec - 1], s.value

    def data_of(self, sym):
        """bytes of a symbol defined in this object from its value to the end of its section, or None"""
        if sym.sec <= 0:
            return None
        return self.secs[sym.sec - 1].data[sym.value:]
