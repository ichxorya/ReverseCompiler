#!/usr/bin/env python3
"""c2asm: disassembly of one function of the compiler back end (c2.dll, 32-bit), call targets named.

The Ghidra text (c2read.py) loses return values that travel in eax through a tail of jumps; this shows them.

  python rc/c2asm.py NAME [--from 0xVA] [--n 200] [--grep TEXT]
"""
import struct
import sys
from pathlib import Path

import c2read

from capstone import Cs, CS_ARCH_X86, CS_MODE_32

from rcpath import ROOT  # noqa: E402
DLL = ROOT / "local" / "c2decomp" / "bin" / "c2.dll"

_pe = None


def pe():
    global _pe
    if _pe is None:
        b = DLL.read_bytes()
        e = struct.unpack_from("<I", b, 0x3c)[0]
        nsec = struct.unpack_from("<H", b, e + 6)[0]
        opt = struct.unpack_from("<H", b, e + 20)[0]
        base = struct.unpack_from("<I", b, e + 24 + 28)[0]
        secs = []
        o = e + 24 + opt
        for i in range(nsec):
            vsz, va, rsz, raw = struct.unpack_from("<IIII", b, o + 8)
            secs.append((va, max(vsz, rsz), raw))
            o += 40
        _pe = (b, base, secs)
    return _pe


def read(va, n):
    b, base, secs = pe()
    rva = va - base
    for sva, sz, raw in secs:
        if sva <= rva < sva + sz:
            return b[raw + rva - sva: raw + rva - sva + n]
    return b""


def names():
    d, rows, files = c2read.load()
    out = {}
    for r in rows:
        try:
            out[int(r[0], 16)] = r[2]
        except ValueError:
            pass
    return rows, out


def disasm(name, start=None, count=10 ** 9):
    rows, nm = names()
    hits = c2read.find(rows, name)
    if not hits:
        raise SystemExit("no such function: " + name)
    va, size = int(hits[0][0], 16), int(hits[0][1])
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    code = read(va, size)
    out = []
    for ins in md.disasm(code, va):
        if start is not None and ins.address < start:
            continue
        ops = ins.op_str
        note = ""
        if ins.mnemonic in ("call", "jmp") and ops.startswith("0x"):
            t = int(ops, 16)
            if t in nm:
                note = "  ; " + nm[t]
            elif not (va <= t < va + size):
                note = "  ; (outside)"
        out.append("%08x  %-7s %s%s" % (ins.address, ins.mnemonic, ops, note))
        if len(out) >= count:
            break
    return va, size, out


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    name = argv[0]
    start = int(argv[argv.index("--from") + 1], 16) if "--from" in argv else None
    n = int(argv[argv.index("--n") + 1]) if "--n" in argv else 10 ** 9
    g = argv[argv.index("--grep") + 1] if "--grep" in argv else None
    va, size, out = disasm(name, start, n)
    print("=== %08x %s size=%d" % (va, name, size))
    for l in out:
        if g is None or g in l:
            print(l)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
