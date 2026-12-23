"""The game image as data: bytes of a function, its unwind record and whether it has C++ exception handling.

Why EH matters (read from c2.dll, checked with the scheduler switched off, docs/compiler/rc_passes.md): a function
whose tagFUNC flags have 0xa00000 set is not scheduled (dop2_PreEncode) and gets no FgCodeMotion / FgCoalesceLabels
(dop2_FinalFlowOpts): its emitted instruction order is the code generator's order.
"""
import bisect
import os
import struct
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcpath  # noqa: E402

_PE = None
EXT = None                                 # another project in the place of the game (rcext.use), None: the game


class Image:
    def __init__(self, path):
        self.b = Path(path).read_bytes()
        e = struct.unpack_from("<I", self.b, 0x3c)[0]
        self.nsec = struct.unpack_from("<H", self.b, e + 6)[0]
        opt = struct.unpack_from("<H", self.b, e + 20)[0]
        self.base = struct.unpack_from("<Q", self.b, e + 24 + 24)[0]
        self.secs = []
        s = e + 24 + opt
        for i in range(self.nsec):
            name = self.b[s + i * 40:s + i * 40 + 8].rstrip(b"\0").decode("latin-1")
            vsz, rva, rsz, raw = struct.unpack_from("<IIII", self.b, s + i * 40 + 8)
            self.secs.append((name, rva, vsz, raw, rsz))
        # exception directory (index 3)
        dd = e + 24 + 112
        self.pdata_rva, self.pdata_size = struct.unpack_from("<II", self.b, dd + 3 * 8)
        o = self.off(self.pdata_rva)
        n = self.pdata_size // 12
        self.rf = [struct.unpack_from("<III", self.b, o + i * 12) for i in range(n)]
        self.rf_begin = [r[0] for r in self.rf]

    def off(self, rva):
        for name, r, vsz, raw, rsz in self.secs:
            if r <= rva < r + max(vsz, rsz):
                return rva - r + raw
        raise ValueError("rva %x" % rva)

    def section_start(self, va):
        """VA of the start of the section holding va (None outside the image)"""
        rva = va - self.base
        for _name, r, vsz, _raw, rsz in self.secs:
            if r <= rva < r + max(vsz, rsz):
                return self.base + r
        return None

    def read(self, va, n):
        o = self.off(va - self.base)
        return self.b[o:o + n]

    def runtime_function(self, va):
        rva = va - self.base
        i = bisect.bisect_right(self.rf_begin, rva) - 1
        if i >= 0 and self.rf[i][0] <= rva < self.rf[i][1]:
            return self.rf[i]
        return None

    def unwind(self, va):
        """{"flags", "handler_rva", "prolog", "codes", "frame_reg", "chained"} of the function at va, or None."""
        rf = self.runtime_function(va)
        if not rf:
            return None
        o = self.off(rf[2])
        vf, prolog, ncodes, fr = struct.unpack_from("<BBBB", self.b, o)
        flags = vf >> 3
        res = {"flags": flags, "prolog": prolog, "codes": ncodes, "frame_reg": fr & 15, "handler_rva": None,
               "begin": rf[0], "end": rf[1], "lsda_rva": None}
        p = o + 4 + ((ncodes + 1) & ~1) * 2
        if flags & 3:
            res["handler_rva"] = struct.unpack_from("<I", self.b, p)[0]
            res["lsda_rva"] = rf[2] + (p + 4 - o)
        return res

    def chunks(self, va, size):
        """runtime function records inside [va, va+size): the main body and its funclets do not share one"""
        rva = va - self.base
        i = bisect.bisect_left(self.rf_begin, rva)
        out = []
        while i < len(self.rf) and self.rf[i][0] < rva + size:
            out.append(self.rf[i])
            i += 1
        return out


def image():
    global _PE
    if EXT is not None:
        return EXT.image()
    if _PE is None:
        _PE = Image(rcpath.IMAGE)
    return _PE


_CXX = None


def cxx_handlers():
    """RVAs of the C++ EH personality routines (__CxxFrameHandler3 and its GS variant): the handlers whose language
    data starts with a FuncInfo magic 0x19930520..22 (read through the first dword of the RVA the LSDA points to)."""
    global _CXX
    if EXT is not None:
        return EXT.handlers
    if _CXX is None:
        im = image()
        cnt = {}
        for rf in im.rf:
            try:
                o = im.off(rf[2])
            except ValueError:
                continue
            vf, prolog, ncodes, fr = struct.unpack_from("<BBBB", im.b, o)
            if not (vf >> 3) & 3:
                continue
            p = o + 4 + ((ncodes + 1) & ~1) * 2
            h, fi = struct.unpack_from("<II", im.b, p)
            try:
                magic = struct.unpack_from("<I", im.b, im.off(fi))[0]
            except (ValueError, struct.error):
                magic = 0
            c = cnt.setdefault(h, [0, 0])
            c[0] += 1
            c[1] += 0x19930520 <= magic <= 0x19930522
        _CXX = {h for h, (n, k) in cnt.items() if k * 2 > n and n > 20}
    return _CXX


def has_cxx_eh(va):
    u = image().unwind(va)
    return bool(u and u["handler_rva"] in cxx_handlers())


if os.environ.get("RCEXT") and __name__ != "__main__" and "rcext" not in sys.modules:
    import rcext  # noqa: E402,F401  (a worker process: the project of the parent)


if __name__ == "__main__":
    im = image()
    print("image", rcpath.IMAGE, "base %x" % im.base, "runtime functions", len(im.rf), "C++ EH handlers",
          ["%x" % h for h in cxx_handlers()])
    for a in sys.argv[1:]:
        va = int(a, 16)
        print(a, im.unwind(va), "C++ EH:", has_cxx_eh(va))
