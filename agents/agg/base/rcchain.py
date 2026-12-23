"""rcchain.py - operand order of commutative chains (GlobalOptimize: Factoring / FactCanonSort), recorded from the
running compiler, recomputed with the rule read from the compiler's own code, and turned round.

The optimizer keeps `a + b + c` (and * & | ^ and the SSE and/or forms) as ONE node and sorts its operands by a 32-bit
key, descending, stable. The key of a plain variable comes from its symbol number, the key of an expression from its
operands' keys (docs/compiler/rc_passes.md section 8). Source operand order is therefore erased; what decides is
the numbering of the symbols. This tool

  rcchain.py ADDR [--src FILE] [--flags "..."] check      records every node the compiler hashes while it compiles
                                                           the draft, recomputes each key with the model and reports
                                                           where model and compiler disagree (the model's proof)
  rcchain.py ADDR [--src FILE] [--flags "..."] shift [--max K] [--keep N] [--show M]
                                                           which sorted chains change their operand order when every
                                                           symbol number above N grows by K (K dead locals declared
                                                           first in the function body do exactly that)
  rcchain.py ADDR ... dump [--op 0x53f]                    the recorded chains
ADDR may be `-` with --src (a plain probe file, flags default /O2). Records are cached in runs/chain/.
--lw switches every command from the factoring sort to the expression optimizer's sort (OptFuncExpr ->
OptLeftWeightTree): same key scheme, and it also sorts the operands of commutative INTRINSICS (the SSE and/or/add
forms), which the factoring sort never sees.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from rcpath import ROOT  # noqa: E402

SORTED_OPS = {0x52c, 0x52e, 0x531, 0x532, 0x533, 0x53f, 0x540}
CACHE = ROOT / "runs" / "chain"


# ---------------------------------------------------------------- recording
HOOK = {"fact": "FactCanonSort", "lw": "OptLeftWeightTree"}
MERGE_SORT = 0x1016ede0            # MscMergeSort<Tuple>(ecx = first operand, edx = comparator)
LW_SORT_RET = 0x100ac148           # return address of OptLeftWeightTree's call of it (edi = the sorted node)
FACT_SORT_DONE = 0x100ac61f        # FactCanonSort: its inline merge sort is done (eax = sorted head, ebx = node)
INTRIN_ATTRS = 0x102e7678          # c2.dll Intrin_attrs, 24 bytes an entry; bit 0x800000 of the first dword =
_attrs = {}                        # "operands may be sorted" (read in OptLeftWeightTree)


def intrin_comm(inum):
    """True when OptLeftWeightTree sorts the operands of intrinsic number `inum` (read from the compiler's table)"""
    if inum is None:
        return False
    if inum not in _attrs:
        import rccl
        if "pe" not in _attrs:
            _attrs["pe"] = (rccl.stock()[0] / "c2.dll").read_bytes()
        pe = _attrs["pe"]
        try:
            o = rccl._va2off(pe, INTRIN_ATTRS + inum * 24)
            _attrs[inum] = bool(struct.unpack_from("<I", pe, o)[0] & 0x800000)
        except ValueError:
            _attrs[inum] = False
    return _attrs[inum]


def record(src, flags, timeout=900, mode="fact", flips=None, flip_group=None, want_obj=False):
    """flips: set of enter indexes ("ei") of sorts in group number flip_group (the "#N" of the function's record name;
    the whole per-function work, optimizer included, runs inside ReadFunction, so the name is not known while the
    sorts happen); the comparator's answer is inverted for these sorts (the forced-order oracle of rcflip.py).
    want_obj: also return the object."""
    import rctrace
    import rcil
    t = rctrace.Tracer()
    il = rcil.IL(t)
    recs, fnames = [], {}
    stack, last, gname, seq = {}, {}, {}, [0]
    ecount, pcount, active, flipped = {}, {}, {}, [0]
    mcount, mi_of = {}, {}

    def group():
        st = stack.get(t.tid)
        return st[-1] if st else last.get(t.tid, 0)

    def fname():
        try:
            f = il.func()
        except MemoryError:
            return "?"
        # never cache by the record's address: the compiler reuses the same record for the next function
        # (2026-12-22: the group of MovieImpl::Advance carried the name of an inlinee read earlier)
        try:
            return t.cstr(t.u32(t.u32(f) + 4), 300)
        except Exception:
            return "?%x" % f

    pbase = {}

    def symof(s):
        b = t.mem(s, 0x24)
        d = {"sid": struct.unpack_from("<I", b, 0x20)[0], "cls": b[8]}
        if t.tid not in pbase:                 # physical-register symbols live in one table per compiler thread
            pbase[t.tid] = t.u32(t.tls() + 0x113f4)
        if pbase[t.tid] <= s < pbase[t.tid] + 0x16c * 100:
            d["phys"] = 1
            return d
        dd = struct.unpack_from("<I", b, 0x18)[0]
        if dd:
            try:
                tb = t.mem(dd, 0x28)
                d["defd"] = dd
                d["defkey"] = struct.unpack_from("<I", tb, 0x18)[0]
                d["defb24"] = tb[0x24]
                d["defop"] = struct.unpack_from("<H", tb, 8)[0]
            except MemoryError:
                pass
        return d

    def leaf(p, sub=False):
        b = t.mem(p, 0x40)
        g = lambda o: struct.unpack_from("<I", b, o)[0]
        kind = b[0xc]
        d = {"p": p, "kind": kind, "op": struct.unpack_from("<H", b, 8)[0], "key": g(0x18)}
        if kind in (1, 2, 3):
            s = g(0x24)
            if s:
                try:
                    d.update(symof(s))
                except MemoryError:
                    pass
        elif kind in (5, 6) and not sub:
            d["disp"] = struct.unpack_from("<i", b, 0x38)[0]
            d["msym"] = 1 if g(0x2c) else 0
            for nm, off in (("base", 0x30), ("index", 0x34)):
                q = g(off)
                if q:
                    try:
                        d[nm] = leaf(q, True)
                    except MemoryError:
                        d[nm] = {"p": q, "kind": -1}
            d["scale"] = g(0x1c) >> 10 & 7
        elif kind == 7:
            d["val"] = struct.unpack_from("<q", b, 0x28)[0]
        elif kind == 8:
            d["fb"] = b[0x24:0x34].hex()
        return d

    def chain(node):
        out, p, n = [], t.u32(node + 0x30), 0
        while p and n < 96:
            out.append(p)
            p = t.u32(p + 4)
            n += 1
        return out

    def enter(t_, c):
        g = group()
        ecount[g] = ei = ecount.get(g, 0) + 1
        active.setdefault(t.tid, []).append((g, ei))
        try:
            return (c.ecx, chain(c.ecx), g, ei)
        except MemoryError:
            return (None, None, g, ei)

    def leave(t_, c, saved):
        if not saved:
            return
        node, before, g_, ei = saved
        ac = active.get(t.tid)
        while ac and ac[-1] != (g_, ei):
            ac.pop()
        if ac:
            ac.pop()
        if node is None:
            return
        try:
            b = t.mem(node, 0x28)
            ops = [leaf(p) for p in chain(node)]
        except MemoryError:
            return
        recs.append({"g": g_, "cur": fname(), "node": node,
                     "op": struct.unpack_from("<H", b, 8)[0], "kind": b[0xc],
                     "key": struct.unpack_from("<I", b, 0x18)[0], "b24": b[0x24],
                     "ln": struct.unpack_from("<I", b, 0x20)[0], "before": before, "ops": ops,
                     "ei": ei, "ps": pcount.get(g_, 0)})
        mi = mi_of.pop((g_, ei), None)
        if mi is not None:
            recs[-1]["mi"] = mi                     # index of this node's merge sort among the group's (flip_run)
        if b[0xc] == 0x12:
            try:
                n = t.u16(node + 0x48)
                recs[-1]["inum"] = n
                recs[-1]["attr"] = t.u32(t.va(INTRIN_ATTRS + n * 24))      # the live table: the truth
            except MemoryError:
                pass

    def rf_enter(t_, c):
        # one group of records per function the compiler reads and optimizes on a thread. The name is known only
        # when the read returns; `cur` (the function record current at a node) can be an inlinee's.
        seq[0] += 1
        stack.setdefault(t.tid, []).append(seq[0])
        return seq[0]

    def rf_leave(t_, c, saved):
        st = stack.get(t.tid)
        if st and saved in st:
            while st and st[-1] != saved:
                st.pop()
            st.pop()
        last[t.tid] = saved
        gname[saved] = fname()

    def pass_enter(t_, c):
        g = group()
        pcount[g] = pcount.get(g, 0) + 1

    def ms_enter(t_, c):
        try:
            if t.u32(c.esp) != t.va(LW_SORT_RET):
                return None
        except MemoryError:
            return None
        g = group()
        mcount[g] = mcount.get(g, 0) + 1
        ac = active.get(t.tid)
        if ac and ac[-1][0] == g:
            mi_of[ac[-1]] = mcount[g]
        return None

    def fs_done(t_, c):
        g = group()
        mcount[g] = mcount.get(g, 0) + 1
        ac = active.get(t.tid)
        if ac and ac[-1][0] == g:
            mi_of[ac[-1]] = mcount[g]
        return None

    def cmp_enter(t_, c):
        ac = active.get(t.tid)
        if not ac:
            return None
        g, ei = ac[-1]
        if g == flip_group and ei in flips:
            return True
        return None

    def cmp_leave(t_, c, saved):
        if saved:
            flipped[0] += 1
            c.set("eax", (-c.eax) & 0xffffffff)

    t.on("ReadFunction", enter=rf_enter, leave=rf_leave)
    t.on(HOOK[mode], enter=enter, leave=leave)
    if mode == "lw":
        t.on("OptFuncExpr", enter=pass_enter)
        t.on(MERGE_SORT, enter=ms_enter)
    else:
        t.on(FACT_SORT_DONE, enter=fs_done)
    if flips:
        t.on("OptCmpHashVal", enter=cmp_enter, leave=cmp_leave)
    r = t.run(src, list(flags), timeout=timeout, want_obj=want_obj)
    for x in recs:
        x["fn"] = gname.get(x["g"], "?%d" % x["g"])
    out = {"rc": r.get("rc"), "recs": recs, "err": (r.get("err") or "")[-400:] if r.get("rc") else ""}
    if flips:
        out["flipped"] = flipped[0]
        out["flip_fn"] = gname.get(flip_group, "?")
    if want_obj:
        out["obj"], out["funcs"], out["out"] = r.get("obj"), r.get("funcs"), r.get("out")
    return out


def tie_reverse(keys):
    """the order a list takes when every run of operands with the same rank and count is reversed (the only
    orders symbol numbers can produce differ inside such runs) -> positions into the sorted list"""
    order, i, n = [], 0, len(keys)
    while i < n:
        j = i
        while j + 1 < n and (keys[j + 1] >> 16) == (keys[i] >> 16):
            j += 1
        order += list(range(j, i - 1, -1))
        i = j + 1
    return order


def flip_run(src, flags, group_no, targets, timeout=900, keep_keys=True):
    """The forced-order compile, light: only ReadFunction and the two places where a sorted operand list is stored
    back into its node are hooked (a 10 KB function: seconds, against a minute for a recording run).
    targets = {"lw": {mi: (signature or None, perm)}, "fact": {mi: (signature or None, perm)}}: for these sorts of
    group `group_no` the sorted list is relinked before the compiler stores it: perm None = every run of operands
    with equal rank and count reversed (tie_reverse), "rev" = the whole list reversed, a list = the new order as
    positions into the compiler's sorted order. Everything after the sort (the node's own key, common
    subexpressions, code selection) then runs on the forced order, as it would with keys that sort this way.
    keep_keys: the operands' keys are exchanged with them, which keeps the node's own key at its unforced value;
    without it a forced list changes its node's key and the lists above may turn round on their own.
    A target whose node does not have the recorded signature (operation, operand shapes) is left alone and counted
    as unstable: an earlier forced list changed what the optimizer does afterwards.
    -> {"rc", "obj", "funcs", "out", "flipped", "unstable", "flip_fn"}"""
    import rctrace
    import rcil
    t = rctrace.Tracer()
    il = rcil.IL(t)
    stack, last, gname, seq = {}, {}, {}, [0]
    st = {"flipped": 0, "unstable": 0}

    def fname():
        try:
            f = il.func()
            return t.cstr(t.u32(t.u32(f) + 4), 300)
        except Exception:                                    # noqa: BLE001
            return "?"

    def rf_enter(t_, c):
        seq[0] += 1
        stack.setdefault(t.tid, []).append(seq[0])
        if seq[0] == group_no:                              # the sort sites cost two debug events a hit: only
            for va in sites:                                # while the target function is compiled
                t.arm(va)
        return seq[0]

    def rf_leave(t_, c, saved):
        s_ = stack.get(t.tid)
        if s_ and saved in s_:
            while s_ and s_[-1] != saved:
                s_.pop()
            s_.pop()
        last[t.tid] = saved
        gname[saved] = fname()
        if saved == group_no:
            for va in sites:
                t.disarm(va)

    def site(mode, node_reg):
        tg = targets.get(mode) or {}
        cnt = {}

        def hook(t_, c):
            s_ = stack.get(t.tid)
            g = s_[-1] if s_ else last.get(t.tid, 0)
            if g != group_no:
                return None
            cnt[g] = mi = cnt.get(g, 0) + 1
            if mi not in tg:
                return None
            sig, perm = tg[mi]
            try:
                node = getattr(c, node_reg)
                ps, q = [], c.eax
                while q and len(ps) < 96:
                    ps.append(q)
                    q = t.u32(q + 4)
                keys = [t.u32(x + 0x18) for x in ps]
                got = [t.u16(node + 8)] + sorted(k >> 16 for k in keys)
            except MemoryError:
                st["unstable"] += 1
                return None
            if sig is not None and got != list(sig):
                st["unstable"] += 1
                return None
            if perm is None:
                order = tie_reverse(keys)
            elif perm == "rev":
                order = list(range(len(ps) - 1, -1, -1))
            else:
                order = list(perm)
            if sorted(order) != list(range(len(ps))) or order == list(range(len(ps))):
                return None
            new = [ps[i] for i in order]
            for x, y in zip(new, new[1:]):
                t.poke32(x + 4, y)
            t.poke32(new[-1] + 4, 0)
            if keep_keys:
                # the key stays with the POSITION, so the node's own key (computed from its operands' keys in list
                # order right after this point) is the one of the unforced order: lists above this node sort as in
                # the base compile, and "reversed" means reversed against the base, not against a side effect
                for i, x in enumerate(new):
                    if keys[i] != keys[order[i]]:
                        t.poke32(x + 0x18, keys[i])
            c.set("eax", new[0])
            st["flipped"] += 1
            return None
        return hook

    sites = []
    t.on("ReadFunction", enter=rf_enter, leave=rf_leave)
    if targets.get("lw"):
        t.on(LW_SORT_RET, enter=site("lw", "edi"), armed=False)
        sites.append(LW_SORT_RET)
    if targets.get("fact"):
        t.on(FACT_SORT_DONE, enter=site("fact", "ebx"), armed=False)
        sites.append(FACT_SORT_DONE)
    r = t.run(src, list(flags), timeout=timeout, want_obj=True)
    return {"rc": r.get("rc"), "obj": r.get("obj"), "funcs": r.get("funcs"), "out": r.get("out"),
            "err": (r.get("err") or "")[-400:] if r.get("rc") else "", "hits": t.hits,
            "flipped": st["flipped"], "unstable": st["unstable"], "flip_fn": gname.get(group_no, "?")}


def lw_sig(r):
    """the signature flip_run checks for a recorded list: operation and the sorted operand shapes (rank, count)"""
    return [r["op"]] + sorted((o.get("key") or 0) >> 16 for o in (r.get("ops") or []))


def records(src, flags, fn=None, fresh=False, mode="fact"):
    """the recorded nodes of one function (default: the function with the most nodes), cached by source + flags"""
    CACHE.mkdir(parents=True, exist_ok=True)
    ver = "v5 " if mode == "fact" else "lw5 "
    h = hashlib.sha1((ver + " ".join(flags) + "\0" + src).encode("utf-8", "replace")).hexdigest()[:16]
    f = CACHE / (h + ".json")
    if f.exists() and not fresh:
        d = json.loads(f.read_text(encoding="utf-8"))
    else:
        d = record(src, flags, mode=mode)
        f.write_text(json.dumps(d), encoding="utf-8")
    by = {}
    for r in d["recs"]:
        by.setdefault("%s #%d" % (r["fn"], r.get("g", 0)), []).append(r)
    if not by:
        return None, [], d
    if fn:
        names = [n for n in by if fn in n]
        name = max(names, key=lambda n: len(by[n])) if names else None
    else:
        name = max(by, key=lambda n: len(by[n]))
    return name, by.get(name, []), d


# ---------------------------------------------------------------- the model (as read from FactCanonSort / OptHashNode)
def vhash(sid):
    x = ((sid >> 16) ^ (sid & 0xffff)) & 0xffffffff
    return ((((x << 5) & 0xffffffff) >> 16) ^ ((x & 0x7ff) << 5)) & 0xffff


def fold16(v):
    v &= 0xffffffff
    return ((v >> 16) ^ v) & 0xffff


def hash_leaf(o, mk, ren):
    """OptHashNode of a leaf: 16 bits, or None when a case is not modelled. Read from the compiler:
    symbol leaf (kinds 1, 2, 3): with a defining tree -> that tree's hash; register class (symbol class byte 3:
    physical registers and enregistered values) -> (number & 0x3ff) << 6; kind 3 -> the folded number; else
    ((x << 5) >> 16) ^ ((x & 0x7ff) << 5) with x = the number folded to 16 bits.
    memory leaf: opcode - 0x4f6 + folded displacement + 256 * hash(base); the index is not hashed.
    integer constant: the value folded to 16 bits."""
    k = o["kind"]
    if k in (1, 2, 3):
        if "sid" not in o:
            return None
        if k != 3 and o.get("defd"):
            dk = mk.get(o["defd"], o.get("defkey"))
            return None if dk is None else dk & 0xffff
        sid = o["sid"] if o.get("phys") else ren(o["sid"])
        if k != 3 and o.get("cls") == 3:
            return (sid & 0x3ff) << 6
        x = ((sid >> 16) ^ (sid & 0xffff)) & 0xffffffff
        if k == 3:
            return x & 0xffff
        return ((((x << 5) & 0xffffffff) >> 16) ^ ((x & 0x7ff) << 5)) & 0xffff
    if k in (5, 6):
        h = o["op"] - 0x4f6 + fold16(o.get("disp", 0))
        b = o.get("base")
        if b:
            hb = hash_leaf(b, mk, ren) if b.get("kind", -1) >= 0 else None
            if hb is None:
                return None
            h += hb * 256
        return h & 0xffff
    if k == 7:
        v = o["val"] & 0xffffffffffffffff
        return fold16((v >> 32) ^ (v & 0xffffffff))
    if k == 8 and o.get("fb"):
        return fold16(int.from_bytes(bytes.fromhex(o["fb"][:8]), "little"))
    return None


CAT = {1: "var", 2: "var", 3: "kind3", 5: "mem", 6: "mem", 7: "const", 8: "fconst"}


def opkey(o, mk, ren):
    """(model key or None, category): the key FactCanonSort gives one operand.
    A. symbol leaf with a defining tree D: D's stored key if D's byte +0x24 is 2, else 0
    B. memory leaf whose base or index is such a symbol: stored key of the base's tree OR-ed with the index's
    C. operator: its own key (rank, count, hash), computed by recursion
    D. any other leaf: its hash, plus 0x10000 unless it is a constant"""
    k = o["kind"]
    if k in (1, 2) and o.get("defd"):
        if o.get("defb24") != 2:
            return 0, "temp"
        return mk.get(o["defd"], o.get("defkey")), "temp"
    if k in (5, 6):
        b, i = o.get("base"), o.get("index")
        bd = b and b.get("kind") in (1, 2) and b.get("defd")
        idd = i and i.get("kind") in (1, 2) and i.get("defd")
        if bd or idd:
            key = 0
            if bd:
                key = mk.get(b["defd"], b.get("defkey", 0))
            if idd:
                key |= mk.get(i["defd"], i.get("defkey", 0))
            return key, "mem-temp"
    if k >= 12:
        return mk.get(o["p"], o["key"]), "node"
    h = hash_leaf(o, mk, ren)
    cat = CAT.get(k, "kind%d" % k)
    if h is None:
        return None, cat
    return h | (0 if k in (7, 8) else 0x10000), cat


def nodekey(op, kind, keys):
    h, cnt, rank = op - 0x4f6, 1, None
    for i, k in enumerate(keys):
        h += (k & 0xffff) << (i % 8)
        cnt += (k >> 16) & 0xff
        r = k >> 24
        if rank is None:
            rank = r
        elif rank < r:
            rank = r + 1
        elif rank == r:
            rank += 1
    rank = rank or 0
    if kind == 0xe:
        rank += 7
    elif kind == 0x12:
        rank += 5
    return ((rank & 0xff) << 24) | ((cnt & 0xff) << 16) | (h & 0xffff)


IDENT = staticmethod(lambda x: x).__func__


def is_sorted(r):
    if r["op"] in SORTED_OPS:
        return True
    if r["kind"] != 0x12:
        return False
    if "attr" in r:
        return bool(r["attr"] & 0x800000)
    return intrin_comm(r.get("inum"))


def build(recs, mode="fact"):
    """One pass over the records in the compiler's order. For every node: its operands in SOURCE order, each with
    the source of its key: ("l", leaf) a leaf whose key the model computes from the symbol number, ("r", j) the key
    of an earlier record (a nested expression, or the defining tree of a temp), ("or", [j..]) rule B, or
    ("c", key) the compiler's stored key taken as a constant (the model disagrees or does not cover the case).
    A link is used only where the model's key for the earlier record equals what the compiler stored, so the
    baseline reproduces the compiler by construction and every count below is a measured agreement."""
    last, mk, G = {}, [], []
    st = {}

    def note(cat, how):
        d = st.setdefault(cat, {"model": 0, "const": 0})
        d[how] += 1

    for i, r in enumerate(recs):
        byp = {o["p"]: o for o in r["ops"]}
        order = [q for q in r["before"] if q in byp]
        if len(order) != len(r["ops"]):
            order = [o["p"] for o in r["ops"]]
        chain = is_sorted(r) if mode == "lw" else r["op"] in SORTED_OPS
        srcs = []
        for q in order:
            o = byp[q]
            k = o["kind"]
            src, cat = None, CAT.get(k, "kind%d" % k)
            b, ix = o.get("base"), o.get("index")
            bd = k in (5, 6) and b and b.get("kind") in (1, 2) and b.get("defd")
            idd = k in (5, 6) and ix and ix.get("kind") in (1, 2) and ix.get("defd")
            if k in (1, 2) and o.get("defd"):
                cat = "temp"
                if mode != "lw" and o.get("defb24") != 2:
                    src = ("c", 0) if o["key"] == 0 else None
                else:
                    j = last.get(o["defd"])
                    if j is not None and mk[j] == o["key"]:
                        src = ("r", j)
            elif bd or idd:
                cat = "mem-temp"
                js = [last.get(x["defd"]) for x, y in ((b, bd), (ix, idd)) if y]
                if mode == "lw":                       # OptLeftWeightTree: the base's tree, else the index's
                    js = js[:1]
                if all(j is not None for j in js):
                    v = 0
                    for j in js:
                        v |= mk[j]
                    if v == o["key"]:
                        src = ("or", js)
            elif k >= 12:
                cat = "node"
                j = last.get(q)
                if j is not None and mk[j] == o["key"]:
                    src = ("r", j)
            else:
                h = hash_leaf(o, {}, IDENT)
                if h is not None and (h | (0 if k in (7, 8) else 0x10000)) == o["key"]:
                    src = ("l", o)
            if src is None:
                note(("chain " if chain else "other ") + cat, "const")
                src = ("c", o["key"])
            else:
                note(("chain " if chain else "other ") + cat, "model")
            srcs.append(src)
        keys = [keyof(sr, mk, IDENT) for sr in srcs]
        idx = list(range(len(srcs)))
        if chain:
            idx.sort(key=lambda n: -keys[n])                      # stable: equal keys keep source order
        mk.append(nodekey(r["op"], r["kind"], [keys[n] for n in idx]))
        G.append((r["op"], r["kind"], srcs, chain, tuple(idx), [o["p"] for o in (byp[q] for q in order)]))
        last[r["node"]] = i
    return G, mk, st


def keyof(src, mk, ren):
    t = src[0]
    if t == "c":
        return src[1]
    if t == "r":
        return mk[src[1]]
    if t == "or":
        v = 0
        for j in src[1]:
            v |= mk[j]
        return v
    o = src[1]
    return hash_leaf(o, {}, ren) | (0 if o["kind"] in (7, 8) else 0x10000)


def movable(G, mk):
    """chains whose order can depend on symbol numbers: two operands share rank and count, and not both are fixed"""
    out = []
    for i, (op, kind, srcs, chain, idx, ps) in enumerate(G):
        if not chain or len(srcs) < 2:
            continue
        seen = {}
        for sr in srcs:
            k = keyof(sr, mk, IDENT)
            seen.setdefault(k >> 16, []).append(sr)
        if any(len(v) > 1 and any(x[0] != "c" and not (x[0] == "l" and x[1]["kind"] in (7, 8)) for x in v)
               for v in seen.values()):
            out.append(i)
    return out


def closure(G, roots):
    need, todo = set(), list(roots)
    while todo:
        i = todo.pop()
        if i in need:
            continue
        need.add(i)
        for sr in G[i][2]:
            if sr[0] == "r":
                todo.append(sr[1])
            elif sr[0] == "or":
                todo.extend(sr[1])
    return sorted(need)


def whatif(G, mk0, need, roots, ren):
    """orders of the movable chains under a renumbering: {record: order} for those that differ from the baseline"""
    mk = dict()
    out = {}
    rs = set(roots)

    class M(object):
        def __getitem__(self, j):
            return mk[j] if j in mk else mk0[j]
    m = M()
    for i in need:
        op, kind, srcs, chain, idx0, ps = G[i]
        keys = [keyof(sr, m, ren) for sr in srcs]
        idx = list(range(len(srcs)))
        if chain:
            idx.sort(key=lambda n: -keys[n])
        mk[i] = nodekey(op, kind, [keys[n] for n in idx])
        if i in rs and tuple(idx) != idx0:
            out[i] = tuple(idx)
    return out


# ---------------------------------------------------------------- reports
def otext(o):
    k = o["kind"]
    if k in (1, 2, 3):
        return "%s%d%s" % ("r" if o.get("phys") else "t" if o.get("defd") else "e" if o.get("cls") == 3 else "v",
                           o.get("sid", -1), "(op%x)" % o["defop"] if o.get("defd") and "defop" in o else "")
    if k in (5, 6):
        b, i = o.get("base"), o.get("index")
        return "[%s%s%+d]" % (otext(b) if b else "", "+" + otext(i) if i else "", o.get("disp", 0))
    if k == 7:
        return "#%d" % o["val"]
    if k >= 12:
        return "(op%x %08x)" % (o["op"], o["key"])
    return "k%d" % k


def rtext(r, G_i=None, idx=None):
    byp = {o["p"]: o for o in r["ops"]}
    if G_i is not None:
        ps = G_i[5]
        seq = [byp[ps[n]] for n in (idx if idx is not None else G_i[4])]
    else:
        seq = r["ops"]
    return "op%x ln %d: %s" % (r["op"], r["ln"], " | ".join(otext(o) for o in seq))


def check(recs, mode="fact"):
    G, mk, st = build(recs, mode)
    print("%d nodes" % len(recs))
    for cat in sorted(st):
        d = st[cat]
        print("  operand %-16s model = compiler %6d   taken as constant %5d" % (cat, d["model"], d["const"]))
    nk = sum(1 for i, r in enumerate(recs) if mk[i] == r["key"])
    so = [i for i, r in enumerate(recs) if G[i][3] and len(r["ops"]) > 1]
    oo = sum(1 for i in so if [G[i][5][n] for n in G[i][4]] == [o["p"] for o in recs[i]["ops"]])
    mv = sum(1 for i in so if recs[i]["before"] != [o["p"] for o in recs[i]["ops"]])
    mvb = movable(G, mk)
    print("  node keys agree %d of %d; sorted chains %d (compiler moved operands in %d), model order agrees in %d; "
          "chains whose order can depend on symbol numbers: %d" % (nk, len(recs), len(so), mv, oo, len(mvb)))
    shown = 0
    for i, r in enumerate(recs):
        if mk[i] != r["key"] and shown < 5:
            shown += 1
            print("      node model %08x compiler %08x kind %x  %s" % (mk[i], r["key"], r["kind"], rtext(r)[:130]))
    return G, mk


def shift(recs, kmax=2048, keep=0, show=12, quiet=False, mode="fact"):
    """-> [(k_first, k_last, {record: order})]: the chains that change order when every symbol number above `keep`
    grows by K"""
    G, mk0, st = build(recs, mode)
    roots = movable(G, mk0)
    need = closure(G, roots)
    groups, prev, start = [], None, 1
    for k in range(1, kmax + 1):
        fl = whatif(G, mk0, need, roots, lambda s, k=k: s + k if s > keep else s)
        sig = tuple(sorted(fl.items()))
        if sig != prev:
            if prev is not None:
                groups.append((start, k - 1, dict(prev)))
            prev, start = sig, k
    groups.append((start, kmax, dict(prev)))
    if quiet:
        return groups
    print("%d chains can change (%d nodes feed them); shift of every symbol number above %d by K:" % (
        len(roots), len(need), keep))
    for a, b, fl in groups:
        print("  K %4d..%-4d  %d chains change" % (a, b, len(fl)))
        if 0 < len(fl) <= show:
            for n in sorted(fl):
                print("        %s\n     -> %s" % (rtext(recs[n], G[n])[:150], rtext(recs[n], G[n], fl[n])[:150]))
    return groups


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    addr, src, flags, cmd, fn = argv[0], None, None, None, None
    kmax, keep, show, opf, fresh, mode = 2048, 0, 12, None, False, "fact"
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--src":
            src = Path(argv[i + 1]).read_text(encoding="utf-8"); i += 1
        elif a == "--flags":
            flags = argv[i + 1].split(); i += 1
        elif a == "--max":
            kmax = int(argv[i + 1]); i += 1
        elif a == "--keep":
            keep = int(argv[i + 1]); i += 1
        elif a == "--show":
            show = int(argv[i + 1]); i += 1
        elif a == "--op":
            opf = int(argv[i + 1], 16); i += 1
        elif a == "--fn":
            fn = argv[i + 1]; i += 1
        elif a == "--fresh":
            fresh = True
        elif a == "--lw":
            mode = "lw"
        else:
            cmd = a
        i += 1
    if addr != "-":
        import rcwhy
        addr = "0x%x" % int(addr, 16)
        dsrc, dfl = rcwhy.draft_of(addr)
        src = src or dsrc
        flags = flags or dfl
        if not flags:
            import rcbase
            flags = rcbase.flags_for(addr)
    flags = flags or ["/O2"]
    if not src:
        print("no source")
        return 1
    name, recs, d = records(src, flags, fn, fresh, mode)
    if d.get("rc"):
        print("compile failed:", d.get("err"))
    print("function %s: %d nodes (%d in the whole file)" % ((name or "?")[:90], len(recs), len(d["recs"])))
    if cmd == "check":
        check(recs, mode)
    elif cmd == "shift":
        shift(recs, kmax, keep, show, mode=mode)
    elif cmd == "dump":
        for r in recs:
            if len(r["ops"]) > 1 and (opf is None or r["op"] == opf):
                mv = r["before"] != [o["p"] for o in r["ops"]]
                print("%08x %s %s%s" % (r["key"], "moved" if mv else "     ",
                                        "i%d " % r["inum"] if "inum" in r else "", rtext(r)[:170]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
