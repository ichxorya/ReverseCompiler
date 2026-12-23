"""Signatures for the reverse compiler: which argument registers a callee takes.

Sources, in this order (the first that answers):
  1. rc/devcalls.py: the callee's real prototype from the dev build's PDB (functions with an instruction-identical
     dev twin),
  2. rc/pdbfull.py get(callee): the callee's own skeleton,
  3. own analysis of the callee's bytes in the game image: the argument registers it reads before writing them and
     the stack parameters it reads (a lower bound; never guessed from names).
"""
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import capstone  # noqa: E402
from capstone import x86 as X  # noqa: E402
import rcfn  # noqa: E402
import rcpe  # noqa: E402

MD = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
MD.detail = True
_ARGS = rcfn.ARG_G + rcfn.ARG_X
_LIVE = {}


def _canon(i, r):
    n = i.reg_name(r)
    c = rcfn.REG.get(n)
    return c[0] if c else None


def live_in(va, depth=0):
    """(set of argument registers read before written, number of stack parameters read, complete) for the code at
    va. complete is False when an indirect jump / call hides further reads."""
    if not _LIVE and rcpe.EXT is not None:
        import rcext
        rcext.seed_live(_LIVE)
    if va in _LIVE:
        return _LIVE[va]
    _LIVE[va] = (set(), 0, False)                       # recursion guard
    im = rcpe.image()
    reads, nstack, complete = set(), 0, True
    seen = set()
    work = [(va, frozenset(), 0, ())]
    budget = 500
    while work and budget > 0:
        addr, written, rsp, alias = work.pop()
        alias = dict(alias)
        written = set(written)
        probe = 0
        while budget > 0:
            if addr in seen:
                break
            seen.add(addr)
            budget -= 1
            try:
                code = im.read(addr, 16)
            except ValueError:
                complete = False
                break
            ins = next(MD.disasm(code, addr, 1), None)
            if ins is None:
                complete = False
                break
            mn = ins.mnemonic
            ops = ins.operands
            try:
                rr, rw = ins.regs_access()
            except capstone.CsError:
                rr, rw = [], []
            rr = {_canon(ins, r) for r in rr}
            rw = {_canon(ins, r) for r in rw}
            same = len(ops) == 2 and ops[0].type == X.X86_OP_REG and ops[1].type == X.X86_OP_REG and \
                ops[0].reg == ops[1].reg and mn in ("xor", "sub", "pxor", "xorps", "xorpd", "sbb")
            if same or mn == "or" and len(ops) == 2 and ops[0].type == X.X86_OP_REG and ops[1].type == X.X86_OP_IMM and \
                    ops[1].imm in (-1, 0xffffffff, (1 << 64) - 1):     # `or r, -1` sets a constant
                rr.discard(_canon(ins, ops[0].reg))
            # stack parameters
            for n, o in enumerate(ops):
                if o.type != X.X86_OP_MEM or o.mem.index:
                    continue
                b = ins.reg_name(o.mem.base) if o.mem.base else None
                base = rsp if b == "rsp" else alias.get(b)
                if base is None or mn == "lea":
                    continue
                slot = base + o.mem.disp
                wr = n == 0 and mn in ("mov", "movss", "movsd", "movaps", "movups", "movdqa", "movdqu", "movq", "movd")
                if slot >= 0x28 and not wr:
                    nstack = max(nstack, (slot - 0x28) // 8 + 1)
            if mn in ("call", "jmp") or ins.group(capstone.CS_GRP_JUMP):
                rr.discard("rsp")
            for r in rr:
                if r in _ARGS and r not in written:
                    reads.add(r)
            # control
            if mn == "ret" or mn == "int3":
                break
            if mn == "mov" and ops[0].type == X.X86_OP_REG and ins.reg_name(ops[0].reg) == "eax" and \
                    ops[1].type == X.X86_OP_IMM:
                probe = ops[1].imm
            if mn == "call" and probe and im.read(addr + ins.size, 3) == b"\x48\x2b\xe0":
                rsp -= probe                            # frame over one page: __chkstk leaves the arguments alone
                addr += ins.size + 3
                continue
            if mn == "call":
                if ops and ops[0].type == X.X86_OP_IMM and depth < 2:
                    cr, _cs, _cc = live_in(ops[0].imm & 0xffffffffffffffff, depth + 1)
                    reads |= {r for r in cr if r not in written}
                elif ops and ops[0].type == X.X86_OP_IMM:
                    complete = False
                else:
                    complete = False                   # an indirect call may take any register still unwritten
                written |= set(_ARGS)
                addr += ins.size
                continue
            if mn == "jmp":
                if ops and ops[0].type == X.X86_OP_IMM:
                    t = ops[0].imm & 0xffffffffffffffff
                    if rsp == 0 and not (va <= t < va + 0x4000 and t in seen):
                        # a tail call (the frame is gone) or a jump inside the function: follow it either way
                        pass
                    addr = t
                    continue
                complete = False
                break
            if ins.group(capstone.CS_GRP_JUMP) and ops and ops[0].type == X.X86_OP_IMM:
                work.append((ops[0].imm & 0xffffffffffffffff, frozenset(written), rsp, tuple(alias.items())))
            # effects on the tracked state
            if mn == "push":
                rsp -= 8
            elif mn == "pop":
                rsp += 8
            elif mn in ("sub", "add") and ops[0].type == X.X86_OP_REG and ins.reg_name(ops[0].reg) == "rsp" and \
                    ops[1].type == X.X86_OP_IMM:
                rsp += -ops[1].imm if mn == "sub" else ops[1].imm
            elif mn == "mov" and len(ops) == 2 and ops[0].type == X.X86_OP_REG and ops[1].type == X.X86_OP_REG and \
                    ins.reg_name(ops[1].reg) == "rsp":
                alias[ins.reg_name(ops[0].reg)] = rsp
            elif mn == "lea" and ops[1].mem.base and not ops[1].mem.index and \
                    (ins.reg_name(ops[1].mem.base) == "rsp" or ins.reg_name(ops[1].mem.base) in alias):
                b = ins.reg_name(ops[1].mem.base)
                d = ins.reg_name(ops[0].reg)
                v = (rsp if b == "rsp" else alias[b]) + ops[1].mem.disp
                if d == "rsp":
                    rsp = v
                else:
                    alias[d] = v
            else:
                for r in rw:
                    alias.pop(r, None)
            for r in rw:
                if r in _ARGS:
                    written.add(r)
            addr += ins.size
    if budget <= 0:
        complete = False
    _LIVE[va] = (reads, nstack, complete)
    return _LIVE[va]


def kinds_from_live(reads, nstack):
    """['r' | 'x' | '?'] per argument position from a live-in set"""
    n = 0
    for i in range(4):
        if rcfn.ARG_G[i] in reads or rcfn.ARG_X[i] in reads:
            n = i + 1
    out = []
    for i in range(n):
        g, x = rcfn.ARG_G[i] in reads, rcfn.ARG_X[i] in reads
        out.append("x" if x and not g else "r" if g and not x else "?")
    if nstack:
        out += ["?"] * (4 - len(out)) + ["s"] * nstack
    return out


def parse_type(t):
    """PDB type text -> ('i', bits, signed) | ('f', bits) | ('p',) pointer | None (void) | ('?',) class by value"""
    if t is None:
        return ("?",)
    t = t.strip()
    for q in ("const ", "volatile "):
        while t.startswith(q):
            t = t[len(q):]
    if t.endswith(" const"):
        t = t[:-6]
    if "*" in t or "&" in t or "(" in t:
        return ("p",)
    if t in ("void", ""):
        return None
    m = {"bool": ("i", 8, False), "char": ("i", 8, True), "signed char": ("i", 8, True),
         "unsigned char": ("i", 8, False), "short": ("i", 16, True), "unsigned short": ("i", 16, False),
         "wchar_t": ("i", 16, False), "int": ("i", 32, True), "long": ("i", 32, True),
         "unsigned int": ("i", 32, False), "unsigned long": ("i", 32, False), "unsigned": ("i", 32, False),
         "__int64": ("i", 64, True), "unsigned __int64": ("i", 64, False), "long long": ("i", 64, True),
         "unsigned long long": ("i", 64, False), "float": ("f", 32), "double": ("f", 64),
         "HRESULT": ("i", 32, True)}
    return m.get(t, ("?",))


def from_pdb(s, has_this):
    """arg descriptors [(kind 'r'|'x', parsed type)] from a devcalls / pdbfull signature"""
    out = []
    if has_this:
        out.append(("r", ("p",)))
    if s.get("hidden"):
        out.append(("r", ("p",)))
    for t in s.get("params") or []:
        p = parse_type(t)
        out.append(("x" if p and p[0] == "f" else "r", p))
    return out


def variadic():
    """{address: number of fixed parameters} of the functions declared with `...`, read from their own bodies

    A variadic function stores its register arguments r_j..r9 to their home cells in the prologue and takes the address of
    home cell j (va_start); j is the number of fixed parameters.  The call sites do not show it."""
    import json
    import re
    import rcpe
    import rccmp
    im = rcpe.image()
    if rcpe.EXT is not None:
        F = sorted(rcpe.EXT.sizes.items())
    else:
        D = json.load(open(ROOT / "local" / "f4check" / "function_index.json"))["functions"]
        F = sorted((int(d["address"], 16) if isinstance(d["address"], str) else d["address"], d["size"]) for d in D)
    s = next(x for x in im.secs if x[0].startswith(".text"))
    base = im.base + s[1]
    B = im.read(base, s[2])
    G = {"rcx": 0, "rdx": 1, "r8": 2, "r9": 3}
    cell = re.compile(r"(?:qword ptr )?\[rsp \+ (0x[0-9a-f]+|\d+)\]")
    out = {}
    for a, n in F:
        if b"\x4c\x89\x4c\x24\x20" not in B[a - base:a - base + min(n, 48)]:   # mov [rsp+20h],r9
            continue
        try:
            I = rccmp.game(a, min(n, 400))
        except Exception:
            continue
        sp, home, got = 0, set(), None
        for x in I[:60]:
            o = [p.strip() for p in x.ops.split(",")]
            if x.mn == "push":
                sp += 8
            elif x.mn == "sub" and o[0] == "rsp" and o[1].startswith("0x"):
                sp += int(o[1], 16)
            elif x.mn == "mov" and o[1] in G and (m := cell.match(o[0])) and int(m.group(1), 0) - sp == 8 * (G[o[1]] + 1):
                home.add(G[o[1]])
            elif x.mn == "lea" and (m := cell.match(o[1])):
                q = (int(m.group(1), 0) - sp) // 8 - 1
                if 0 <= q <= 3 and all(k in home for k in range(q, 4)):
                    got = q
                    break
        if got is not None:
            out[a] = got
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["variadic"]:
        import json
        V = variadic()
        p = ROOT / "data" / "variadic.json"
        json.dump({hex(a): j for a, j in sorted(V.items())}, open(p, "w"))
        print(len(V), "variadic functions ->", p)
