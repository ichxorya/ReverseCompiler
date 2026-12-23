"""The exact comparer: a compiled function (listing + object file of rc/rccl.py) against the game's bytes.

Both sides are decoded from BYTES with capstone, so listing spellings (`ret 0`, `npad n`, a lock prefix on its own
line) cannot count as differences. A row is equal when the instruction bytes are equal outside relocated fields and
every relocated field names the same target:
  - our relocation against FUN_<va> / DAT_<va> (any decoration around it) + addend  ==  the game's target address,
  - our relocation against a constant the compiler put into the object (float / xmm literal, string)  ==  the same
    bytes in the game image at the game's target,
  - a branch inside the function: same mnemonic and the target is the aligned instruction,
  - a jump table inside the function (`mov ecx, [r13 + rax*4 + table]` with the image base in r13, an optional
    byte index table in front of it): both sides refer to their own table, the tables have the same number of
    entries and every entry's target is the aligned instruction. Table bytes are never decoded as instructions.
Rows are counted after aligning both instruction lists (difflib on mnemonic + operands with targets blanked): an
aligned pair that fails the exact test is 1 row, an unaligned run is max(game rows, our rows). A function matches at
0 rows (which implies the same instruction count).
"""
import rcpath  # noqa: E402
import difflib
import re
import struct
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import capstone  # noqa: E402
from capstone import x86 as X  # noqa: E402
import rccoff  # noqa: E402
import rcpe  # noqa: E402

MD = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
MD.detail = True
IMAGE_BASE = 0x140000000
_RIP = re.compile(r"\[rip(?: [+-] 0x[0-9a-f]+| [+-] \d+)?\]")
_DISP = re.compile(r"\[([^\]]*?)(?: [+-] (?:0x[0-9a-f]+|\d+))?\]")
_LITERAL = ("??_C@", "__real@", "__xmm@", "$SG")           # constants the compiler writes into the object
_ADDR = re.compile(r"(?:FUN|DAT|LAB|PTR|VT|STR|thunk)_([0-9a-fA-F]{8,})")


class IL(list):
    """an instruction list with the jump tables that lie inside the function: tables = {table address: (kind,
    entries)}; kind "d": 32-bit entries, each the address of its target instruction (in the address space of the
    list's instructions); kind "b": byte entries (indexes into a "d" table)"""
    tables = None


class GI:
    """one instruction of either side"""
    __slots__ = ("addr", "raw", "mn", "ops", "key", "kind", "target", "relocs", "text", "line", "src")

    def __repr__(self):
        return "%x %s %s" % (self.addr, self.mn, self.ops)


def _mk(i, lo, hi):
    g = GI()
    g.addr, g.raw, g.mn, g.ops = i.address, bytes(i.bytes), i.mnemonic, i.op_str
    g.kind, g.target, g.relocs, g.text, g.line, g.src = None, None, [], None, None, None
    key = "%s %s" % (i.mnemonic, _RIP.sub("[rip]", i.op_str))
    if i.group(capstone.CS_GRP_JUMP) or i.group(capstone.CS_GRP_CALL):
        o = i.operands[0] if i.operands else None
        if o is not None and o.type == X.X86_OP_IMM:
            g.target = o.imm & 0xffffffffffffffff
            inside = lo <= g.target < hi
            g.kind = "jin" if inside and not i.group(capstone.CS_GRP_CALL) else "ext"
            key = "%s %s" % (i.mnemonic, "L" if g.kind == "jin" else "T")
    if g.kind is None:
        for o in i.operands:
            if o.type == X.X86_OP_MEM and o.mem.base == X.X86_REG_RIP:
                g.kind = "rip"
                g.target = (i.address + i.size + o.mem.disp) & 0xffffffffffffffff
    g.key = key
    return g


def _table_ref(i, lo, hi, base):
    """(table address, kind) when instruction i reads a jump table that lies inside [lo, hi): a memory operand
    `[R + I*4 + D]` (32-bit entries) or `[R + I + D]` (byte entries) whose displacement, taken relative to
    `base`, points behind the instruction into the function"""
    for o in i.operands:
        if o.type != X.X86_OP_MEM or o.mem.index == 0 or o.mem.base in (0, X.X86_REG_RIP) or o.mem.disp <= 0:
            continue
        t = base + o.mem.disp
        if not (i.address < t < hi and lo <= t):
            continue
        if o.mem.scale == 4 and o.size == 4:
            return t, "d"
        if o.mem.scale == 1 and o.size == 1:
            return t, "b"
    return None


def _tabkey(i):
    return "%s %s" % (i.mnemonic, _DISP.sub(lambda m: "[%s + TAB]" % m.group(1), i.op_str, 1))


def game(va, size):
    """the game's instructions of [va, va+size): linear decode up to the first jump table inside the function;
    the tables are kept as lists of entries (IL.tables), not decoded"""
    code = rcpe.image().read(va, size)
    out = IL()
    starts = {}
    end = va + size
    for i in MD.disasm(code, va):
        if i.address >= end:
            break
        g = _mk(i, va, va + size)
        t = _table_ref(i, va, va + size, IMAGE_BASE)
        if t is not None:
            starts[t[0]] = t[1]
            end = min(end, t[0])
            g.kind, g.target, g.key = "tab", t[0], _tabkey(i)
        out.append(g)
    tabs = {}
    order = sorted(starts)
    nmax = 0
    for n, t in enumerate(order):                            # 32-bit tables first: they bound the byte tables
        lim = order[n + 1] if n + 1 < len(order) else va + size
        if starts[t] != "d":
            continue
        ent = []
        for k in range(t, lim - 3, 4):
            tgt = IMAGE_BASE + struct.unpack_from("<I", code, k - va)[0]
            if not va <= tgt < end:
                break
            ent.append(tgt)
        tabs[t] = ("d", ent)
        nmax = max(nmax, len(ent))
    for n, t in enumerate(order):
        lim = order[n + 1] if n + 1 < len(order) else va + size
        if starts[t] != "b":
            continue
        ent = list(code[t - va:lim - va])
        while ent and ent[-1] >= nmax:                       # padding behind the last table
            ent.pop()
        tabs[t] = ("b", ent)
    out.tables = tabs
    return out


def ours(fn, obj, name, va=0):
    """our instructions: fn = rccl listing entry ({"ins": [...]}), obj = rccoff.Obj, name = decorated name.
    Each relocation is attached to its instruction as (field offset, size, type, symbol, addend)."""
    loc = obj.func(name) if obj is not None else None
    rel = {}
    if loc:
        sec, base = loc
        for rva, sidx, rtyp in sec.relocs:
            rel[rva - base] = (obj.syms.get(sidx), rtyp)
    out = IL()
    out.tables = {}
    starts = {}
    ins = [x for x in fn["ins"] if not re.match(r"^(DD|DQ|DB|DW)\b", x.text or "")]
    total = (ins[-1].off + len(ins[-1].raw)) if ins else 0
    for x in ins:
        off = x.off
        for i in MD.disasm(x.raw, va + off):
            g = _mk(i, va, va + total)
            g.text, g.line = x.text, x.line
            for k in range(i.size):
                if off + k in rel:
                    sym, rtyp = rel[off + k]
                    sz = 8 if rtyp == 1 else 4
                    add = int.from_bytes(g.raw[k:k + sz], "little", signed=True)
                    g.relocs.append((k, sz, rtyp, sym, add))
            if g.relocs and g.kind == "jin":                 # a relocated branch is never inside
                g.kind = "ext"
                g.key = "%s T" % g.mn
            for k, sz, rtyp, sym, add in g.relocs:
                # an image-relative reference to a label of this function behind its code: a jump table
                if rtyp == 3 and sym is not None and loc and sym.sec == sec.index and \
                        sym.value + add - base >= total:
                    kind = None
                    for o in i.operands:
                        if o.type == X.X86_OP_MEM and o.mem.index != 0:
                            kind = "d" if (o.mem.scale, o.size) == (4, 4) else "b" if (o.mem.scale, o.size) == (1, 1) \
                                else None
                    if kind:
                        g.kind, g.target, g.key = "tab", va + sym.value + add - base, _tabkey(i)
                        starts[g.target] = kind
            if any(r[2] == 11 for r in g.relocs):
                # SECREL (a TLS offset): the game holds the resolved constant, so align on the resolved text
                raw = bytearray(g.raw)
                for k, sz, rtyp, sym, add in g.relocs:
                    a = _sym_addr(sym) if rtyp == 11 and sym is not None else None
                    base = rcpe.image().section_start(a) if a is not None else None
                    if base is not None:
                        raw[k:k + sz] = ((a + add - base) & ((1 << (8 * sz)) - 1)).to_bytes(sz, "little")
                for i2 in MD.disasm(bytes(raw), g.addr):
                    g.key = "%s %s" % (i2.mnemonic, _RIP.sub("[rip]", i2.op_str))
                    break
            out.append(g)
            off += i.size
    if starts:
        srel = {rva: sidx for rva, sidx, rtyp in sec.relocs if rtyp == 3}
        order = sorted(starts)
        for n, t in enumerate(order):
            o0 = t - va + base                               # section offset of the table
            lim = (order[n + 1] - va + base) if n + 1 < len(order) else len(sec.data)
            ent = []
            if starts[t] == "d":
                k = o0
                while k + 4 <= lim and k in srel:
                    s2 = obj.syms.get(srel[k])
                    if s2 is None or s2.sec != sec.index:
                        break
                    ent.append(va + s2.value + struct.unpack_from("<i", sec.data, k)[0] - base)
                    k += 4
            else:
                ent = list(sec.data[o0:lim])
            out.tables[t] = (starts[t], ent)
    return out


_KIT = None


def kit_symbols():
    """the kit's shared symbols: decorated name -> game address (real-named functions, statics, import slots,
    _tls_index).  A draft written with the kit headers refers to those by name, not as FUN_/DAT_."""
    global _KIT
    if rcpe.EXT is not None:
        return rcpe.EXT.symbols
    if _KIT is None:
        import json
        p = rcpath.ROOT / "local" / "f4check" / "f4decomp_symbols.json"
        try:
            _KIT = {k: int(v, 16) for k, v in json.load(open(p, encoding="utf-8"))["symbols"].items()}
        except (OSError, ValueError, KeyError):
            _KIT = {}
    return _KIT


_ROLE = {"1": re.compile(r"_D([0-9a-f]{8,})"), "3": re.compile(r"_X([0-9a-f]{8,})")}


def _sym_addr(sym):
    if sym.name[:2] == "??" and sym.name[2:3] in _ROLE:      # a class of rcobj: .._FUN_<constructor>_D<destructor>_X<delete>
        m = _ROLE[sym.name[2]].search(sym.name.split("@", 1)[0])
        if m:
            return int(m.group(1), 16)
    m = _ADDR.search(sym.name)
    if m:
        return int(m.group(1), 16)
    if sym.name == "__ImageBase":
        return IMAGE_BASE
    return kit_symbols().get(sym.name)


def _game_target(g, k, sz, rtyp):
    v = int.from_bytes(g.raw[k:k + sz], "little", signed=True)
    if rtyp == 1:                                            # ADDR64
        return v & 0xffffffffffffffff
    if rtyp == 2:                                            # ADDR32
        return v & 0xffffffff
    if rtyp == 3:                                            # ADDR32NB
        return IMAGE_BASE + (v & 0xffffffff)
    if 4 <= rtyp <= 9:                                       # REL32 .. REL32_5: relative to the instruction end
        return (g.addr + len(g.raw) + v) & 0xffffffffffffffff
    return None


def _pair(g, o, obj, gva, ova):
    """exact test of one aligned pair, branches inside the function excepted (done by the caller)"""
    if not o.relocs:
        return g.raw == o.raw
    if len(g.raw) != len(o.raw):
        return False
    mask = bytearray(len(g.raw))
    for k, sz, rtyp, sym, add in o.relocs:
        for j in range(k, k + sz):
            mask[j] = 1
        gt = _game_target(g, k, sz, rtyp)
        if rtyp == 11 and sym is not None:                   # SECREL: offset inside the symbol's section (TLS)
            a = _sym_addr(sym)
            base = rcpe.image().section_start(a) if a is not None else None
            if base is None or int.from_bytes(g.raw[k:k + sz], "little") != a + add - base:
                return False
            continue
        if gt is None or sym is None:
            return False
        a = _sym_addr(sym)
        if a is not None:
            if gt == a + add:                                # our addend sits in the field (0 or an offset)
                continue
            if not sym.name.startswith(_LITERAL):
                return False
            # a literal the kit knows by one address: the game may hold the same bytes at another, so by value
        data = obj.data_of(sym) if obj is not None else None
        if data is None:
            return False
        sec = obj.secs[sym.sec - 1]
        if sec.flags & 0x20:                                 # code in our object: the function itself or a label
            if gt - gva != sym.value + add - 0 and gt - gva != (sym.value + add):
                return False
            continue
        data = data[add:] if add > 0 else data
        if sym.name.startswith("??_C@") or sym.name.startswith("$SG"):
            # a string literal: compare through its terminator (wide strings: the whole section)
            n = len(data)
        else:
            n = len(data)
        n = min(n, 256)
        try:
            gb = rcpe.image().read(gt, n)
        except ValueError:
            return False
        if gb != data[:n]:
            return False
    return all(m or a == b for m, a, b in zip(mask, g.raw, o.raw))


def compare(G, O, obj=None):
    """-> {"rows", "ng", "no", "diff": [(tag, [game rows], [our rows])]} for the game's and our instruction lists"""
    a = [g.key for g in G]
    b = [o.key for o in O]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    ops = sm.get_opcodes()
    gmap = {}
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            for k in range(i2 - i1):
                gmap[i1 + k] = j1 + k
    gidx = {g.addr: n for n, g in enumerate(G)}
    oidx = {o.addr: n for n, o in enumerate(O)}
    gva = G[0].addr if G else 0
    ova = O[0].addr if O else 0
    rows, diff = 0, []
    gaddr = set()                                  # game addresses at the differing rows (for guided searches)
    for tag, i1, i2, j1, j2 in ops:
        if tag != "equal":
            rows += max(i2 - i1, j2 - j1)
            diff.append((tag, G[i1:i2], O[j1:j2]))
            for g in G[i1:i2] or G[max(0, i1 - 1):i1 + 1]:
                gaddr.add(g.addr)
            continue
        for k in range(i2 - i1):
            g, o = G[i1 + k], O[j1 + k]
            if g.kind == "jin" and o.kind == "jin":
                ti, tj = gidx.get(g.target), oidx.get(o.target)
                ok = g.mn == o.mn and ti is not None and tj is not None and gmap.get(ti) == tj
                # a target after an unaligned run that ends where ours ends is the same place too
                if not ok and g.mn == o.mn and ti is not None and tj is not None:
                    ok = _same_place(ops, ti, tj)
            elif g.kind == "tab" or o.kind == "tab":
                ok = g.kind == o.kind and _tab_pair(g, o, getattr(G, "tables", None) or {},
                                                    getattr(O, "tables", None) or {}, gidx, oidx, gmap, ops)
            else:
                ok = _pair(g, o, obj, gva, ova)
            if not ok:
                rows += 1
                diff.append(("target", [g], [o]))
                gaddr.add(g.addr)
    return {"rows": rows, "ng": len(G), "no": len(O), "diff": diff, "gaddr": sorted(gaddr)}


def _tab_pair(g, o, gt, ot, gidx, oidx, gmap, ops):
    """a pair of instructions that read a jump table inside their function: the same bytes outside the table's
    displacement, and tables of the same kind and length whose entries lead to aligned instructions"""
    if len(g.raw) != len(o.raw):
        return False
    field = [k for k, sz, rtyp, sym, add in o.relocs if rtyp == 3]
    if len(field) != 1:
        return False
    k = field[0]
    if g.raw[:k] != o.raw[:k] or g.raw[k + 4:] != o.raw[k + 4:]:
        return False
    a, b = gt.get(g.target), ot.get(o.target)
    if a is None or b is None or a[0] != b[0] or len(a[1]) != len(b[1]):
        return False
    if a[0] == "b":
        return a[1] == b[1]
    for ga, oa in zip(a[1], b[1]):
        ti, tj = gidx.get(ga), oidx.get(oa)
        if ti is None or tj is None or not (gmap.get(ti) == tj or _same_place(ops, ti, tj)):
            return False
    return True


def _same_place(ops, ti, tj):
    """True when game index ti and our index tj start the same unaligned run (both labels sit before a replaced
    stretch): the branch goes to the same place, the difference is counted in that run"""
    for tag, i1, i2, j1, j2 in ops:
        if tag != "equal" and i1 == ti and j1 == tj:
            return True
    return False


def show(res, limit=60):
    out = []
    for tag, gs, os_ in res["diff"][:limit]:
        n = max(len(gs), len(os_))
        for k in range(n):
            g = gs[k] if k < len(gs) else None
            o = os_[k] if k < len(os_) else None
            out.append("%-7s %-46s | %s" % (tag if k == 0 else "", ("%x %s %s" % (g.addr, g.mn, g.ops))[:46] if g else "",
                                            ("L%s %s" % (o.line, o.text or (o.mn + " " + o.ops))) if o else ""))
    return "\n".join(out)


def side(res, context=3):
    """the aligned listings side by side, differing rows marked, `context` equal rows around them"""
    G, O = res["G"], res["O"]
    a = [g.key for g in G]
    b = [o.key for o in O]
    bad_g = set()
    bad_o = set()
    for tag, gs, os_ in res["diff"]:
        bad_g.update(id(g) for g in gs)
        bad_o.update(id(o) for o in os_)
    rows = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        n = max(i2 - i1, j2 - j1)
        for k in range(n):
            g = G[i1 + k] if i1 + k < i2 else None
            o = O[j1 + k] if j1 + k < j2 else None
            mark = " "
            if tag != "equal":
                mark = "!"
            elif (g is not None and id(g) in bad_g) or (o is not None and id(o) in bad_o):
                mark = "~"
            rows.append((mark, g, o))
    keep = set()
    for n, (m, g, o) in enumerate(rows):
        if m != " ":
            keep.update(range(max(0, n - context), min(len(rows), n + context + 1)))
    out = []
    last = -1
    for n, (m, g, o) in enumerate(rows):
        if n not in keep:
            continue
        if n != last + 1:
            out.append("   ...")
        last = n
        out.append("%s %-48s | %s" % (m, ("%x %s %s" % (g.addr, g.mn, g.ops))[:48] if g else "",
                                      ("L%-3s %s" % (o.line, o.text or (o.mn + " " + o.ops))) if o else ""))
    return "\n".join(out)


def compile_and_compare(src, flags, va, size, name=None, patch=None):
    """compile src, pick the function (name contains FUN_<va> by default), compare with the game.
    -> {"ok", "rows", "ng", "no", "diff", "err", "listing fn"}"""
    import rccl
    r = rccl.compile_text(src, [f for f in flags if f != "/w"] + ["/w"], patch=patch, want_obj=True)
    if r["rc"] or not r.get("obj"):
        return {"ok": False, "err": (r["out"] or "")[-1500:]}
    nm = rccl.pick(r["funcs"], name or ("FUN_%x" % va))
    if not nm:
        return {"ok": False, "err": "function not in the listing"}
    obj = rccoff.Obj(r["obj"])
    G = game(va, size)
    O = ours(r["funcs"][nm], obj, nm, va)
    res = compare(G, O, obj)
    res["ok"] = True
    res["name"] = nm
    res["O"] = O
    res["G"] = G
    return res
