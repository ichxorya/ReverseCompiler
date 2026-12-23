"""Game function as data for the reverse compiler: instructions (own operand records over capstone), basic blocks,
stack-pointer offsets and the frame's memory objects. No third-party lifter.

Offsets of stack locations are relative to the stack pointer at function entry (E): [E+0] = return address,
[E+8 .. E+0x28) = the four home slots, [E+0x28 ..) = stack parameters, negative = this function's frame.
"""
import os
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import capstone  # noqa: E402
from capstone import x86 as X  # noqa: E402
import rcpe  # noqa: E402

MD = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
MD.detail = True

G64 = "rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15".split()
REG = {}                                    # capstone register name -> (canonical 64-bit name, bits, high byte)
for _i, _n in enumerate(G64):
    REG[_n] = (_n, 64, False)
for _n64, _n in zip(G64, "eax ecx edx ebx esp ebp esi edi r8d r9d r10d r11d r12d r13d r14d r15d".split()):
    REG[_n] = (_n64, 32, False)
for _n64, _n in zip(G64, "ax cx dx bx sp bp si di r8w r9w r10w r11w r12w r13w r14w r15w".split()):
    REG[_n] = (_n64, 16, False)
for _n64, _n in zip(G64, "al cl dl bl spl bpl sil dil r8b r9b r10b r11b r12b r13b r14b r15b".split()):
    REG[_n] = (_n64, 8, False)
for _n64, _n in zip(G64, "ah ch dh bh".split()):
    REG[_n] = (_n64, 8, True)
for _i in range(16):
    REG["xmm%d" % _i] = ("xmm%d" % _i, 128, False)

ARG_G = ["rcx", "rdx", "r8", "r9"]
ARG_X = ["xmm0", "xmm1", "xmm2", "xmm3"]
VOLATILE = ["rax", "rcx", "rdx", "r8", "r9", "r10", "r11"] + ["xmm%d" % i for i in range(6)]
SAVED = ["rbx", "rbp", "rsi", "rdi", "r12", "r13", "r14", "r15"] + ["xmm%d" % i for i in range(6, 16)]
CC = {"o": "o", "no": "no", "b": "b", "c": "b", "nae": "b", "ae": "ae", "nb": "ae", "nc": "ae", "e": "e", "z": "e",
      "ne": "ne", "nz": "ne", "be": "be", "na": "be", "a": "a", "nbe": "a", "s": "s", "ns": "ns", "p": "p", "pe": "p",
      "np": "np", "po": "np", "l": "l", "nge": "l", "ge": "ge", "nl": "ge", "le": "le", "ng": "le", "g": "g",
      "nle": "g"}
NEG = {"o": "no", "no": "o", "b": "ae", "ae": "b", "e": "ne", "ne": "e", "be": "a", "a": "be", "s": "ns", "ns": "s",
       "p": "np", "np": "p", "l": "ge", "ge": "l", "le": "g", "g": "le"}


COOKIE, CHECK = 0x1438cc190, 0x1429377c0    # /GS: the security cookie and the function that tests it


class Unsupported(Exception):
    pass


class Op:
    __slots__ = ("k", "reg", "w", "hi", "val", "base", "index", "scale", "disp", "seg", "target")

    def __init__(self, k):
        self.k = k
        self.reg = self.base = self.index = self.seg = self.target = None
        self.w = 0
        self.hi = False
        self.val = self.disp = 0
        self.scale = 1

    def __repr__(self):
        if self.k == "r":
            return "%s:%d" % (self.reg, self.w)
        if self.k == "i":
            return "#%x" % self.val
        return "[%s%s%s%+#x]:%d" % (self.base or "", "+" if self.index else "", ("%s*%d" % (self.index, self.scale))
                                    if self.index else "", self.disp, self.w)


class Ins:
    __slots__ = ("idx", "addr", "size", "mn", "ops", "raw", "lock", "rep", "text", "rexw", "bad")

    def __repr__(self):
        return "%x %s" % (self.addr, self.text)


class Block:
    __slots__ = ("idx", "start", "end", "succ", "pred", "term", "addr")

    def __repr__(self):
        return "B%d[%d:%d %s -> %s]" % (self.idx, self.start, self.end, self.term, self.succ)


def _ins(i, idx):
    x = Ins()
    x.idx, x.addr, x.size, x.raw = idx, i.address, i.size, bytes(i.bytes)
    x.bad = None
    mn = i.mnemonic
    x.lock = mn.startswith("lock ")
    x.rep = mn.startswith(("rep ", "repne ", "repe "))
    if x.lock:
        mn = mn[5:]
    if mn in ("repz ret", "rep ret"):
        mn = "ret"                                     # the two-byte return (branch predictor padding)
    x.mn = mn
    x.text = "%s %s" % (i.mnemonic, i.op_str)
    x.rexw = bool(i.rex & 8)
    x.ops = []
    for o in i.operands:
        if o.type == X.X86_OP_REG:
            n = i.reg_name(o.reg)
            if n not in REG:
                raise Unsupported("register %s" % n)
            p = Op("r")
            p.reg, p.w, p.hi = REG[n]
            if p.w == 128:
                p.w = 128
        elif o.type == X.X86_OP_IMM:
            p = Op("i")
            p.val = o.imm
            p.w = o.size * 8
        else:
            p = Op("m")
            p.w = o.size * 8
            if o.mem.segment:
                p.seg = i.reg_name(o.mem.segment)
            b = i.reg_name(o.mem.base) if o.mem.base else None
            if b == "rip":
                p.base = "rip"
                p.target = (i.address + i.size + o.mem.disp) & 0xffffffffffffffff
            elif b:
                if b not in REG or REG[b][1] != 64:
                    raise Unsupported("address register %s" % b)
                p.base = b
            if o.mem.index:
                n = i.reg_name(o.mem.index)
                if n not in REG or REG[n][1] != 64:
                    raise Unsupported("index register %s" % n)
                p.index = n
                p.scale = o.mem.scale
            p.disp = o.mem.disp
        x.ops.append(p)
    return x


class Fn:
    def __init__(self, va, size):
        self.va, self.size = va, size
        im = rcpe.image()
        self.im = im
        code = im.read(va, size)
        self.ins = []
        try:
            for i in MD.disasm(code, va):
                try:
                    self.ins.append(_ins(i, len(self.ins)))
                except Unsupported as ex:
                    # an operand this reader has no record for: an error only when the instruction is reachable
                    # (the bytes behind the code are jump tables, decoded as whatever they look like)
                    x = Ins()
                    x.idx, x.addr, x.size, x.raw = len(self.ins), i.address, i.size, bytes(i.bytes)
                    x.mn, x.ops, x.lock, x.rep, x.rexw = "(bad)", [], False, False, False
                    x.text, x.bad = "%s %s" % (i.mnemonic, i.op_str), str(ex)
                    self.ins.append(x)
        except capstone.CsError as ex:
            raise Unsupported("decode %s" % ex)
        self._conditional()
        self.at = {x.addr: x.idx for x in self.ins}
        self.unwind = im.unwind(va) or {}
        self._switches()
        self._blocks()
        self._stack()
        self.eh = None
        self.wall = set()                              # frame cells that belong to the compiler
        self.copies = set()                            # those that hold copies for the cleanup code (8 bytes) or a flag
        cxx = self.unwind.get("handler_rva") in rcpe.cxx_handlers()
        gs = os.environ.get("RCOBJ_gs") != "0" and any(o.target == COOKIE for x in self.ins for o in x.ops)
        self.alias = self._aliases() if cxx or gs else {}
        if gs:
            self._cookie()
        if cxx:
            self._states()

    def _conditional(self):
        """`jcc F` to another function is `if (..) return F(..);` with the arguments in place and no frame: LoFinalTryCallRetToJmp
        1016cba0 makes the call a jump, and a branch around nothing but a jump is turned round and goes to F itself.  The jump
        gets its block back, directly behind the branch (the six bytes of the branch hold both)"""
        lo, hi, out = self.va, self.va + self.size, []
        for x in self.ins:
            out.append(x)
            if x.mn[0] == "j" and x.mn[1:] in CC and x.ops and x.ops[0].k == "i" and x.size == 6 and not lo <= x.ops[0].val < hi:
                raw = b"\xe9" + ((x.ops[0].val - (x.addr + 6)) & 0xffffffff).to_bytes(4, "little")
                y = next(MD.disasm(raw, x.addr + 1))
                x.mn, x.ops[0].val, x.size = "j" + NEG[CC[x.mn[1:]]], x.addr + 6, 1
                x.text = "%s 0x%x" % (x.mn, x.addr + 6)
                out.append(_ins(y, 0))
        for n, x in enumerate(out):
            x.idx = n
        self.ins = out

    # ---- frame cells the compiler made
    def _aliases(self):
        """{instruction index: {register: distance of its value from the entry stack pointer}}: a copy of rsp the prologue makes,
        rbp of a large frame, r11 of the epilogue"""
        out, at, work = {}, {}, []
        bl = {b.idx: b for b in self.blocks}
        first = min(bl, key=lambda i: bl[i].start) if bl else None
        if first is not None:
            at[first] = {}
            work = [first]
        turns = 0
        while work and turns < 40 * len(bl):
            turns += 1
            b = bl[work.pop()]
            fr = dict(at[b.idx])
            for k in range(b.start, b.end):
                x = self.ins[k]
                out[k] = dict(fr)
                if x.mn == "call":
                    fr = {r: e for r, e in fr.items() if r not in VOLATILE}
                    continue
                if x.mn in ("mul", "imul", "div", "idiv", "cdq", "cqo", "cdqe", "xchg", "cmpxchg"):
                    for r in ("rax", "rdx"):
                        fr.pop(r, None)
                if not x.ops or x.ops[0].k != "r" or x.mn in ("cmp", "test", "push"):
                    continue
                r, o, e = x.ops[0], x.ops[1] if len(x.ops) > 1 else None, None
                if r.w == 64 and o is not None and self.rsp.get(k) is not None:
                    if x.mn == "mov" and o.k == "r":
                        e = self.rsp[k] if o.reg == "rsp" else fr.get(o.reg)
                    elif x.mn == "lea" and not o.index:
                        a = self.rsp[k] if o.base == "rsp" else fr.get(o.base)
                        e = None if a is None else a + o.disp
                if e is None or r.reg == "rsp":
                    fr.pop(r.reg, None)
                else:
                    fr[r.reg] = e
            for s in b.succ:
                if s not in bl:
                    continue
                now = fr if s not in at else {r: e for r, e in at[s].items() if fr.get(r) == e}
                if s not in at or now != at[s]:
                    at[s] = dict(now)
                    work.append(s)
        return out

    def incell(self, x, o):
        """distance of a memory operand from the entry stack pointer, None when it is no plain frame cell"""
        if o.k != "m" or o.index or not o.base or self.rsp.get(x.idx) is None:
            return None
        a = self.rsp[x.idx] if o.base == "rsp" else self.alias.get(x.idx, {}).get(o.base)
        return None if a is None else a + o.disp

    def _cookie(self):
        """/GS: the copy of the cookie in the frame and its test in front of a return"""
        ins = self.ins

        def uses(y, r):
            return any(o.k == "r" and o.reg == r or o.k == "m" and r in (o.base, o.index) for o in y.ops)
        for k, x in enumerate(ins):
            if x.mn == "mov" and len(x.ops) == 2 and x.ops[0].k == "r" and x.ops[1].k == "m" and x.ops[1].target == COOKIE:
                r = x.ops[0].reg
                U = [y for y in ins[k + 1:k + 24] if uses(y, r)][:2]
                if len(U) == 2 and U[0].mn == "xor" and U[0].ops[1].k == "r" and U[0].ops[1].reg == "rsp" and U[1].mn == "mov" and \
                        self.incell(U[1], U[1].ops[0]) is not None:
                    self.wall.add(self.incell(U[1], U[1].ops[0]))
                    for y in [x] + U:
                        y.mn, y.ops = "nop", []
            elif x.mn == "call" and x.ops[0].k == "i" and x.ops[0].val == CHECK:
                U = [y for y in reversed(ins[max(0, k - 24):k]) if uses(y, "rcx")][:2]
                if len(U) == 2 and U[0].mn == "xor" and U[0].ops[1].k == "r" and U[0].ops[1].reg == "rsp" and U[1].mn == "mov" and \
                        self.incell(U[1], U[1].ops[1]) in self.wall:
                    for y in [x] + U:
                        y.mn, y.ops = "nop", []

    # ---- C++ exception states
    def _states(self):
        """what the compiler adds for its exception tables is taken out: the state word (-2 stored once) and the copies of
        variables it keeps in the frame for the cleanup code only"""
        import rceh
        self.eh = rceh.info(self.va)
        if self.eh is None:
            return
        R, _A = rceh.cells(self.va)
        use, word = {}, self.eh["help"] - rceh.depth(self.va)
        for x in self.ins:
            for i, o in enumerate(x.ops):
                e = self.incell(x, o)
                if e is not None:
                    plain = x.mn == "mov" and i == 0
                    if plain and x.ops[1].k == "i" and x.ops[1].val & 0xffffffff == 0xfffffffe and e == word:
                        x.mn, x.ops = "nop", []
                        self.wall.add(e)
                        break
                    use.setdefault(e, []).append((x, plain))
        arg = {8: "rcx", 16: "rdx", 24: "r8", 32: "r9"}
        self.eh["flag"] = set()                               # the result of the function is built: its flag is set
        for e in rceh.flagcells(self.va):
            U = use.get(e) or []
            if len(U) > 1 and all(p for _x, p in U):
                self.eh["flag"] |= {x.idx for x, _p in U[1:]}
        P = rceh.pins(self.va) if os.environ.get("RCOBJ_pin") != "0" else []
        self.eh["pin"] = {}                                   # instruction -> (number of the cell, register): address of an object
        for e in R:
            U = use.get(e) or []
            if U and all(p for _x, p in U):
                if e < 0:
                    self.wall.add(e)
                    self.copies.add(e)
                for x, _p in U:
                    if x.ops[1].k == "r" and x.ops[1].reg == arg.get(e) and self.rsp.get(x.idx) == 0:
                        continue                              # the parameter itself, stored in front of the prologue
                    if e in P and x.ops[1].k == "r":
                        self.eh["pin"][x.idx] = (P.index(e), x.ops[1].reg)
                    if x.ops[1].k == "r":
                        self.eh.setdefault("cell", {})[x.idx] = (x.ops[1].reg, x.ops[1].w // 8)
                    x.mn, x.ops = "nop", []

    # ---- jump tables
    def _switches(self):
        """The dispatch of a `switch` through a jump table. The compiler puts the tables behind the function's code
        and addresses them from the image base:
            cmp I, N / ja default                      (absent when the default cannot be reached)
            lea R, [__ImageBase]
          [ movzx I, byte ptr [R + J + bytes] ]         two levels: case value -> entry number
            mov T, dword ptr [R + I*4 + table]          entry: RVA of the case's code
            add T, R / jmp T
        self.switches: index of the `jmp T` -> {reg (register that holds the switch value at instruction `at`),
        targets (instruction index per value 0..N), default (instruction index or None), guard (index of the ja)}"""
        ins, im = self.ins, self.im
        lo, hi = self.va, self.va + self.size
        self.switches = {}
        self.sw_ins = set()                             # instructions that only compute the jump
        self.sw_at = {}                                 # instruction that reads the switch value -> index of the jmp
        found = []

        def flow(y):
            return y.bad or y.mn in ("call", "ret", "jmp", "int3") or (y.mn[0] == "j" and y.mn[1:] in CC)

        def writes(y, reg):
            return bool(y.ops) and y.ops[0].k == "r" and y.ops[0].reg == reg and y.mn not in ("cmp", "test", "push")

        for x in ins:
            if x.bad or x.mn != "jmp" or x.ops[0].k != "r" or x.rexw:
                continue
            T, j = x.ops[0].reg, x.idx
            add = mov = mz = None
            R = I = J = None
            D = D2 = 0
            k = j - 1
            while k >= max(0, j - 24):
                y = ins[k]
                if flow(y):
                    break
                if add is None:
                    if y.mn == "add" and len(y.ops) == 2 and y.ops[0].k == "r" and y.ops[0].reg == T and \
                            y.ops[0].w == 64 and y.ops[1].k == "r":
                        add, R = k, y.ops[1].reg
                    elif writes(y, T):
                        break
                elif mov is None:
                    o = y.ops[1] if len(y.ops) == 2 else None
                    if y.mn == "mov" and y.ops[0].k == "r" and y.ops[0].reg == T and y.ops[0].w == 32 and \
                            o.k == "m" and o.base == R and o.index and o.scale == 4 and lo <= im.base + o.disp < hi:
                        mov, I, D = k, o.index, o.disp
                    elif writes(y, T) or writes(y, R):
                        break
                else:
                    o = y.ops[1] if len(y.ops) == 2 else None
                    if y.mn == "movzx" and y.ops[0].k == "r" and y.ops[0].reg == I and o.k == "m" and o.w == 8 and \
                            o.index and o.scale == 1 and R in (o.base, o.index) and lo <= im.base + o.disp < hi:
                        mz, J, D2 = k, (o.index if o.base == R else o.base), o.disp
                        break
                    if writes(y, I):
                        break
                k -= 1
            if mov is None:
                continue
            first = mz if mz is not None else mov
            reg = J if mz is not None else I
            # the bound: `cmp reg, N` + `ja default` ahead of the lookup (the value may be widened in between)
            N = default = guard = None
            creg = reg
            k = first - 1
            while k >= max(0, first - 16):
                y = ins[k]
                if y.bad:
                    break
                if y.mn[0] == "j" and CC.get(y.mn[1:]) == "a":
                    q = k - 1
                    while q >= max(0, k - 4) and ins[q].mn in ("mov", "lea", "movzx", "movsxd", "movsx", "movaps",
                                                               "movss", "movsd", "movups"):
                        q -= 1
                    c = ins[q]
                    if q >= 0 and c.mn == "cmp" and c.ops[0].k == "r" and c.ops[0].reg == creg and c.ops[1].k == "i":
                        N, guard = c.ops[1].val, k
                        default = y.ops[0].val
                    break
                if flow(y):
                    break
                if writes(y, creg):
                    if y.mn in ("mov", "movsxd", "movzx", "movsx") and y.ops[1].k == "r":
                        creg = y.ops[1].reg
                    else:
                        break
                k -= 1
            found.append({"jmp": j, "reg": reg, "at": first, "N": N, "default": default, "guard": guard,
                          "table": im.base + D, "bytes": im.base + D2 if mz is not None else None,
                          "ins": [q for q in (add, mov, mz) if q is not None]})
        if not found:
            return
        starts = sorted({f["table"] for f in found} | {f["bytes"] for f in found if f["bytes"] is not None})
        data = starts[0]
        code = {y.addr for y in ins if y.addr < data and not y.bad}

        def room(a):
            nxt = [q for q in starts if q > a]
            return (nxt[0] if nxt else hi) - a

        def entry(tab, n):
            return im.base + int.from_bytes(im.read(tab + 4 * n, 4), "little")

        for f in found:
            tab = f["table"]
            if f["bytes"] is not None:
                n = f["N"] + 1 if f["N"] is not None else room(f["bytes"])
                if n > room(f["bytes"]):
                    raise Unsupported("switch table bound")
                sel = list(im.read(f["bytes"], n))
                if max(sel) * 4 + 4 > room(tab):
                    raise Unsupported("switch table bound")
                tg = [entry(tab, q) for q in sel]
            else:
                lim = room(tab) // 4
                if f["N"] is not None:
                    if f["N"] + 1 > lim:
                        raise Unsupported("switch table bound")
                    tg = [entry(tab, q) for q in range(f["N"] + 1)]
                else:
                    tg = []
                    for q in range(lim):
                        t = entry(tab, q)
                        if t not in code:
                            break
                        tg.append(t)
            if not tg or any(t not in code for t in tg):
                raise Unsupported("switch table entry outside the function's code")
            if f["default"] is not None and f["default"] not in code:
                raise Unsupported("switch default outside the function's code")
            f["targets"] = [self.at[t] for t in tg]
            f["default"] = self.at[f["default"]] if f["default"] is not None else None
            self.switches[f["jmp"]] = f
            self.sw_ins.update(f["ins"])
            self.sw_at[f["at"]] = f["jmp"]
        self.ins = [y for y in ins if y.addr < data]
        self.at = {y.addr: y.idx for y in self.ins}
        self.code_end = data

    # ---- control flow
    def _blocks(self):
        ins, lo, hi = self.ins, self.va, self.va + self.size
        n = len(ins)
        if not n:
            raise Unsupported("no instructions")
        leaders = {0}
        kind = {}
        for x in ins:
            mn = x.mn
            if mn == "jmp":
                o = x.ops[0]
                if o.k == "i" and lo <= o.val < hi:
                    if o.val not in self.at:
                        raise Unsupported("jump into an instruction")
                    kind[x.idx] = ("jmp", self.at[o.val])
                    leaders.add(self.at[o.val])
                elif o.k == "r" and not x.rexw:
                    sw = self.switches.get(x.idx)
                    if sw is None:
                        raise Unsupported("switch (jmp %s)" % o.reg)
                    kind[x.idx] = ("switch", sw["targets"])
                    leaders.update(sw["targets"])
                else:
                    kind[x.idx] = ("tail", None)
                leaders.add(x.idx + 1)
            elif mn[0] == "j" and mn[1:] in CC:
                o = x.ops[0]
                if not (lo <= o.val < hi) or o.val not in self.at:
                    raise Unsupported("conditional jump out of the function")
                kind[x.idx] = ("jcc", self.at[o.val])
                leaders.add(self.at[o.val])
                leaders.add(x.idx + 1)
            elif mn in ("jrcxz", "jecxz", "loop", "loope", "loopne"):
                raise Unsupported(mn)
            elif mn in ("ret", "retf"):
                kind[x.idx] = ("ret", None)
                leaders.add(x.idx + 1)
            elif mn in ("int3", "ud2"):
                kind[x.idx] = ("stop", None)
                leaders.add(x.idx + 1)
        leaders = sorted(l for l in leaders if l < n)
        blocks = []
        for k, s in enumerate(leaders):
            b = Block()
            b.idx, b.start, b.end = k, s, leaders[k + 1] if k + 1 < len(leaders) else n
            b.succ, b.pred, b.addr = [], [], ins[s].addr
            blocks.append(b)
        first = {b.start: b.idx for b in blocks}
        cut = set()
        for b in blocks:
            last = b.end - 1
            k = kind.get(last)
            if k is None:
                b.term = "fall"
                if b.end < n:
                    b.succ = [first[b.end]]
                else:
                    b.term = "stop"                     # runs off the end: after a call that does not return
                    while last > b.start and ins[last].mn in ("nop", "int3"):
                        last -= 1
                    if ins[last].mn != "call":
                        cut.add(b.idx)                  # anything else: the size given is not the function's
            elif k[0] == "jmp":
                b.term, b.succ = "jmp", [first[k[1]]]
            elif k[0] == "jcc":
                if b.end >= n:
                    raise Unsupported("conditional jump at the end")
                b.term, b.succ = "jcc", [first[k[1]], first[b.end]]
            elif k[0] == "switch":
                b.term = "switch"
                for t in k[1]:
                    if first[t] not in b.succ:
                        b.succ.append(first[t])
            else:
                b.term = k[0]
        # reachable part only (padding and data behind the code are not blocks)
        seen, work = {0}, [0]
        while work:
            for s in blocks[work.pop()].succ:
                if s not in seen:
                    seen.add(s)
                    work.append(s)
        if cut & seen:
            raise Unsupported("code runs past the function's size")
        self.all_blocks = blocks
        self.blocks = [b for b in blocks if b.idx in seen]
        self.first = first                              # index of a block's first instruction -> block index
        for b in self.blocks:
            for k in range(b.start, b.end):
                if ins[k].bad:
                    raise Unsupported(ins[k].bad)
        for b in self.blocks:
            for s in b.succ:
                blocks[s].pred.append(b.idx)
        self.reach = seen

    # ---- stack pointer
    def _stack(self):
        """rsp offset (relative to the entry value) before each instruction; the frame size; the frame register"""
        ins = self.ins
        off = {}
        entry = {0: 0}
        work = [0]
        bl = {b.idx: b for b in self.blocks}
        done = set()
        self.rsp_lost = set()
        self.chkstk = {}                               # instruction index of the stack probe call / sub -> size
        while work:
            bi = work.pop()
            if bi in done:
                continue
            done.add(bi)
            b = bl[bi]
            cur = entry[bi]
            for k in range(b.start, b.end):
                x = ins[k]
                off[k] = cur
                if cur is None:
                    continue
                mn = x.mn
                if mn == "push":
                    cur -= 8
                elif mn == "pop":
                    cur += 8
                elif mn in ("sub", "add") and x.ops[0].k == "r" and x.ops[0].reg == "rsp":
                    if x.ops[1].k != "i":
                        # frames over one page: `mov eax, SIZE; call __chkstk; sub rsp, rax` (the probe touches
                        # every page and returns with rax unchanged)
                        y, z = (ins[k - 1], ins[k - 2]) if k >= 2 else (None, None)
                        if not (mn == "sub" and x.ops[1].k == "r" and x.ops[1].reg == "rax" and y.mn == "call" and
                                y.ops[0].k == "i" and z.mn == "mov" and z.ops[0].k == "r" and z.ops[0].reg == "rax"
                                and z.ops[1].k == "i"):
                            raise Unsupported("dynamic stack (alloca)")
                        self.chkstk[k - 1] = self.chkstk[k] = z.ops[1].val
                        cur -= z.ops[1].val
                        continue
                    cur += -x.ops[1].val if mn == "sub" else x.ops[1].val
                elif mn in ("lea", "mov") and x.ops[0].k == "r" and x.ops[0].reg == "rsp":
                    cur = ("lost", k)                  # epilogue through a frame register; resolved by the executor
                    self.rsp_lost.add(k)
                elif x.ops and x.ops[0].k == "r" and x.ops[0].reg == "rsp" and mn not in ("cmp", "test"):
                    raise Unsupported("rsp written by %s" % mn)
                if isinstance(cur, tuple):
                    # after `mov rsp, r11` / `lea rsp, [rbp+k]` only pops and ret follow
                    cur = None
            for s in b.succ:
                if s in entry:
                    if entry[s] != cur and cur is not None and entry[s] is not None:
                        raise Unsupported("stack offsets disagree at a join")
                else:
                    entry[s] = cur
                    work.append(s)
        self.rsp = off
        vals = [v for v in off.values() if v is not None]
        self.frame = -min(vals) if vals else 0
        self.prolog_end = self.va + (self.unwind.get("prolog") or 0)

    def body_rsp(self):
        return -self.frame

    def dump(self):
        out = []
        for b in self.blocks:
            out.append("B%d %s succ %s pred %s" % (b.idx, b.term, b.succ, b.pred))
            for k in range(b.start, b.end):
                out.append("   %3d %x %-40s rsp%s" % (k, self.ins[k].addr, self.ins[k].text, self.rsp.get(k)))
        return "\n".join(out)


if __name__ == "__main__":
    import pdbfull
    a = sys.argv[1]
    sk = pdbfull.get(a)
    f = Fn(int(a, 16), sk["size"])
    print(f.dump())
    print("frame %x prolog_end %x unwind %s" % (f.frame, f.prolog_end, f.unwind))
