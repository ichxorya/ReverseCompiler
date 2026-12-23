"""Own semantics of the instruction subset cl 17.00 emits, as an SSA VALUE graph (no third-party lifter).

Each basic block is executed symbolically over locations (16 general registers, 16 xmm registers, the flags, scalar
stack slots). A register-to-register mov, a spill store and its reload create NO value: the location is bound to
the value it copies, so the compiler's transfers (parameter entry transfer, argument setup, return setup,
two-address copies, spills, callee-saved saves) disappear by construction and only values remain. Values that
differ at a join become phi nodes (the only place where a source-level variable with several assignments shows).

An instruction this module cannot model raises rcfn.Unsupported("<mnemonic>"): reported, never guessed.
"""
import struct
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcfn  # noqa: E402
from rcfn import Unsupported, ARG_G, ARG_X, VOLATILE  # noqa: E402


LAX = False      # set by rcdec for the lifter: an unknown instruction leaves an unknown value instead of ending the reading


class V:
    """a value (or an effect: eff=True) of the graph.
    op    const init undef ent phi part rd rdx stk ga ea load trunc zext sext add sub mul and or xor shl shr sar
          rol ror neg not flags cond select call ret store jcc retn ilock intrin fadd fsub fmul fdiv fsqrt fmin fmax
          fneg fabs i2f f2i f2f fconst movd fbits div mod udiv umod ...
    a     argument values;  w  width in bits;  t  'i' integer, 'f' float (w 32/64), 'v' 128-bit, 'fl' flags
    x     op-specific data;  ins  index of the defining instruction (position)"""
    __slots__ = ("op", "a", "w", "t", "x", "ins", "eff", "id", "blk", "up")
    _n = 0

    def __init__(self, op, a=(), w=64, t="i", x=None, ins=None, eff=False, blk=None):
        self.op, self.a, self.w, self.t, self.x, self.ins, self.eff, self.blk = op, list(a), w, t, x, ins, eff, blk
        self.up = None      # scalar written to the low element of an xmm register: ["lo", register value before]
        V._n += 1           # or ["mask", value before, intrinsic, 16 mask bytes, address] (whole-register operation)
        self.id = V._n

    def __repr__(self):
        return "%s#%d%s:%s%d" % (self.op, self.id, ("(%s)" % (self.x,)) if self.x is not None and self.op in (
            "const", "init", "ent", "stk", "ga", "cond", "flags", "ret", "ilock", "intrin", "phi") else "", self.t, self.w)


def mask(w):
    return (1 << w) - 1


def const(val, w, ins=None, t="i"):
    return V("const", (), w, t, val & mask(w) if t == "i" else val, ins)


def sval(v):
    """signed value of an integer constant node"""
    x = v.x
    return x - (1 << v.w) if x >> (v.w - 1) else x


def is_const(v, val=None):
    return v.op == "const" and v.t == "i" and (val is None or v.x == val & mask(v.w))


class Sem:
    def __init__(self, fn, sk=None, objsize=None, novol=None, fglob=None):
        self.fglob = set(fglob or ())  # agent 6 (site fglob): read-only float addresses read as global variables
        self.fconst_reads = {}         # read-only float address -> instructions that read it (site fglob)
        self.novol = set(novol or ())  # frame offsets the caller wants read as plain scalars (see vol_seen)
        self.vol_seen = {}             # frame offset -> (bytes, store ins, load ins): slots kept in memory
        self.volslots = set()          # the ones read as volatile objects
        self.copies = []               # (register value, width, instruction) of every `mov reg, reg`: rcdec._widths
        self.zxsrc = {}                # instruction of a `movzx reg, reg` -> the source register's value before it
        self.fn = fn
        self.sk = sk or {}
        self.objsize = objsize or {}   # frame offset -> size the caller wants for the object there
        self.obj_alt = {}              # frame offset -> (size taken, other sizes worth trying, instruction indexes)
        self.out = {}                  # block idx -> state at exit
        self.entry = {}                # (block idx, loc) -> the 'ent' placeholder
        self.eff = {}                  # block idx -> effects in instruction order
        self.rdata = [(r, r + max(v, s)) for n, r, v, raw, s in fn.im.secs if n == ".rdata"]
        self.notes = []
        self.sw_idx = {}
        self.slot_w = {}               # id of a slot read node -> instruction that wrote the slot in its block
        self._prepass()
        for b in fn.blocks:
            self._run(b)

    # ------------------------------------------------------------------ frame
    def _aliases(self):
        """registers that hold a stack address (a frame register, `mov r11, rsp` of a prologue, the epilogue's
        `lea r11, [rsp+k]`): forward dataflow over the blocks, reg -> offset relative to the entry rsp, kept per
        instruction in self.alias_at"""
        fn = self.fn
        ins = fn.ins
        B = {b.idx: b for b in fn.blocks}
        first = fn.blocks[0].idx
        IN = {first: {}}
        work = [first]
        at = {}
        while work:
            bi = work.pop()
            b = B[bi]
            st = dict(IN[bi])
            for k in range(b.start, b.end):
                x = ins[k]
                at[k] = dict(st)
                r = fn.rsp.get(k)
                o = x.ops
                mn = x.mn
                if mn == "mov" and len(o) == 2 and o[0].k == "r" and o[0].w == 64 and o[1].k == "r":
                    if o[0].reg == "rsp":
                        pass
                    elif o[1].reg == "rsp" and r is not None:
                        st[o[0].reg] = r
                    elif o[1].reg in st:
                        st[o[0].reg] = st[o[1].reg]
                    else:
                        st.pop(o[0].reg, None)
                elif mn == "lea" and o[0].w == 64 and o[1].index is None and o[1].base == "rsp" and r is not None:
                    if o[0].reg != "rsp":
                        st[o[0].reg] = r + o[1].disp
                elif mn == "lea" and o[0].w == 64 and o[1].index is None and o[1].base in st:
                    if o[0].reg != "rsp":
                        st[o[0].reg] = st[o[1].base] + o[1].disp
                elif mn == "call":
                    for v in VOLATILE:
                        st.pop(v, None)
                elif mn == "pop":
                    st.pop(o[0].reg, None)
                elif mn in ("mul", "imul", "div", "idiv", "cdq", "cqo", "cmpxchg", "xadd", "xchg", "rdtsc"):
                    for v in ("rax", "rdx"):
                        st.pop(v, None)
                    for q in o:
                        if q.k == "r":
                            st.pop(q.reg, None)
                elif o and o[0].k == "r" and mn not in ("cmp", "test", "push", "comiss", "ucomiss", "comisd",
                                                        "ucomisd", "bt"):
                    st.pop(o[0].reg, None)
            for sidx in b.succ:
                if sidx not in IN:
                    IN[sidx] = dict(st)
                    work.append(sidx)
                else:
                    new = {reg: v for reg, v in IN[sidx].items() if st.get(reg) == v}
                    if new != IN[sidx]:
                        IN[sidx] = new
                        work.append(sidx)
        self.alias_at = at

    def _base_off(self, k, o):
        """entry-relative offset of memory operand o's base at instruction k when it is a stack address"""
        if o.base == "rsp":
            r = self.fn.rsp.get(k)
            return None if r is None else r
        return self.alias_at.get(k, {}).get(o.base)

    def _prepass(self):
        fn = self.fn
        ins = fn.ins
        body = fn.body_rsp()
        self._aliases()
        b0 = fn.blocks[0]
        self.fp = None
        # accesses
        acc = []                       # (off, bytes, kind, ins)
        taken = set()
        reach = set()
        for b in fn.blocks:
            reach.update(range(b.start, b.end))
        for k in sorted(reach):
            x = ins[k]
            for n, o in enumerate(x.ops):
                if o.k != "m" or o.base in (None, "rip"):
                    continue
                sb = self._base_off(k, o)
                if sb is None:
                    continue
                off = sb + o.disp
                if x.mn == "lea":
                    d = x.ops[0].reg
                    if d == "rsp" or o.index is None and self._frame_alias(k, d):
                        continue
                    taken.add(off)
                    acc.append((off, 0, "lea", k))
                elif o.index:
                    taken.add(off)
                    acc.append((off, o.w // 8, "idx", k))
                else:
                    wr = n == 0 and x.mn in ("mov", "movss", "movsd", "movaps", "movups", "movdqa", "movdqu", "movq",
                                             "movd", "movapd", "movupd") or x.mn.startswith("set")
                    acc.append((off, o.w // 8, "w" if wr else "r", k))
            if x.mn == "mov" and len(x.ops) == 2 and x.ops[1].k == "r" and x.ops[0].k == "r" and x.ops[0].reg != "rsp":
                # a stack address copied into a register that is not a frame alias escapes too
                src = x.ops[1].reg
                sb = fn.rsp.get(k) if src == "rsp" else self.alias_at.get(k, {}).get(src)
                if sb is not None and not self._frame_alias(k, x.ops[0].reg):
                    taken.add(sb)
                    acc.append((sb, 0, "lea", k))
        self.acc = acc
        # PDB locals (dev build; frame offsets hold when the function is instruction-identical: tier high)
        pl = []
        if self.sk.get("tier") == "high":
            for l in self.sk.get("locals") or []:
                fr = l.get("frame") or ""
                try:
                    if fr.startswith("rsp"):
                        off = body + int(fr[3:] or "0", 16)
                    else:
                        continue
                except ValueError:
                    continue
                pl.append((off, l.get("size") or 0, l.get("name"), l.get("type")))
        # parameter homes: the incoming register of parameter i stored to its own home slot before the first call
        homes = {}
        written = set()                                # registers that no longer hold their incoming value
        for k in range(b0.start, b0.end):
            x = ins[k]
            if x.mn == "call":
                if k in fn.chkstk:
                    continue
                break
            if x.ops and x.ops[0].k == "r" and x.mn not in ("cmp", "test", "push", "comiss", "ucomiss", "comisd",
                                                            "ucomisd"):
                written.add(x.ops[0].reg)
                continue
            if len(x.ops) != 2 or x.ops[0].k != "m" or x.ops[1].k != "r" or x.ops[0].index:
                continue
            if x.ops[1].reg in written:
                continue
            sb = self._base_off(k, x.ops[0])
            if sb is None:
                continue
            off = sb + x.ops[0].disp
            reg = x.ops[1].reg
            if off >= 8 and (off - 8) % 8 == 0 and (off - 8) // 8 < 4:
                i = (off - 8) // 8
                # the compiler homes a parameter in the prologue, before it sets the frame up. The same store
                # behind the prologue is an assignment to a local that it put into the parameter's unused home
                # slot (`T copy = a1; f(&copy);`, a class passed on by value)
                if fn.prolog_end > fn.va and x.addr >= fn.prolog_end:
                    continue
                if (x.mn == "mov" and reg == rcfn.ARG_G[i]) or (x.mn in ("movss", "movsd") and reg == rcfn.ARG_X[i]):
                    homes[off] = i
        self.homes = homes
        # the leading PDB entries at entry+8, +0x10 ... are the parameters' homes: locals only when really homed
        k = 0
        while k < len(pl) and pl[k][0] == 8 + 8 * k:
            k += 1
        pl = [p for i, p in enumerate(pl) if i >= k or p[0] in homes]
        self.pdb_locals = pl
        # save slots: a callee-saved register stored to a slot in the prologue, or stored and loaded back
        saves = set()
        st, ld, pro = set(), set(), set()
        for k in sorted(reach):
            x = ins[k]
            if len(x.ops) != 2 or x.mn not in ("mov", "movaps", "movdqa"):
                continue
            d, sr = x.ops
            if d.k == "m" and sr.k == "r" and not d.index and sr.reg in rcfn.SAVED:
                sb = self._base_off(k, d)
                if sb is not None:
                    st.add((sb + d.disp, sr.reg))
                    if x.addr < fn.prolog_end:
                        pro.add((sb + d.disp, sr.reg))
            elif d.k == "r" and sr.k == "m" and not sr.index and d.reg in rcfn.SAVED:
                sb = self._base_off(k, sr)
                if sb is not None:
                    ld.add((sb + sr.disp, d.reg))
        for off, reg in st:
            if (off, reg) in ld or (off, reg) in pro:
                saves.add(off)
        self.saves = saves
        # scalars that end an address-only object: slots that are read back (a frame slot that is only written
        # is no temporary of the compiler, it emits no dead stores: it lies inside an escaped object)
        scal = sorted({a[0] for a in acc if a[2] == "r" or (a[2] == "w" and a[0] >= 0)})
        pushed = {fn.rsp[k] - 8 for k in sorted(reach) if ins[k].mn == "push" and ins[k].addr < fn.prolog_end
                  and fn.rsp.get(k) is not None}      # the slots of pushed registers end the locals area
        bounds = sorted(set(taken) | {p[0] for p in pl} | saves | pushed | {0})
        objs = []
        for t in sorted(taken):
            hit = None
            for off, size, name, typ in pl:
                if size and off <= t < off + size:
                    hit = [off, off + size, name, typ]
                    break
            if hit is None:
                nxt = [bnd for bnd in bounds if bnd > t]
                lim = nxt[0] if nxt else t + 8
                if t in homes:                         # a homed parameter: one 8-byte object
                    lim = t + 8
                elif t >= 8:                           # a local in the home area
                    lim = min(lim, 0x28)
                # an object without a PDB record (a compiler temporary): the accesses that continue from its start
                end = t
                grew = True
                while grew:
                    grew = False
                    for off, n, kind, k in acc:
                        if kind in ("r", "w", "idx") and t <= off <= end and off + n > end and off + n <= lim:
                            end = off + n
                            grew = True
                ext = end - t
                if end == t:
                    # only its address is used: up to the next thing known in the frame
                    above = [q for q in scal if q > t]
                    end = min([lim] + above[:1])
                    end = min(lim, (end + 7) & ~7 if (end - t) % 8 else end)
                    alts = [n for n in (1, 4) if end - t == 8]
                else:
                    # a directly accessed object is as large as its accesses reach. Measured on 3,897 such objects
                    # with a debug record: 59.6 % have exactly that size, 4.2 % that size rounded up to 8 bytes
                    # (the rest are larger objects of which only a part is accessed). The rounded size stays an
                    # alternative.
                    r8 = min(lim, (end + 7) & ~7)
                    alts = [r8 - t] if r8 != end else []
                want = self.objsize.get(t)
                if want is not None and max(ext, 1) <= want <= lim - t:
                    end = t + want
                self.obj_alt[t] = (end - t, alts, sorted({k for off, n, kind, k in acc
                                                          if t <= off < max(end, t + 1)}))
                hit = [t, max(end, t + 1), None, None]
            objs.append(hit)
        # scalar accesses that overlap without the same start (a value read in parts): memory too
        sc = sorted((a for a in acc if a[2] in ("r", "w") and not any(o[0] <= a[0] < o[1] for o in objs)),
                    key=lambda a: (a[0], -a[1]))
        cur = None
        for off, n, kind, k in sc:
            if cur and off < cur[1] and off != cur[0]:
                cur[2] = True
                cur[1] = max(cur[1], off + n)
            elif cur and off == cur[0]:
                cur[1] = max(cur[1], off + n)
            else:
                if cur and cur[2]:
                    objs.append([cur[0], cur[1], None, None])
                cur = [off, off + n, False]
        if cur and cur[2]:
            objs.append([cur[0], cur[1], None, None])
        # scalars the function keeps in memory: a slot that is written and read back inside one block while the
        # register that was stored (or the constant) is still at hand. The compiler never reloads what it still
        # holds, so the source accessed the variable as volatile: a volatile local, or a local handed to an
        # inlined helper by volatile reference (compiled probes t_ref / t_vol / t_c: the same instructions).
        IMPL = ("mul", "div", "idiv", "cdq", "cqo", "cdqe", "cwde", "cbw", "cmpxchg", "xchg", "xadd", "cpuid",
                "rdtsc")
        MOVS = ("mov", "movss", "movsd", "movaps", "movups", "movdqa", "movdqu", "movq", "movd", "movapd",
                "movupd")
        for b in fn.blocks:
            last = {}                                  # slot -> (ins, stored register or None, bytes, class)
            for k in range(b.start, b.end):
                x = ins[k]
                if x.mn == "call" or x.rep or x.mn in IMPL or (x.mn == "imul" and len(x.ops) == 1):
                    last.clear()
                    continue
                xcls = "x" if any(o.k == "r" and str(o.reg).startswith("xmm") for o in x.ops) else "g"
                for n, o in enumerate(x.ops):
                    if o.k != "m" or o.base in (None, "rip") or o.index or x.mn == "lea":
                        continue
                    sb = self._base_off(k, o)
                    if sb is None:
                        continue
                    if n == 0 and (x.mn in MOVS or x.mn.startswith("set")):
                        continue                       # the write itself
                    e = last.get(sb + o.disp)
                    if e is not None and e[2] == o.w // 8 and e[3] == xcls:
                        self.vol_seen.setdefault(sb + o.disp, (e[2], e[0], k))
                if x.ops and x.ops[0].k == "r" and x.mn not in ("cmp", "test", "push", "comiss", "ucomiss",
                                                                "comisd", "ucomisd"):
                    for off in [q for q, e in last.items() if e[1] == x.ops[0].reg]:
                        del last[off]
                if len(x.ops) == 2 and x.ops[0].k == "m" and not x.ops[0].index and x.mn in ("mov", "movss",
                                                                                              "movsd"):
                    sb = self._base_off(k, x.ops[0])
                    if sb is not None:
                        s = x.ops[1]
                        if s.k == "r":
                            last[sb + x.ops[0].disp] = (k, s.reg, x.ops[0].w // 8,
                                                        "x" if str(s.reg).startswith("xmm") else "g")
                        elif s.k == "i":
                            last[sb + x.ops[0].disp] = (k, None, x.ops[0].w // 8, "g")
                        else:
                            last.pop(sb + x.ops[0].disp, None)
        # agent 6 (form deadvol, probe a6/pr4.cpp): a slot of the home area (above the return address) that is
        # written behind the prologue and never read, never address-taken, never part of a larger access: the
        # compiler removes a dead store to a scalar and to an unescaped aggregate alike, so the source kept the
        # variable in memory (a volatile member / local, compiled probe: the same store at the same place)
        for off, n, kind, k in acc:
            if kind != "w" or off < 8 or off in homes or off in saves or off in self.vol_seen or \
                    ins[k].addr < fn.prolog_end or ins[k].mn != "mov" or n not in (1, 2, 4, 8):
                continue
            if any((a[0] < off + n and off < a[0] + max(a[1], 1)) and (a[2] != "w" or a[0] != off or a[1] != n)
                   for a in acc) or any(t <= off for t in taken if off - t < 0x40):
                continue
            self.vol_seen[off] = (n, k, k)
        for off in sorted(self.vol_seen):
            n = self.vol_seen[off][0]
            if off in saves or off in homes or off in pushed or any(o[0] < off + n and off < o[1] for o in objs):
                del self.vol_seen[off]
            elif off not in self.novol:
                objs.append([off, off + n, None, None])
                self.volslots.add(off)
        objs.sort()
        merged = []
        for o in objs:
            if merged and o[0] < merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], o[1])
                merged[-1][2] = merged[-1][2] or o[2]
                merged[-1][3] = merged[-1][3] or o[3]
            else:
                merged.append(list(o))
        self.objs = merged
        # outgoing argument slots: scalar slots above the callee home area that are only written
        rd = {a[0] for a in acc if a[2] == "r"}
        self.argslots = sorted({a[0] for a in acc if a[2] == "w" and a[0] >= body + 0x20 and a[0] < 0 and
                                (a[0] - body) % 8 == 0 and a[0] not in rd and not self.is_mem(a[0], 8)})
        # keep only the run that starts at rsp+0x20
        run, want = [], body + 0x20
        for s_ in self.argslots:
            if s_ == want:
                run.append(s_)
                want += 8
        self.argslots = run
        # a frame slot that is written and never read back, and is neither an outgoing argument nor a save, is a
        # field of an aggregate that lives in memory: the compiler removes a dead store to a scalar, not the store
        # to a member of a memory-resident object. It belongs to the PDB local that covers it, else to the unnamed
        # escaped object below it (the callee reads it through the object's address), else it is an aggregate of
        # its own together with the unnamed objects that touch it.
        def read_back(off, n):
            return any(a[2] == "r" and a[0] < off + n and off < a[0] + a[1] for a in acc)
        fresh = []
        for off, n, kind, k in sorted(acc):
            if kind != "w" or off >= 0 or off in run or off in saves or self.is_mem(off, n) or read_back(off, n):
                continue
            hit = None
            for poff, size, name, typ in pl:
                if size and poff <= off < poff + size:
                    hit = [poff, poff + size, name, typ]
                    break
            if hit is None:
                below = [o for o in self.objs if o[1] <= off]
                if below and below[-1][2] is None and not any(a[2] == "r" and below[-1][1] <= a[0] < off
                                                              for a in acc) and below[-1] not in fresh:
                    below[-1][1] = off + n
                    continue
                hit = [off, off + n, None, None]
                fresh.append(hit)
            self.objs.append(hit)
            self.objs.sort(key=lambda o: (o[0], o[1]))
        if fresh:
            merged = []
            for o in sorted(self.objs, key=lambda o: (o[0], o[1])):
                last = merged[-1] if merged else None
                if last is not None and (o[0] < last[1] or (o[0] == last[1] and last[2] is None and o[2] is None
                                                            and (last in fresh or o in fresh))):
                    last[1] = max(last[1], o[1])
                    last[2] = last[2] or o[2]
                    last[3] = last[3] or o[3]
                    if o in fresh:
                        fresh.append(last)
                else:
                    merged.append(o)
            self.objs = merged

    def _frame_alias(self, k, d):
        """True when register d, given a stack address at instruction k, is only a frame base: every later use up
        to its next write is a memory-operand base without index, or `mov rsp, d`"""
        ins = self.fn.ins
        if d == "rbp" and ins[k].addr < self.fn.prolog_end:
            return True
        seen = set()
        work = [k + 1]
        blk = {}
        for b in self.fn.blocks:
            for j in range(b.start, b.end):
                blk[j] = b
        n = 0
        based = False
        while work:
            j = work.pop()
            while j < len(ins) and j not in seen and j in blk:
                seen.add(j)
                n += 1
                if n > 400:
                    return False
                y = ins[j]
                uses_val = False
                for q, op in enumerate(y.ops):
                    if op.k == "r" and op.reg == d and not (q == 0 and y.mn in ("mov", "lea", "pop", "movzx", "movsx",
                                                                          "movsxd") and len(y.ops) == 2):
                        if y.mn == "mov" and y.ops[0].k == "r" and y.ops[0].reg == "rsp":
                            continue
                        uses_val = True
                    if op.k == "m" and op.index == d:
                        uses_val = True
                if uses_val:
                    return False
                if any(op.k == "m" and op.base == d for op in y.ops) or (
                        y.mn == "mov" and y.ops[0].k == "r" and y.ops[0].reg == "rsp"):
                    based = True
                if y.mn in ("call", "jmp") and blk[j].term not in ("jmp", "switch") or y.mn == "call":
                    if d in rcfn.ARG_G:
                        return False                   # the address is an argument
                    if d in VOLATILE:
                        break
                if y.ops and y.ops[0].k == "r" and y.ops[0].reg == d and y.mn in ("mov", "lea", "pop", "movzx",
                                                                               "movsx", "movsxd", "xor"):
                    break
                b = blk[j]
                if j == b.end - 1:
                    for sidx in b.succ:
                        work.append(self.fn.all_blocks[sidx].start)
                    break
                j += 1
        return based

    def is_mem(self, off, n=1):
        for o in self.objs:
            if o[0] <= off < o[1]:
                return True
        return False

    # ------------------------------------------------------------------ state
    def get(self, loc):
        st = self.st
        v = st.get(loc)
        if v is None:
            v = self.entry.get((self.b.idx, loc))
            if v is None:
                v = V("ent", (), 64, "i", (self.b.idx, loc), None, blk=self.b.idx)
                self.entry[(self.b.idx, loc)] = v
            st[loc] = v
        return v

    def rd(self, v, w):
        """the value read at w bits from a general register / slot value"""
        if v.op in ("ent", "part", "phi", "init", "ret", "undef") or v.t != "i":
            return V("rd", [v], w, "i", None, self.k)
        if v.w == w:
            return v
        if w < v.w:
            return trunc(v, w, self.k)
        if v.w == 32:
            return zext(v, w, self.k, True)
        return V("rd", [v], w, "i", None, self.k)

    def rg(self, reg, w):
        return self.rd(self.get(reg), w)

    def wg(self, reg, w, v):
        if w >= 32:
            self.st[reg] = v
        else:
            self.st[reg] = V("part", [v, self.get(reg)], 64, "i", None, self.k)
        self.wr[reg] = self.k

    def rx(self, reg, kind):
        """an xmm register read as 'f32' / 'f64' / 'v' (all 128 bits)"""
        v = self.get(reg)
        return self.asx(v, kind)

    def asx(self, v, kind):
        if kind == "v":
            return v
        w = 32 if kind == "f32" else 64
        if v.t == "f" and v.w == w and v.op not in ("ent", "phi", "init", "ret", "undef"):
            return v
        return V("rdx", [v], w, "f", kind, self.k)

    def wx(self, reg, v):
        self.st[reg] = v
        self.wr[reg] = self.k
        self.xclean.discard(reg)

    def _up(self, reg):
        """where the upper elements of xmm register reg come from when an instruction replaces only its low
        element: the register's value before (None when that is known to be zero: a scalar load, xorps r, r)"""
        if reg in self.xclean:
            return None
        prev = self.st.get(reg)
        if prev is None:
            prev = self.get(reg)
        if prev.op == "fconst" and prev.x[0] == b"\0" * len(prev.x[0]):
            return None
        return ["lo", prev]

    def wxs(self, reg, v):
        """a scalar result written to the low element of an xmm register (the other elements stay)"""
        clean = reg in self.xclean
        v.up = self._up(reg)
        self.wx(reg, v)
        if clean:
            self.xclean.add(reg)

    def in_rdata(self, va):
        rva = va - self.fn.im.base
        return any(a <= rva < e for a, e in self.rdata)

    # ------------------------------------------------------------------ memory operands
    def stack_base(self, o):
        """entry-relative offset of the operand's base when it is a stack address, else None"""
        if o.base == "rsp":
            if self.cur_rsp is None:
                raise Unsupported("rsp unknown")
            return self.cur_rsp
        if o.base and o.base != "rip":
            a = self.alias_at.get(self.k, {}).get(o.base)
            if a is not None:
                return a
            bv = self.st.get(o.base)
            if bv is not None and bv.op == "stk":
                return bv.x
        return None

    def ea(self, o, w=64):
        """the address of a memory operand as a value: ('slot', off) for a scalar stack slot, else a node"""
        if o.seg:
            if o.seg == "gs" and not o.base and not o.index and o.disp == 0x58:
                return V("tlsarr", (), 64, "i", None, self.k)      # TEB.ThreadLocalStoragePointer
            raise Unsupported("segment %s" % o.seg)
        if o.base == "rip":
            return V("ga", (), 64, "i", o.target, self.k)
        sb = self.stack_base(o)
        if sb is not None:
            off = sb + o.disp
            if o.index is None:
                if not self.is_mem(off, max(1, o.w // 8)):
                    return ("slot", off)
                return V("stk", (), 64, "i", off, self.k)
            base = V("stk", (), 64, "i", off, self.k)
            return V("ea", [base, self.rg(o.index, 64)], 64, "i", (True, True, o.scale, 0), self.k)
        a = []
        if o.base:
            a.append(self.rg(o.base, 64))
        if o.index:
            a.append(self.rg(o.index, 64))
        if not a:
            return V("const", (), 64, "i", o.disp & mask(64), self.k)
        return V("ea", a, 64, "i", (bool(o.base), bool(o.index), o.scale, o.disp), self.k)

    def load(self, o, kind="i"):
        """value of a memory operand; kind 'i' (integer of o.w bits), 'f32', 'f64', 'v'"""
        a = self.ea(o)
        w = o.w
        if isinstance(a, tuple):
            v = self.get(("s", a[1]))
            r = self.rd(v, w) if kind == "i" else self.asx(v, kind)
            if r.op in ("rd", "rdx"):                  # where the slot was written (for a read in another type)
                self.slot_w[r.id] = self.wr.get(("s", a[1]))
            return r
        t = "i" if kind == "i" else ("v" if kind == "v" else "f")
        if a.op == "tlsarr" and (kind != "i" or w != 64):
            raise Unsupported("segment gs")
        if a.op == "ga" and kind != "i" and self.in_rdata(a.x):
            if kind in ("f32", "f64"):
                self.fconst_reads.setdefault(a.x, set()).add(self.k)
            if kind not in ("f32", "f64") or a.x not in self.fglob:
                n = {"f32": 4, "f64": 8, "v": 16}[kind]
                raw = self.fn.im.read(a.x, n)
                return V("fconst", (), n * 8, t, (raw, a.x), self.k)
        v = V("load", [a], w if kind == "i" else {"f32": 32, "f64": 64, "v": 128}[kind], t, None, self.k)
        return v

    def store(self, o, v, kind="i", w=None):
        a = self.ea(o)
        if isinstance(a, tuple):
            self.st[("s", a[1])] = v
            self.wr[("s", a[1])] = self.k
            return
        t = "i" if kind == "i" else ("v" if kind == "v" else "f")
        self.effect(V("store", [a, v], w or o.w, t, kind, self.k, True))

    movloads = ()

    def effect(self, v):
        v.blk = self.b.idx
        self.eff[self.b.idx].append(v)
        return v

    # ------------------------------------------------------------------ run one block
    def _run(self, b):
        fn = self.fn
        self.b = b
        self.st = {}
        if not isinstance(self.movloads, list):
            self.movloads = []         # (load node, register, instruction, block) of every `mov reg, [mem]`
        self.wr = {}                   # location -> index of the instruction that wrote it last in this block
        self.xclean = set()            # xmm registers whose upper elements are zero (scalar load in this block)
        self.eff[b.idx] = []
        self.cur_rsp = fn.rsp.get(b.start)
        for k in range(b.start, b.end):
            x = fn.ins[k]
            self.k = k
            if k in fn.sw_at:                          # the value a jump table is entered with
                self.sw_idx[fn.sw_at[k]] = self.rg(fn.switches[fn.sw_at[k]]["reg"], 64)
            h = _H.get(x.mn)
            if h is None:
                if x.mn[0] == "j" and x.mn[1:] in rcfn.CC:
                    h = Sem.i_jcc
                elif x.mn.startswith("set") and x.mn[3:] in rcfn.CC:
                    h = Sem.i_setcc
                elif x.mn.startswith("cmov") and x.mn[4:] in rcfn.CC:
                    h = Sem.i_cmov
                elif LAX:
                    h = Sem.i_unknown
                else:
                    raise Unsupported(("lock " if x.lock else "") + x.mn)
            h(self, x)
        self.out[b.idx] = self.st
        b_wr = getattr(self, "writers", None)
        if b_wr is None:
            self.writers = {}
        self.writers[b.idx] = self.wr

    # ------------------------------------------------------------------ operands
    def val(self, o, w=None):
        if o.k == "r":
            if o.hi:
                raise Unsupported("high byte register")
            return self.rg(o.reg, o.w)
        if o.k == "i":
            return const(o.val, w or o.w, self.k)
        return self.load(o)

    def setop(self, o, v):
        if o.k == "r":
            if o.hi:
                raise Unsupported("high byte register")
            self.wg(o.reg, o.w, v)
        else:
            self.store(o, v)

    def flags(self, kind, a, w):
        self.st["fl"] = V("flags", a, w, "fl", kind, self.k)

    # ------------------------------------------------------------------ integer instructions
    def i_nop(self, x):
        pass

    def i_mov(self, x):
        d, s = x.ops
        if d.k == "r" and d.reg == "rsp":
            sv = self.st.get(s.reg) if s.k == "r" else None
            if sv is None or sv.op != "stk":
                raise Unsupported("mov rsp")
            self.cur_rsp = sv.x
            return
        if s.k == "r" and s.reg == "rsp":
            self.wg(d.reg, 64, V("stk", (), 64, "i", self.cur_rsp, self.k)) if d.k == "r" else self._bad(x)
            return
        if s.k == "i":
            v = const(s.val, d.w, self.k)
        elif s.k == "r":
            if s.hi:
                raise Unsupported("high byte register")
            if d.k == "m" and d.w == 64:
                v = self.get(s.reg)                    # a full register goes to memory as it is (spill, save)
                a = self.ea(d)
                if isinstance(a, tuple):
                    self.st[("s", a[1])] = v
                    self.wr[("s", a[1])] = self.k
                    return
                v = self.rd(v, 64)
                self.effect(V("store", [a, v], 64, "i", "i", self.k, True))
                return
            if d.k == "r" and s.w in (32, 64):
                self.copies.append((self.get(s.reg), s.w, self.k))
            v = self.rg(s.reg, s.w)
        else:
            if d.k == "r" and d.w == 64:
                a = self.ea(s)
                if isinstance(a, tuple):               # reload of a full register
                    self.st[d.reg] = self.get(("s", a[1]))
                    self.wr[d.reg] = self.k
                    return
            v = self.load(s)
            if d.k == "r" and v.op == "load":
                self.movloads.append((v, d.reg, self.k, self.b.idx))
        self.setop(d, v)

    def _bad(self, x):
        if LAX:
            return self.i_unknown(x)
        raise Unsupported(x.mn)

    def i_unknown(self, x):
        """an instruction only the lifter knows: what it leaves in its register is unknown here"""
        d = x.ops[0] if x.ops else None
        if d is not None and d.k == "r":
            if d.reg.startswith("xmm"):
                self.wx(d.reg, V("undef", (), 128, "v", None, self.k))
            else:
                self.setop(d, V("undef", (), d.w, "i", None, self.k))

    def i_movzx(self, x):
        d, s = x.ops
        if s.k == "r" and not s.hi:
            self.zxsrc[self.k] = self.get(s.reg)
        self.wg(d.reg, d.w, zext(self.val(s), d.w, self.k))

    def i_movsx(self, x):
        d, s = x.ops
        self.wg(d.reg, d.w, sext(self.val(s), d.w, self.k))

    def i_cdqe(self, x):
        self.wg("rax", 64, sext(self.rg("rax", 32), 64, self.k))

    def i_cwde(self, x):
        self.wg("rax", 32, sext(self.rg("rax", 16), 32, self.k))

    def i_cdq(self, x):
        self.wg("rdx", 32, V("signof", [self.rg("rax", 32)], 32, "i", None, self.k))

    def i_cqo(self, x):
        self.wg("rdx", 64, V("signof", [self.rg("rax", 64)], 64, "i", None, self.k))

    def i_lea(self, x):
        d, o = x.ops
        if o.seg:
            raise Unsupported("segment %s" % o.seg)
        if d.reg == "rsp":
            sb = self.stack_base(o)
            if sb is None or o.index:
                raise Unsupported("lea rsp")
            self.cur_rsp = sb + o.disp
            return
        if o.base == "rip":
            v = V("ga", (), 64, "i", o.target, self.k)
            if d.w != 64:
                v = trunc(v, d.w, self.k)
            self.wg(d.reg, d.w, v)
            return
        sb = self.stack_base(o) if d.w == 64 else None
        if sb is not None:
            base = V("stk", (), 64, "i", sb + o.disp, self.k)
            if o.index is None:
                self.wg(d.reg, 64, base)
            else:
                self.wg(d.reg, 64, V("ea", [base, self.rg(o.index, 64)], 64, "i", (True, True, o.scale, 0), self.k))
            return
        a = []
        hb, hi, disp = bool(o.base), bool(o.index), o.disp
        if o.base:
            bv = self.rg(o.base, d.w)
            if is_const(bv):                           # a register known to hold a constant (the zero register)
                disp += sval(bv)
                hb = False
            else:
                a.append(bv)
        if o.index:
            iv = self.rg(o.index, d.w)
            if is_const(iv):
                disp += sval(iv) * o.scale
                hi = False
            else:
                a.append(iv)
        if not a:
            self.wg(d.reg, d.w, const(disp, d.w, self.k))
            return
        self.wg(d.reg, d.w, V("ea", a, d.w, "i", (hb, hi, o.scale, disp), self.k))

    def _bin(self, x, op):
        d, s = x.ops[0], x.ops[1]
        if d.k == "r" and d.reg == "rsp":
            if s.k != "i":
                if self.k not in self.fn.chkstk:
                    raise Unsupported("dynamic stack")
                self.cur_rsp -= self.fn.chkstk[self.k]
                return
            self.cur_rsp += s.val if op == "add" else -s.val
            return
        w = d.w
        if op in ("xor", "sub") and d.k == "r" and s.k == "r" and d.reg == s.reg and not d.hi:
            zero = V("const", (), w, "i", 0, self.k)   # the zero idiom (a 32-bit write clears all 64 bits)
            self.wg(d.reg, w, zero)
            self.flags("res", [zero], w)
            return
        if d.k == "r" and s.k == "i" and not d.hi and ((op == "or" and s.val & mask(w) == mask(w)) or
                                                       (op == "and" and s.val & mask(w) == 0)):
            # `or r, -1` / `and r, 0`: the short encodings of r = -1 / r = 0, the old value is not read
            c = const(-1 if op == "or" else 0, w, self.k)
            self.wg(d.reg, w, c)
            self.flags("res", [c], w)
            return
        if x.lock:
            if d.k != "m":
                raise Unsupported("lock " + x.mn)
            a = self.ea(d)
            if isinstance(a, tuple):
                raise Unsupported("lock on a stack slot")
            n = self.effect(V("ilock", [a, self.val(s, w)], w, "i", op, self.k, True))
            self.flags("res", [n], w)
            return
        a = self.val(d)
        bv = self.val(s, w)
        if op == "or" and w == 64:
            n = self._whole64(a, bv)
            if n is not None:
                # `rdtsc; shl rdx, 32; or rax, rdx` is the compiler's own expansion of __rdtsc() (probe
                # 2026-12-22, agent 4: also when only the low 32 bits are used): the value is the intrinsic's
                self.setop(d, n)
                self.flags("res", [n], w)
                return
        if op in ("shl", "shr", "sar", "rol", "ror"):
            if s.k == "r":
                bv = self.rg("rcx", 8)
                cv = self.get("rcx")
                if cv.op == "load" and cv.t == "i" and cv.w == 32:
                    # agent 6 (form shiftcnt, probe a6/pr6.cpp): a count read as a dword (`mov ecx, [m]`) is an int
                    # count; written `(unsigned char)*(int *)m` the compiler narrows the read to `movzx ecx, byte`
                    bv = cv
            else:
                bv = const(s.val, 8, self.k)
        if op == "shr" and w == 64 and s.k == "i" and (s.val & 63) < 32 and a.op == "zext" and a.x == "imp" and \
                a.a and a.a[0].op == "load" and a.a[0].w == 32 and a.a[0].t == "i" and self._sole_read(a.a[0].ins, d):
            # agent 6 (form wideld, probe a6/pr3.cpp): `mov r32, dword [m]; shr r64, k` is a 64-bit field read the
            # compiler narrowed (only bits below 32 are used) while it kept the 64-bit shift; a 32-bit read
            # extended to 64 bits compiles to a 32-bit shift
            ld = a.a[0]
            a = V("load", list(ld.a), 64, "i", ld.x, ld.ins)
        if op == "sar" and s.k == "i":
            q = self._pow2div(a, s.val & 63, w)
            if q is not None:
                self.setop(d, q)
                self.flags("res", [q], w)
                return
        r = V(op, [a, bv], w, "i", None, self.k)
        self.setop(d, r)
        if op == "sub":
            self.st["fl"] = V("flags", [a, bv, r], w, "fl", "cmp", self.k)
        else:
            self.flags("res", [r], w)

    def _sole_read(self, j, d):
        """agent 6 (form wideld): instruction j loaded register operand d's register in the current block and no
        instruction between j and the current one reads or copies that register (the load has this one use)"""
        ins = self.fn.ins
        if j is None or d.k != "r" or not (0 <= j < self.k):
            return False
        x = ins[j]
        if not x.ops or x.ops[0].k != "r" or x.ops[0].reg != d.reg:
            return False
        for q in range(j + 1, self.k):
            y = ins[q]
            if y.mn in ("call", "ret", "jmp") or y.mn.startswith("j"):
                return False
            for o in y.ops:
                if (o.k == "r" and o.reg == d.reg) or (o.k == "m" and d.reg in (o.base, o.index)):
                    return False
        return True

    def _pow2div(self, a, k, w):
        """agent 5 (census 0x1419e7890, probe scratch a5/d1.cpp): a signed division by 2^k is compiled as
        `cdq; sub eax, edx; sar eax, 1` (k = 1) or `cdq; and edx, 2^k - 1; add / lea; sar k`; the sign may also come
        from `sar x, w - 1`. -> the division node x / 2^k, or None"""
        def bare(v):
            while v.op in ("trunc", "zext", "rd") and v.a:
                v = v.a[0]
            return v

        def sign_of(sg, x):
            sg = bare(sg)
            if sg.op == "signof":
                return bare(sg.a[0]) is bare(x)
            return sg.op == "sar" and sg.a[1].op == "const" and sg.a[1].x in (31, 63) and bare(sg.a[0]) is bare(x)
        if k < 1 or k >= w - 1 or w not in (32, 64):
            return None
        x = None
        if k == 1 and a.op == "sub" and sign_of(a.a[1], a.a[0]):
            x = a.a[0]
        elif a.op == "add":
            for u, t in ((a.a[0], a.a[1]), (a.a[1], a.a[0])):
                t = bare(t)
                if t.op == "and" and t.a[1].op == "const" and (t.a[1].x & ((1 << w) - 1)) == (1 << k) - 1 and \
                        sign_of(t.a[0], u):
                    x = u
                    break
        if x is None:
            return None
        return V("div", [x, const(1 << k, w, self.k), V("signof", [x], w, "i", None, self.k)], w, "i", None, self.k)

    @staticmethod
    def _whole64(a, b):
        """a | b rebuilds the 64-bit value n of an instruction pair edx:eax from its halves"""
        def nz(v):
            return v.a[0] if v.op == "zext" else v
        for lo, hi in ((a, b), (b, a)):
            if hi.op != "shl" or hi.a[1].op != "const" or hi.a[1].x != 32:
                continue
            h, l = nz(hi.a[0]), nz(lo)
            if h.op == "hi32" and l.op == "trunc" and l.w == 32 and l.a[0] is h.a[0] and h.a[0].op == "intrin":
                return h.a[0]
        return None

    def i_add(self, x):
        self._bin(x, "add")

    def i_sub(self, x):
        self._bin(x, "sub")

    def i_and(self, x):
        self._bin(x, "and")

    def i_or(self, x):
        self._bin(x, "or")

    def i_xor(self, x):
        self._bin(x, "xor")

    def i_shl(self, x):
        if len(x.ops) == 1:
            x.ops.append(_imm1())
        self._bin(x, "shl")

    def i_shr(self, x):
        if len(x.ops) == 1:
            x.ops.append(_imm1())
        self._bin(x, "shr")

    def i_sar(self, x):
        if len(x.ops) == 1:
            x.ops.append(_imm1())
        self._bin(x, "sar")

    def i_rol(self, x):
        if len(x.ops) == 1:
            x.ops.append(_imm1())
        self._bin(x, "rol")

    def i_ror(self, x):
        if len(x.ops) == 1:
            x.ops.append(_imm1())
        self._bin(x, "ror")

    def i_imul(self, x):
        o = x.ops
        if len(o) == 1:
            a, bv = self.rg("rax", o[0].w), self.val(o[0])
            w = o[0].w
            self.wg("rdx", w, V("mulhi", [a, bv], w, "i", "s", self.k))
            self.wg("rax", w, V("mul", [a, bv], w, "i", None, self.k))
            self.st["fl"] = V("undef", (), 64, "fl", "imul", self.k)
            return
        if len(o) == 2:
            a, bv = self.val(o[0]), self.val(o[1], o[0].w)
        else:
            a, bv = self.val(o[1]), const(o[2].val, o[0].w, self.k)
        r = V("mul", [a, bv], o[0].w, "i", None, self.k)
        self.wg(o[0].reg, o[0].w, r)
        self.flags("res", [r], o[0].w)

    def i_mul(self, x):
        o = x.ops
        a, bv = self.rg("rax", o[0].w), self.val(o[0])
        w = o[0].w
        self.wg("rdx", w, V("mulhi", [a, bv], w, "i", "u", self.k))
        self.wg("rax", w, V("mul", [a, bv], w, "i", None, self.k))
        self.st["fl"] = V("undef", (), 64, "fl", "mul", self.k)

    def _div(self, x, signed):
        o = x.ops[0]
        w = o.w
        lo, hi, dv = self.rg("rax", w), self.rg("rdx", w), self.val(o)
        q = V("div" if signed else "udiv", [lo, dv, hi], w, "i", None, self.k)
        r = V("mod" if signed else "umod", [lo, dv, hi], w, "i", None, self.k)
        self.wg("rax", w, q)
        self.wg("rdx", w, r)
        self.st["fl"] = V("undef", (), 64, "fl", "div", self.k)

    def i_idiv(self, x):
        self._div(x, True)

    def i_div(self, x):
        self._div(x, False)

    def _un(self, x, op):
        d = x.ops[0]
        w = d.w
        if x.lock:
            if d.k != "m":
                raise Unsupported("lock " + x.mn)
            a = self.ea(d)
            if isinstance(a, tuple):
                raise Unsupported("lock on a stack slot")
            n = self.effect(V("ilock", [a], w, "i", op, self.k, True))
            self.flags("res", [n], w)
            return
        a = self.val(d)
        if op in ("inc", "dec"):
            r = V("add" if op == "inc" else "sub", [a, const(1, w, self.k)], w, "i", None, self.k)
            self.setop(d, r)
            if op == "dec":
                self.st["fl"] = V("flags", [a, const(1, w, self.k), r], w, "fl", "cmp", self.k)
            else:
                self.flags("res", [r], w)
        elif op == "neg":
            r = V("neg", [a], w, "i", None, self.k)
            self.setop(d, r)
            self.st["fl"] = V("flags", [r, a], w, "fl", "neg", self.k)
        else:
            r = V("not", [a], w, "i", None, self.k)
            self.setop(d, r)

    def i_inc(self, x):
        self._un(x, "inc")

    def i_dec(self, x):
        self._un(x, "dec")

    def i_neg(self, x):
        self._un(x, "neg")

    def i_not(self, x):
        self._un(x, "not")

    def i_cmp(self, x):
        a, s = x.ops
        av = self.val(a)
        self.st["fl"] = V("flags", [av, self.val(s, a.w)], a.w, "fl", "cmp", self.k)

    def i_test(self, x):
        a, s = x.ops
        av = self.val(a)
        if s.k == "r" and a.k == "r" and a.reg == s.reg:
            self.st["fl"] = V("flags", [av, av], a.w, "fl", "test", self.k)
        else:
            self.st["fl"] = V("flags", [av, self.val(s, a.w)], a.w, "fl", "test", self.k)

    def i_bt(self, x):
        a, s = x.ops
        self.st["fl"] = V("flags", [self.val(a), self.val(s, 8)], a.w, "fl", "bt", self.k)

    def _btx(self, x, op):
        a, s = x.ops
        if s.k != "i":
            raise Unsupported(x.mn + " reg")
        if x.lock:
            ad = self.ea(a)
            if isinstance(ad, tuple):
                raise Unsupported("lock on a stack slot")
            n = self.effect(V("ilock", [ad, const(s.val, 8, self.k)], a.w, "i", x.mn, self.k, True))
            self.st["fl"] = V("flags", [n], 8, "fl", "carry", self.k)
            return
        av = self.val(a)
        m = 1 << (s.val & (a.w - 1))
        if op == "and":
            r = V("and", [av, const(~m, a.w, self.k)], a.w, "i", None, self.k)
        else:
            r = V(op, [av, const(m, a.w, self.k)], a.w, "i", None, self.k)
        self.setop(a, r)
        self.st["fl"] = V("flags", [av, const(s.val, 8, self.k)], a.w, "fl", "bt", self.k)

    def i_btr(self, x):
        self._btx(x, "and")

    def i_bts(self, x):
        self._btx(x, "or")

    def i_btc(self, x):
        self._btx(x, "xor")

    def i_setcc(self, x):
        cc = rcfn.CC[x.mn[3:]]
        c = V("cond", [self.get("fl")], 8, "i", cc, self.k)
        d = x.ops[0]
        if d.k == "r" and d.w == 8 and not getattr(d, "hi", False):
            z = self.get(d.reg)
            j = self.wr.get(d.reg)
            if z is not None and z.op == "const" and z.x == 0 and j is not None and 0 <= j < self.k and \
                    self.fn.ins[j].mn == "xor" and self.fn.ins[j].ops[0].w == 32:
                # agent 6 (form setint, probe a6/pr13.cpp): `xor r32, r32` before the compare and `setcc r8` is a
                # comparison kept in an int variable (`int r = a > b;`); a byte variable gets no xor (`cmp al, 1`),
                # a bool `test al, al`
                self.wg(d.reg, 32, zext(c, 32, self.k))
                return
        self.setop(d, c)

    def i_cmov(self, x):
        cc = rcfn.CC[x.mn[4:]]
        d, s = x.ops
        c = V("cond", [self.get("fl")], 8, "i", cc, self.k)
        self.wg(d.reg, d.w, V("select", [c, self.val(s), self.val(d)], d.w, "i", None, self.k))

    def i_sbb(self, x):
        d, s = x.ops
        if d.k == "r" and s.k == "r" and d.reg == s.reg:
            c = V("cond", [self.get("fl")], 8, "i", "b", self.k)
            r = V("neg", [zext(c, d.w, self.k)], d.w, "i", None, self.k)
            self.wg(d.reg, d.w, r)
            self.flags("res", [r], d.w)
            return
        raise Unsupported("sbb")

    def i_push(self, x):
        o = x.ops[0]
        if o.k != "r":
            raise Unsupported("push %s" % o.k)
        self.cur_rsp -= 8
        self.st[("s", self.cur_rsp)] = self.get(o.reg)

    def i_pop(self, x):
        o = x.ops[0]
        if self.cur_rsp is None:
            raise Unsupported("pop with unknown rsp")
        self.st[o.reg] = self.get(("s", self.cur_rsp))
        self.cur_rsp += 8

    def i_xchg(self, x):
        d, s = x.ops
        if d.k == "m" and s.k == "r":
            a = self.ea(d)
            if isinstance(a, tuple):
                raise Unsupported("xchg on a stack slot")
            n = self.effect(V("ilock", [a, self.rg(s.reg, s.w)], s.w, "i", "xchg", self.k, True))
            self.wg(s.reg, s.w, n)
            return
        if d.k == "r" and s.k == "r" and d.reg == s.reg:
            return
        raise Unsupported("xchg")

    def i_xadd(self, x):
        d, s = x.ops
        if not x.lock or d.k != "m":
            raise Unsupported("xadd")
        a = self.ea(d)
        if isinstance(a, tuple):
            raise Unsupported("lock on a stack slot")
        n = self.effect(V("ilock", [a, self.rg(s.reg, s.w)], s.w, "i", "xadd", self.k, True))
        self.wg(s.reg, s.w, n)
        self.st["fl"] = V("undef", (), 64, "fl", "xadd", self.k)

    def i_cmpxchg(self, x):
        d, s = x.ops
        if not x.lock or d.k != "m":
            raise Unsupported("cmpxchg")
        a = self.ea(d)
        if isinstance(a, tuple):
            raise Unsupported("lock on a stack slot")
        cmpv = self.rg("rax", s.w)
        n = self.effect(V("ilock", [a, self.rg(s.reg, s.w), cmpv], s.w, "i", "cmpxchg", self.k, True))
        self.wg("rax", s.w, n)
        self.st["fl"] = V("flags", [n, cmpv], s.w, "fl", "cmp", self.k)

    def i_intrin0(self, x):
        self.effect(V("intrin", (), 0, "i", {"mfence": "_mm_mfence", "pause": "_mm_pause", "lfence": "_mm_lfence",
                                             "sfence": "_mm_sfence"}[x.mn], self.k, True))

    def i_prefetchw(self, x):
        # CgiAddPrefetchWForLockCmpXchg (called from CgiLockCmpXchg): the compiler adds `prefetchw [m]` itself in
        # front of a loop around `lock cmpxchg [m]`; with a lock cmpxchg of the same address ahead it is not source
        o = x.ops[0]
        for j in range(self.k + 1, min(self.k + 40, len(self.fn.ins))):
            y = self.fn.ins[j]
            if y.mn == "cmpxchg" and y.lock and y.ops[0].base == o.base and y.ops[0].disp == o.disp:
                return
        a = self.ea(o)
        if isinstance(a, tuple):
            raise Unsupported("prefetchw of a slot")
        self.effect(V("intrin", [a], 0, "i", "_m_prefetchw", self.k, True))

    def i_rdtsc(self, x):
        n = self.effect(V("intrin", (), 64, "i", "__rdtsc", self.k, True))
        self.wg("rax", 32, trunc(n, 32, self.k))
        self.wg("rdx", 32, V("hi32", [n], 32, "i", None, self.k))

    # ------------------------------------------------------------------ control
    def i_jcc(self, x):
        cc = rcfn.CC[x.mn[1:]]
        c = V("cond", [self.get("fl")], 8, "i", cc, self.k)
        self.effect(V("jcc", [c], 0, "e", None, self.k, True))

    def i_jmp(self, x):
        o = x.ops[0]
        if self.b.term == "jmp":
            return
        if self.b.term == "switch":
            self.effect(V("switch", [self.sw_idx[self.k]], 0, "e", self.fn.switches[self.k], self.k, True))
            return
        self._call(x, tail=True)

    def i_call(self, x):
        if self.k in self.fn.chkstk:                   # the stack probe of the prologue: no source statement
            return
        self._call(x, tail=False)

    def _call(self, x, tail):
        o = x.ops[0]
        tgt = None
        fnv = None
        if o.k == "i":
            tgt = o.val & mask(64)
        elif o.k == "r":
            fnv = self.rg(o.reg, 64)
        else:
            fnv = self.load(o)
        argv = {}
        for r in ARG_G + ARG_X:
            argv[r] = self.get(r)
        rsp = self.cur_rsp
        if tail:
            # the epilogue has run: stack arguments of a tail call are the caller's own (not modelled)
            pass
        else:
            for s in self.argslots:
                v = self.st.get(("s", s))
                if v is not None:
                    argv[("s", s)] = v
        c = V("call", [fnv] if fnv is not None else [], 64, "i",
              {"target": tgt, "argv": argv, "tail": tail, "wr": dict(self.wr), "rsp": rsp}, self.k, True)
        self.effect(c)
        for r in VOLATILE:
            self.st[r] = V("undef", (), 64, "i", ("call", self.k), self.k)
            self.wr.pop(r, None)
        self.st["rax"] = V("ret", [c], 64, "i", "rax", self.k)
        self.st["xmm0"] = V("ret", [c], 128, "v", "xmm0", self.k)
        self.st["fl"] = V("undef", (), 64, "fl", "call", self.k)
        if not tail:
            for s in self.argslots:
                self.st[("s", s)] = V("undef", (), 64, "i", ("call", self.k), self.k)
            for s in range(rsp, rsp + 0x20, 8):
                if ("s", s) in self.st:
                    self.st[("s", s)] = V("undef", (), 64, "i", ("call", self.k), self.k)
        else:
            self.effect(V("retn", (), 0, "e", {"rax": self.st["rax"], "xmm0": self.st["xmm0"], "tail": c}, self.k, True))

    def i_ret(self, x):
        self.effect(V("retn", (), 0, "e", {"rax": self.get("rax"), "xmm0": self.get("xmm0"), "tail": None}, self.k, True))

    def i_stop(self, x):
        pass

    # ------------------------------------------------------------------ SSE scalar
    def _fk(self, x):
        return "f64" if x.mn.endswith("sd") or x.mn.endswith("pd") else "f32"

    def i_movss(self, x):
        d, s = x.ops
        kind = "f64" if x.mn == "movsd" else "f32"
        if d.k == "r":
            if s.k == "r":
                # movss xmm, xmm replaces the low element only (the compiler copies scalars with movaps)
                v = self.rx(s.reg, kind)
                up = self._up(d.reg)
                if up is None:
                    self.wx(d.reg, v)
                    self.xclean.add(d.reg)
                else:
                    self.wx(d.reg, V("vlo", [up[1], v], 128, "v", kind, self.k))
                return
            self.wx(d.reg, self.load(s, kind))
            self.xclean.add(d.reg)
        else:
            a = self.ea(d)
            v = self.rx(s.reg, kind)
            if isinstance(a, tuple):
                self.st[("s", a[1])] = v
                self.wr[("s", a[1])] = self.k
                return
            self.effect(V("store", [a, v], 32 if kind == "f32" else 64, "f", kind, self.k, True))

    def i_movaps(self, x):
        d, s = x.ops
        if d.k == "r":
            if s.k == "r":
                clean = s.reg in self.xclean
                self.wx(d.reg, self.get(s.reg))
                if clean:
                    self.xclean.add(d.reg)
            else:
                a = self.ea(s)
                if isinstance(a, tuple):
                    self.wx(d.reg, self.get(("s", a[1])))
                elif a.op == "ga" and self.in_rdata(a.x):
                    self.wx(d.reg, V("fconst", (), 128, "v", (self.fn.im.read(a.x, 16), a.x), self.k))
                else:
                    self.wx(d.reg, V("load", [a], 128, "v", x.mn, self.k))
        else:
            a = self.ea(d)
            v = self.get(s.reg)
            if isinstance(a, tuple):
                self.st[("s", a[1])] = v
                self.wr[("s", a[1])] = self.k
                return
            self.effect(V("store", [a, v], 128, "v", x.mn, self.k, True))

    def _fbin(self, x, op):
        d, s = x.ops
        kind = self._fk(x)
        a = self.rx(d.reg, kind)
        bv = self.rx(s.reg, kind) if s.k == "r" else self.load(s, kind)
        self.wxs(d.reg, V(op, [a, bv], 32 if kind == "f32" else 64, "f", None, self.k))

    def i_fadd(self, x):
        self._fbin(x, "fadd")

    def i_fsub(self, x):
        self._fbin(x, "fsub")

    def i_fmul(self, x):
        self._fbin(x, "fmul")

    def i_fdiv(self, x):
        self._fbin(x, "fdiv")

    def i_fmin(self, x):
        self._fbin(x, "fmin")

    def i_fmax(self, x):
        self._fbin(x, "fmax")

    def i_fsqrt(self, x):
        d, s = x.ops
        kind = self._fk(x)
        bv = self.rx(s.reg, kind) if s.k == "r" else self.load(s, kind)
        self.wxs(d.reg, V("fsqrt", [bv], 32 if kind == "f32" else 64, "f", None, self.k))

    def i_comiss(self, x):
        d, s = x.ops
        kind = "f64" if x.mn.endswith("sd") else "f32"
        a = self.rx(d.reg, kind)
        bv = self.rx(s.reg, kind) if s.k == "r" else self.load(s, kind)
        self.st["fl"] = V("flags", [a, bv], 32 if kind == "f32" else 64, "fl", "fcmp", self.k)

    def _vector_now(self, reg):
        """True when the register holds a computed 128-bit value in this block (not a scalar, not unknown)"""
        v = self.st.get(reg)
        return v is not None and v.t == "v" and v.op in ("vop", "vlo", "vss", "load", "movd")

    def _masked(self, x, intrin, op, kind):
        """xorps / andps with a sign / magnitude mask: the negation / absolute value of the scalar in the low
        element; when all elements are masked the node remembers the whole-register operation, so a reader of
        all 128 bits gets _mm_xor_ps / _mm_and_ps of the value before"""
        d, s = x.ops
        m = self._mask(s)
        w = 32 if kind == "f32" else 64
        prev = self.st.get(d.reg)
        if prev is None:
            prev = self.get(d.reg)
        clean = d.reg in self.xclean
        n = V(op, [self.rx(d.reg, kind)], w, "f", None, self.k)
        whole = m[w // 8:] != b"\0" * (16 - w // 8)
        if whole:
            n.up = ["mask", prev, intrin, m, s.target if s.k == "m" else self.st[s.reg].x[1]]
        elif not clean:
            n.up = self._up(d.reg)
        self.wx(d.reg, n)
        if clean and not whole:
            self.xclean.add(d.reg)

    def i_xorps(self, x):
        d, s = x.ops
        if s.k == "r" and s.reg == d.reg:
            z = V("fconst", (), 128, "v", (b"\0" * 16, None), self.k)
            self.wx(d.reg, z)
            return
        m = self._mask(s)
        if m is not None and not self._vector_now(d.reg) and x.mn != "pxor":
            if m == struct.pack("<4I", *([0x80000000] * 4)) or m[:4] == struct.pack("<I", 0x80000000) and \
                    m[4:] == b"\0" * 12:
                return self._masked(x, "_mm_xor_ps", "fneg", "f32")
            if m == struct.pack("<2Q", *([0x8000000000000000] * 2)) or m[:8] == struct.pack("<Q", 0x8000000000000000) \
                    and m[8:] == b"\0" * 8:
                return self._masked(x, "_mm_xor_ps", "fneg", "f64")
        self.i_vbin(x)

    def i_andps(self, x):
        d, s = x.ops
        m = self._mask(s)
        if m is not None and not self._vector_now(d.reg):
            if m == struct.pack("<4I", *([0x7fffffff] * 4)):
                return self._masked(x, "_mm_and_ps", "fabs", "f32")
            if m == struct.pack("<2Q", *([0x7fffffffffffffff] * 2)):
                return self._masked(x, "_mm_and_ps", "fabs", "f64")
        self.i_vbin(x)

    def _mask(self, s):
        if s.k == "m" and s.base == "rip" and self.in_rdata(s.target):
            return self.fn.im.read(s.target, 16)
        if s.k == "r":
            v = self.st.get(s.reg)
            if v is not None and v.op == "fconst" and v.w == 128 and v.x[1] is not None:
                return v.x[0]
        return None

    # ------------------------------------------------------------------ SSE packed
    def rv(self, reg):
        """an xmm register as a 128-bit operand (a scalar is wrapped later, when all values are resolved)"""
        v = self.get(reg)
        if v.t == "f" and reg in self.xclean:
            return V("vss", [v], 128, "v", None, self.k)
        return v

    def vsrc(self, o):
        if o.k == "r":
            return self.rv(o.reg)
        a = self.ea(o)
        if isinstance(a, tuple):
            return self.get(("s", a[1]))
        if a.op == "ga" and self.in_rdata(a.x):
            return V("fconst", (), 128, "v", (self.fn.im.read(a.x, 16), a.x), self.k)
        return V("load", [a], 128, "v", "movaps", self.k)

    def i_vbin(self, x):
        d, s = x.ops
        name, dom = VBIN[x.mn]
        self.wx(d.reg, V("vop", [self.rv(d.reg), self.vsrc(s)], 128, "v", (name, None, "vv", dom, dom), self.k))

    def i_vun(self, x):
        d, s = x.ops
        name, din, dout = VUN[x.mn]
        self.wx(d.reg, V("vop", [self.vsrc(s)], 128, "v", (name, None, "v", din, dout), self.k))

    def i_shufps(self, x):
        d, s, i = x.ops
        a = self.rv(d.reg)
        b = a if s.k == "r" and s.reg == d.reg else self.vsrc(s)
        self.wx(d.reg, V("vop", [a, b], 128, "v", ("_mm_shuffle_ps", i.val & 0xff, "vv", "f", "f"), self.k))

    def i_pshuf(self, x):
        d, s, i = x.ops
        name = {"pshufd": "_mm_shuffle_epi32", "pshuflw": "_mm_shufflelo_epi16", "pshufhw": "_mm_shufflehi_epi16"}[x.mn]
        self.wx(d.reg, V("vop", [self.vsrc(s)], 128, "v", (name, i.val & 0xff, "v", "i", "i"), self.k))

    def i_vshift(self, x):
        d, s = x.ops
        base, imm, cnt = VSHIFT[x.mn]
        if s.k == "i":
            self.wx(d.reg, V("vop", [self.rv(d.reg)], 128, "v", (imm, s.val & 0xff, "v", "i", "i"), self.k))
        elif cnt is None:
            raise Unsupported(x.mn)
        else:
            self.wx(d.reg, V("vop", [self.rv(d.reg), self.vsrc(s)], 128, "v", (cnt, None, "vv", "i", "i"), self.k))

    def i_pinsrw(self, x):
        d, s, i = x.ops
        v = self.rg(s.reg, 32) if s.k == "r" else zext(self.load(s), 32, self.k)
        self.wx(d.reg, V("vop", [self.rv(d.reg), v], 128, "v", ("_mm_insert_epi16", i.val & 7, "vi", "i", "i"),
                         self.k))

    def i_pextrw(self, x):
        d, s, i = x.ops
        n = V("vint", [self.rv(s.reg)], 32, "i", ("_mm_extract_epi16", i.val & 7, "i"), self.k)
        self.wg(d.reg, 32, n)

    def i_movmsk(self, x):
        d, s = x.ops
        name, dom = {"movmskps": ("_mm_movemask_ps", "f"), "movmskpd": ("_mm_movemask_pd", "d"),
                     "pmovmskb": ("_mm_movemask_epi8", "i")}[x.mn]
        self.wg(d.reg, 32, V("vint", [self.rv(s.reg)], 32, "i", (name, None, dom), self.k))

    def i_prefetch(self, x):
        hint = {"prefetchnta": "_MM_HINT_NTA", "prefetcht0": "_MM_HINT_T0", "prefetcht1": "_MM_HINT_T1",
                "prefetcht2": "_MM_HINT_T2"}[x.mn]
        o = x.ops[0]
        a = self.ea(o)
        if isinstance(a, tuple):
            raise Unsupported("prefetch of a stack slot")
        self.effect(V("intrin", [a], 0, "i", "_mm_prefetch|" + hint, self.k, True))

    def i_repstr(self, x):
        """rep stos / rep movs: the __stos* / __movs* intrinsics (count in rcx, destination rdi, source rsi)"""
        mn = x.mn.split()[-1]
        n = {"b": 8, "w": 16, "d": 32, "q": 64}[mn[-1]]
        if not x.text.startswith("rep ") or mn[:-1] not in ("stos", "movs"):
            raise Unsupported(x.text.strip())
        dst, cnt = self.rg("rdi", 64), self.rg("rcx", 64)
        size = const(n // 8, 64, self.k)
        if mn[:-1] == "stos":
            val = self.rg("rax", n)
            self.effect(V("repstr", [dst, val, cnt], 0, "i", ("__stos" + mn[-1], n), self.k, True))
        else:
            src = self.rg("rsi", 64)
            self.effect(V("repstr", [dst, src, cnt], 0, "i", ("__movs" + mn[-1], n), self.k, True))
            self.wg("rsi", 64, V("add", [src, V("mul", [cnt, size], 64, "i", None, self.k)], 64, "i", None, self.k))
        self.wg("rdi", 64, V("add", [dst, V("mul", [cnt, size], 64, "i", None, self.k)], 64, "i", None, self.k))
        self.wg("rcx", 64, const(0, 64, self.k))

    def i_cvt(self, x):
        d, s = x.ops
        mn = x.mn
        k = self.k
        if mn in ("cvtsi2ss", "cvtsi2sd"):
            v = self.val(s)
            self.wxs(d.reg, V("i2f", [v], 32 if mn == "cvtsi2ss" else 64, "f", "s", k))
        elif mn in ("cvttss2si", "cvttsd2si", "cvtss2si", "cvtsd2si"):
            kind = "f32" if "ss" in mn else "f64"
            sv = self.rx(s.reg, kind) if s.k == "r" else self.load(s, kind)
            self.wg(d.reg, d.w, V("f2i", [sv], d.w, "i", "t" if mn.startswith("cvtt") else "r", k))
        elif mn in ("cvtss2sd", "cvtps2pd"):
            sv = self.rx(s.reg, "f32") if s.k == "r" else self.load(s, "f32")
            self.wx(d.reg, V("f2f", [sv], 64, "f", mn, k))
        elif mn in ("cvtsd2ss", "cvtpd2ps"):
            sv = self.rx(s.reg, "f64") if s.k == "r" else self.load(s, "f64")
            self.wx(d.reg, V("f2f", [sv], 32, "f", mn, k))
        elif mn == "cvtdq2ps":
            sv = self.get(s.reg) if s.k == "r" else None
            if sv is not None and sv.op == "movd":
                self.wx(d.reg, V("i2f", [sv.a[0]], 32, "f", "s", k))
            else:
                self.i_vun(x)
        elif mn == "cvtdq2pd":
            sv = self.get(s.reg) if s.k == "r" else None
            if sv is not None and sv.op == "movd":
                self.wx(d.reg, V("i2f", [sv.a[0]], 64, "f", "s", k))
            else:
                raise Unsupported("cvtdq2pd (packed)")
        else:
            raise Unsupported(mn)

    def i_movd(self, x):
        d, s = x.ops
        w = 64 if x.mn == "movq" else 32
        if d.k == "r" and d.reg.startswith("xmm"):
            if s.k == "r" and s.reg.startswith("xmm"):
                self.wx(d.reg, self.get(s.reg))
                return
            v = self.val(s) if s.k == "r" else self.load(s)
            self.wx(d.reg, V("movd", [v], 128, "v", w, self.k))
        elif s.k == "r" and s.reg.startswith("xmm"):
            v = V("fbits", [self.get(s.reg)], w, "i", "movd", self.k)
            if d.k == "r":
                self.wg(d.reg, w, v)
            else:
                a = self.ea(d)
                if isinstance(a, tuple):
                    self.st[("s", a[1])] = v
                    self.wr[("s", a[1])] = self.k
                else:
                    self.effect(V("store", [a, v], w, "i", "i", self.k, True))
        else:
            raise Unsupported(x.mn)


def _imm1():
    o = rcfn.Op("i")
    o.val, o.w = 1, 8
    return o


def trunc(v, w, ins=None):
    if v.w == w and v.t == "i":
        return v
    if v.op in ("zext", "sext") and v.a[0].w >= w:
        return trunc(v.a[0], w, ins)
    if v.op == "const" and v.t == "i":
        c = const(v.x, w, v.ins)
        c.blk = v.blk
        return c
    if v.op == "trunc":
        return trunc(v.a[0], w, ins)
    return V("trunc", [v], w, "i", None, ins if ins is not None else v.ins)


def zext(v, w, ins=None, imp=False):
    """imp: the implicit zero extension of a 32-bit register write read at 64 bits (no instruction)"""
    if v.w == w:
        return v
    if v.op == "const" and v.t == "i":
        return const(v.x, w, v.ins)
    if v.op == "zext":
        if imp and v.x != "imp":
            # the 64-bit read of a register a movzx wrote: the 32-bit value keeps its identity (every use reads
            # the same variable; collapsed into a fresh 64-bit extension of the narrow load, each read became a
            # variable of its own), and the upper half costs no instruction
            return V("zext", [v], w, "i", "imp", ins if ins is not None else v.ins)
        return zext(v.a[0], w, ins, imp and v.x == "imp")
    return V("zext", [v], w, "i", "imp" if imp else None, ins if ins is not None else v.ins)


def sext(v, w, ins=None):
    if v.w == w:
        return v
    if v.op == "const" and v.t == "i":
        return const(sval(v), w, v.ins)
    if v.op == "sext":
        return sext(v.a[0], w, ins)
    return V("sext", [v], w, "i", None, ins if ins is not None else v.ins)


_H = {
    "nop": Sem.i_nop, "mov": Sem.i_mov, "movabs": Sem.i_mov, "movzx": Sem.i_movzx, "movsx": Sem.i_movsx,
    "movsxd": Sem.i_movsx, "cdqe": Sem.i_cdqe, "cwde": Sem.i_cwde, "cdq": Sem.i_cdq, "cqo": Sem.i_cqo,
    "lea": Sem.i_lea, "add": Sem.i_add, "sub": Sem.i_sub, "and": Sem.i_and, "or": Sem.i_or, "xor": Sem.i_xor,
    "shl": Sem.i_shl, "sal": Sem.i_shl, "shr": Sem.i_shr, "sar": Sem.i_sar, "rol": Sem.i_rol, "ror": Sem.i_ror,
    "imul": Sem.i_imul, "mul": Sem.i_mul, "idiv": Sem.i_idiv, "div": Sem.i_div, "inc": Sem.i_inc, "dec": Sem.i_dec,
    "neg": Sem.i_neg, "not": Sem.i_not, "cmp": Sem.i_cmp, "test": Sem.i_test, "bt": Sem.i_bt, "btr": Sem.i_btr,
    "bts": Sem.i_bts, "btc": Sem.i_btc, "sbb": Sem.i_sbb, "push": Sem.i_push, "pop": Sem.i_pop,
    "xchg": Sem.i_xchg, "xadd": Sem.i_xadd, "cmpxchg": Sem.i_cmpxchg, "mfence": Sem.i_intrin0,
    "pause": Sem.i_intrin0, "lfence": Sem.i_intrin0, "sfence": Sem.i_intrin0, "prefetchw": Sem.i_prefetchw,
    "rdtsc": Sem.i_rdtsc, "jmp": Sem.i_jmp, "call": Sem.i_call, "ret": Sem.i_ret, "int3": Sem.i_stop,
    "ud2": Sem.i_stop,
    "movss": Sem.i_movss, "movsd": Sem.i_movss, "movaps": Sem.i_movaps, "movups": Sem.i_movaps,
    "movdqa": Sem.i_movaps, "movdqu": Sem.i_movaps, "movapd": Sem.i_movaps, "movupd": Sem.i_movaps,
    "addss": Sem.i_fadd, "addsd": Sem.i_fadd, "subss": Sem.i_fsub, "subsd": Sem.i_fsub, "mulss": Sem.i_fmul,
    "mulsd": Sem.i_fmul, "divss": Sem.i_fdiv, "divsd": Sem.i_fdiv, "minss": Sem.i_fmin, "minsd": Sem.i_fmin,
    "maxss": Sem.i_fmax, "maxsd": Sem.i_fmax, "sqrtss": Sem.i_fsqrt, "sqrtsd": Sem.i_fsqrt,
    "comiss": Sem.i_comiss, "ucomiss": Sem.i_comiss, "comisd": Sem.i_comiss, "ucomisd": Sem.i_comiss,
    "xorps": Sem.i_xorps, "xorpd": Sem.i_xorps, "pxor": Sem.i_xorps, "andps": Sem.i_andps, "andpd": Sem.i_andps,
    "cvtsi2ss": Sem.i_cvt, "cvtsi2sd": Sem.i_cvt, "cvttss2si": Sem.i_cvt, "cvttsd2si": Sem.i_cvt,
    "cvtss2si": Sem.i_cvt, "cvtsd2si": Sem.i_cvt, "cvtss2sd": Sem.i_cvt, "cvtps2pd": Sem.i_cvt,
    "cvtsd2ss": Sem.i_cvt, "cvtpd2ps": Sem.i_cvt, "cvtdq2ps": Sem.i_cvt, "cvtdq2pd": Sem.i_cvt,
    "movd": Sem.i_movd, "movq": Sem.i_movd,
    "shufps": Sem.i_shufps, "pshufd": Sem.i_pshuf, "pshuflw": Sem.i_pshuf, "pshufhw": Sem.i_pshuf,
    "pinsrw": Sem.i_pinsrw, "pextrw": Sem.i_pextrw, "movmskps": Sem.i_movmsk, "movmskpd": Sem.i_movmsk,
    "pmovmskb": Sem.i_movmsk, "prefetchnta": Sem.i_prefetch, "prefetcht0": Sem.i_prefetch,
    "prefetcht1": Sem.i_prefetch, "prefetcht2": Sem.i_prefetch,
    "rep stosb": Sem.i_repstr, "rep stosw": Sem.i_repstr, "rep stosd": Sem.i_repstr, "rep stosq": Sem.i_repstr,
    "rep movsb": Sem.i_repstr, "rep movsw": Sem.i_repstr, "rep movsd": Sem.i_repstr, "rep movsq": Sem.i_repstr,
}

# packed operations `d = op(d, s)`: intrinsic, domain (f: __m128, i: __m128i, d: __m128d)
VBIN = {
    "addps": ("_mm_add_ps", "f"), "subps": ("_mm_sub_ps", "f"), "mulps": ("_mm_mul_ps", "f"),
    "divps": ("_mm_div_ps", "f"), "minps": ("_mm_min_ps", "f"), "maxps": ("_mm_max_ps", "f"),
    "andps": ("_mm_and_ps", "f"), "andnps": ("_mm_andnot_ps", "f"), "orps": ("_mm_or_ps", "f"),
    "xorps": ("_mm_xor_ps", "f"), "unpcklps": ("_mm_unpacklo_ps", "f"), "unpckhps": ("_mm_unpackhi_ps", "f"),
    "movlhps": ("_mm_movelh_ps", "f"), "movhlps": ("_mm_movehl_ps", "f"),
    "cmpeqps": ("_mm_cmpeq_ps", "f"), "cmpltps": ("_mm_cmplt_ps", "f"), "cmpleps": ("_mm_cmple_ps", "f"),
    "cmpunordps": ("_mm_cmpunord_ps", "f"), "cmpneqps": ("_mm_cmpneq_ps", "f"), "cmpnltps": ("_mm_cmpnlt_ps", "f"),
    "cmpnleps": ("_mm_cmpnle_ps", "f"), "cmpordps": ("_mm_cmpord_ps", "f"),
    "cmpeqss": ("_mm_cmpeq_ss", "f"), "cmpltss": ("_mm_cmplt_ss", "f"), "cmpless": ("_mm_cmple_ss", "f"),
    "cmpunordss": ("_mm_cmpunord_ss", "f"), "cmpneqss": ("_mm_cmpneq_ss", "f"), "cmpnltss": ("_mm_cmpnlt_ss", "f"),
    "cmpnless": ("_mm_cmpnle_ss", "f"), "cmpordss": ("_mm_cmpord_ss", "f"),
    "rsqrtss": ("_mm_rsqrt_ss", "f"), "rcpss": ("_mm_rcp_ss", "f"),
    "addpd": ("_mm_add_pd", "d"), "subpd": ("_mm_sub_pd", "d"), "mulpd": ("_mm_mul_pd", "d"),
    "divpd": ("_mm_div_pd", "d"), "andpd": ("_mm_and_pd", "d"), "andnpd": ("_mm_andnot_pd", "d"),
    "orpd": ("_mm_or_pd", "d"), "xorpd": ("_mm_xor_pd", "d"), "unpcklpd": ("_mm_unpacklo_pd", "d"),
    "unpckhpd": ("_mm_unpackhi_pd", "d"),
    "pand": ("_mm_and_si128", "i"), "pandn": ("_mm_andnot_si128", "i"), "por": ("_mm_or_si128", "i"),
    "pxor": ("_mm_xor_si128", "i"),
    "paddb": ("_mm_add_epi8", "i"), "paddw": ("_mm_add_epi16", "i"), "paddd": ("_mm_add_epi32", "i"),
    "paddq": ("_mm_add_epi64", "i"), "psubb": ("_mm_sub_epi8", "i"), "psubw": ("_mm_sub_epi16", "i"),
    "psubd": ("_mm_sub_epi32", "i"), "psubq": ("_mm_sub_epi64", "i"),
    "pcmpeqb": ("_mm_cmpeq_epi8", "i"), "pcmpeqw": ("_mm_cmpeq_epi16", "i"), "pcmpeqd": ("_mm_cmpeq_epi32", "i"),
    "pcmpgtb": ("_mm_cmpgt_epi8", "i"), "pcmpgtw": ("_mm_cmpgt_epi16", "i"), "pcmpgtd": ("_mm_cmpgt_epi32", "i"),
    "punpcklbw": ("_mm_unpacklo_epi8", "i"), "punpcklwd": ("_mm_unpacklo_epi16", "i"),
    "punpckldq": ("_mm_unpacklo_epi32", "i"), "punpcklqdq": ("_mm_unpacklo_epi64", "i"),
    "punpckhbw": ("_mm_unpackhi_epi8", "i"), "punpckhwd": ("_mm_unpackhi_epi16", "i"),
    "punpckhdq": ("_mm_unpackhi_epi32", "i"), "punpckhqdq": ("_mm_unpackhi_epi64", "i"),
    "packssdw": ("_mm_packs_epi32", "i"), "packsswb": ("_mm_packs_epi16", "i"), "packuswb": ("_mm_packus_epi16", "i"),
    "pmullw": ("_mm_mullo_epi16", "i"), "pmulhw": ("_mm_mulhi_epi16", "i"), "pmuludq": ("_mm_mul_epu32", "i"),
    "pmaddwd": ("_mm_madd_epi16", "i"), "pminsw": ("_mm_min_epi16", "i"), "pmaxsw": ("_mm_max_epi16", "i"),
    "pminub": ("_mm_min_epu8", "i"), "pmaxub": ("_mm_max_epu8", "i"),
}
# packed operations `d = op(s)`: intrinsic, operand domain, result domain
VUN = {
    "sqrtps": ("_mm_sqrt_ps", "f", "f"), "rsqrtps": ("_mm_rsqrt_ps", "f", "f"), "rcpps": ("_mm_rcp_ps", "f", "f"),
    "cvtdq2ps": ("_mm_cvtepi32_ps", "i", "f"), "cvttps2dq": ("_mm_cvttps_epi32", "f", "i"),
    "cvtps2dq": ("_mm_cvtps_epi32", "f", "i"), "sqrtpd": ("_mm_sqrt_pd", "d", "d"),
}
# shifts: (operation, intrinsic with an immediate count, intrinsic with the count in an xmm register)
VSHIFT = {
    "pslld": (None, "_mm_slli_epi32", "_mm_sll_epi32"), "psrld": (None, "_mm_srli_epi32", "_mm_srl_epi32"),
    "psrad": (None, "_mm_srai_epi32", "_mm_sra_epi32"), "psllw": (None, "_mm_slli_epi16", "_mm_sll_epi16"),
    "psrlw": (None, "_mm_srli_epi16", "_mm_srl_epi16"), "psraw": (None, "_mm_srai_epi16", "_mm_sra_epi16"),
    "psllq": (None, "_mm_slli_epi64", "_mm_sll_epi64"), "psrlq": (None, "_mm_srli_epi64", "_mm_srl_epi64"),
    "pslldq": (None, "_mm_slli_si128", None), "psrldq": (None, "_mm_srli_si128", None),
}
for _mn in VBIN:
    _H.setdefault(_mn, Sem.i_vbin)
for _mn in VUN:
    _H.setdefault(_mn, Sem.i_vun)
for _mn in VSHIFT:
    _H[_mn] = Sem.i_vshift
