"""rcdec: own decompiler from the game's bytes to compilable C++, built on VALUES (rc/rcsem.py), for the
reverse compiler. No third-party lifter.

  python rc/rcdec.py ADDR [--cand N] [--dump] [--opt key=value ...]     print candidate N (default 0)
  python rc/rcdec.py ADDR --check [--all]                                compile candidate(s), diff with the game

Pipeline: rcfn (decode, blocks, stack) -> rcsem (symbolic execution per block: registers, flags, stack slots) ->
here: phi placement on demand, normalisation of reads (widths), call / return signatures, symbols (phi webs),
expression trees (a value with one use folds into its user, a multi-use value becomes a local), statements in the
game's instruction order of their roots, structured control flow from the block layout, C++ text.

candidates(addr) yields variants along the explicit decision dimensions in DIMENSIONS.
"""
import json
import collections
import re
import struct
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcfn  # noqa: E402
import rcpe  # noqa: E402
import rcsem  # noqa: E402
import rcsig  # noqa: E402
from rcfn import Unsupported, ARG_G, ARG_X  # noqa: E402
from rcsem import V, const, sval, is_const, trunc, zext, sext, mask  # noqa: E402

import rcemit  # noqa: E402
import rcflow  # noqa: E402
from rcemit import NOMINAL, LEAF, core  # noqa: E402

# operations whose low n bits depend on the low n bits of their operands only
SLICED = ("select", "and", "or", "xor", "add", "sub")

# decision dimensions of the candidate generator: name -> choices (the first is the canonical reading)
DIMENSIONS = collections.OrderedDict([
    ("multiuse", ["named", "repeat"]),      # a multi-use pure value: a named local, or the expression repeated
    ("loops", ["dowhile", "while"]),        # a rotated loop: do-while under its guard, or while
    ("flow", ["structured", "goto"]),       # structured if / loops, or labels and gotos in block order
    # one return per path; a result variable at a shared return block; or every path that ends in the epilogue and
    # `ret` joined at one synthetic exit (the compiler duplicated the return tail): a result variable, one return
    ("returns", ["multi", "single", "merged"]),
    ("sign", ["signed", "unsigned"]),       # integer variables without a signedness fingerprint
    ("commute", ["asm", "swap"]),           # operand order of commutative operations
    ("cmpzero", ["explicit", "plain"]),     # `if (x != 0)` or `if (x)`
    ("shift", ["shl", "mul"]),              # `x << n` or `x * 2^n` (same shl, different schedule)
    ("memform", ["direct", "element"]),     # `*(T *)(p + c)` or `((T *)(p + c))[0]` (alias information)
    ("ilockname", ["frame", "never"]),      # interlocked result kept in a named local (by the frame fingerprint)
    ("order", ["asm", "offset"]),           # adjacent stores to one object: game order or ascending offsets
    ("imm16", ["bytes", "word"]),           # `mov word ptr [m], imm16`: two merged byte stores or a word store
    ("wrap", ["scalar", "struct"]),         # a local in a callee-saved register: scalar or one-member class object
    ("tails", ["merge", "asm"]),            # equal tails of an `if` arm and the code behind it: written once, or twice
    # address-taken frame objects of a function that leaves through a tail jump: declared in a block that closes
    # ahead of the jump (the compiler makes no tail jump while such an object is in scope), or at function level
    ("scope", ["block", "flat"]),
    # two condition blocks that share a target (the second entered only from the first, no statement of its own):
    # nested `if`s with gotos where the layout does not nest, or one compound condition `a && b` / `a || b`
    ("conds", ["nested", "compound"]),
])


_KIT_SIZE = {}


def _kit_size(addr):
    """size of a function the PDB skeleton does not cover: the kit's function index"""
    if rcpe.EXT is not None:
        return rcpe.EXT.size(addr)
    if not _KIT_SIZE:
        import json
        p = ROOT / "local" / "f4check" / "function_index.json"
        if p.exists():
            for f in json.load(open(p, encoding="utf-8"))["functions"]:
                _KIT_SIZE[f["address"].lower()] = f["size"]
        _KIT_SIZE[""] = 0
    return _KIT_SIZE.get(addr.lower())


ASG_ONCE = False           # True: a constant reaching a variable over several edges is written once. Measured
                           # 2026-12-22 on 50 functions with such a site: no difference in rows (2946 / 2941)


_VARIADIC = None


def variadic():
    """functions with `...` by their own code (rcsig.py variadic): address -> number of the parameters in front of it"""
    global _VARIADIC
    if rcpe.EXT is not None:
        return rcpe.EXT.variadic()
    if _VARIADIC is None:
        try:
            _VARIADIC = {int(a, 16): n for a, n in json.load(open(ROOT / "data" / "variadic.json")).items()}
        except OSError:
            _VARIADIC = {}
    return _VARIADIC


class Dec(rcemit.Emit, rcflow.Flow):
    def __init__(self, addr, opts=None, sk=None):
        import pdbfull
        self.va = int(addr, 16) if isinstance(addr, str) else addr
        self.addr = "0x%x" % self.va
        self.sk = sk if sk is not None else (pdbfull.get(self.addr) or {})
        # the kit's function index describes the game; a PDB record of another size is another function
        # (a low-tier pairing), so nothing of it is used then
        size = _kit_size(self.addr) or self.sk.get("size")
        if not size:
            raise Unsupported("no size")
        if sk is None and self.sk.get("size") not in (None, size):
            self.sk = {}
        self.opt = {k: v[0] for k, v in DIMENSIONS.items()}
        self.opt.update(opts or {})
        self.flip = set(self.opt.get("flip") or ())          # per-site flips: ("multiuse", value index) ...
        self.fn = rcfn.Fn(self.va, size)
        osz = {}
        novol = set()
        fglob = set()
        for kind, key in sorted(self.flip, key=str):
            if kind == "objsize":                            # ("objsize", "<frame offset>:<bytes>")
                off, _sep, n = str(key).partition(":")
                osz.setdefault(int(off), int(n))
            elif kind == "volslot":                          # ("volslot", frame offset): read as a plain scalar
                novol.add(int(key))
            elif kind == "fglob":                            # ("fglob", address): a float global, not a literal
                fglob.add(int(key))
        rcsem.LAX = bool(self.opt.get("join"))
        self.sem = rcsem.Sem(self.fn, self.sk, objsize=osz, novol=novol, fglob=fglob)
        self.B = {b.idx: b for b in self.fn.blocks}
        self.notes = []
        thr = self._thread_find()                            # tests the compiler threaded away on some edges
        if any(t[0] in self.flip for t in thr):
            self._rethread([t for t in thr if t[0] in self.flip])
            self.sem = rcsem.Sem(self.fn, self.sk, objsize=osz, novol=novol, fglob=fglob)
        self.__dict__.pop("_idom", None)                     # the graph changes again (returns=merged)
        self.blk_of = {}
        for b in self.fn.blocks:
            for k in range(b.start, b.end):
                self.blk_of[k] = b.idx
        self.B = {b.idx: b for b in self.fn.blocks}
        self.sites = collections.OrderedDict()               # decision sites found: (dimension, key) -> description
        self.site_pos = {}                                   # site -> instruction indexes where its effect shows
        for off, (cur, alts, pos) in sorted(self.sem.obj_alt.items()):
            for n in alts:                                   # the size of a frame object the bytes do not settle
                key = ("objsize", "%d:%d" % (off, n))
                self.sites[key] = "frame object at %+#x: %d bytes (canonical: see rcsem)" % (off, n)
                self.site_pos[key] = pos
        for off, (n, ks, kl) in sorted(self.sem.vol_seen.items()):
            key = ("volslot", off)                           # a scalar slot stored and read back: volatile, or not
            self.sites[key] = "frame slot at %+#x (%d bytes) is stored at ins %d and read back at ins %d" % (
                off, n, ks, kl)
            self.site_pos[key] = [ks, kl]
        for key, desc, pos, _J, _s, _edges in thr:
            self.sites[key] = desc
            self.site_pos[key] = pos
        cyc = {}

        def in_cycle(b0):
            """block b0 lies on a cycle of the flow graph"""
            if b0 not in cyc:
                seen, work = set(), list(self.B[b0].succ)
                while work:
                    q = work.pop()
                    if q in seen or q not in self.B:
                        continue
                    seen.add(q)
                    work.extend(self.B[q].succ)
                cyc[b0] = b0 in seen
            return cyc[b0]
        for va, ks in sorted(self.sem.fconst_reads.items()):
            # agent 6 (site fglob, probe a6/pr5.cpp): a float read from read-only data at two or more places, or
            # inside a loop, is a literal (the compiler hoists it into a register before a loop, folds it as a
            # memory operand) or a const global variable (read again after every call, inside the loop): the bytes
            # alone do not tell
            if len(ks) >= 2 or any(k in self.blk_of and in_cycle(self.blk_of[k]) for k in ks):
                key = ("fglob", va)
                self.sites[key] = "float constant at %#x read at %d places: a literal, or a global variable" % (
                    va, len(ks))
                self.site_pos[key] = sorted(ks)
        self._merge_rets()
        self._own_sig()
        self._switch_folds()
        self._resolve()
        self._calls()
        self._returns()
        self._dead_loads()
        self._widths()
        if not self.opt.get("join"):                       # rclow needs the signature and the calls only
            self._analyze()

    # ================================================================== one exit (returns=merged)
    def _merge_rets(self):
        """returns=merged: the source had one return statement and the compiler duplicated the return tail (each
        path loads its value, tears the frame down and returns). Every block that ends in `ret` (tail jumps and
        stops aside) keeps its instructions and effects but now jumps to one synthetic exit block behind the code;
        only the `retn` moves there. rax and xmm0 are read at the exit, so they join there: the per-path values,
        constants included, become assignments of one result variable and the function has one `return r;`.
        The epilogue (stack release, callee-saved restores) has no effect node, so nothing else moves."""
        self.xret = None
        if self.opt["returns"] != "merged":
            return
        fn, sem = self.fn, self.sem
        own = []
        for b in fn.blocks:
            if b.term != "ret":
                continue
            rs = [e for e in sem.eff[b.idx] if e.op == "retn"]
            if len(rs) != 1 or rs[0].x.get("tail") is not None or rs[0] is not sem.eff[b.idx][-1]:
                raise Unsupported("returns=merged: return block without one plain retn at its end")
            own.append(b)
        # one shared return block reached by two or more jumps prints a return at every jump site: it is the exit
        if len(own) < 2 and not (own and len(own[0].pred) >= 2 and [e.op for e in sem.eff[own[0].idx]] == ["retn"]):
            raise Unsupported("returns=merged: fewer than two returns")
        n = len(fn.ins)
        X = rcfn.Block()
        X.idx = len(fn.all_blocks)
        X.start = X.end = n                                 # no instructions: the joined teardown and `ret`
        X.succ, X.pred, X.term, X.addr = [], [], "ret", fn.va + fn.size
        for b in own:
            b.term, b.succ = "jmp", [X.idx]
            X.pred.append(b.idx)
            sem.eff[b.idx] = sem.eff[b.idx][:-1]
        ent = {}
        for loc in ("rax", "xmm0"):
            v = V("ent", (), 64, "i", (X.idx, loc), None, blk=X.idx)
            sem.entry[(X.idx, loc)] = v
            ent[loc] = v
        e = V("retn", (), 0, "e", {"rax": ent["rax"], "xmm0": ent["xmm0"], "tail": None}, n, True)
        e.blk = X.idx
        sem.eff[X.idx] = [e]
        sem.out[X.idx] = dict(ent)
        sem.writers[X.idx] = {}
        fn.all_blocks.append(X)
        fn.blocks.append(X)
        self.B[X.idx] = X
        self.blk_of[n] = X.idx
        self.xret = X.idx
        self.notes.append("returns=merged: %d return paths joined at one exit" % len(own))

    # ================================================================== threaded tests (site "rethread")
    _CC_SWAP = {"e": "e", "ne": "ne", "l": "g", "g": "l", "le": "ge", "ge": "le", "b": "a", "a": "b",
                "be": "ae", "ae": "be"}

    def _thread_find(self):
        """Tests the compiler removed on some edges (jump threading: GoptConstantFoldCompareBlk 101119f0 walks
        from an outgoing edge of a block through labels and unconditional jumps to the next compare and, when the
        block's own compare has the same operands (also swapped) and an equal or inverse condition, lets
        GoptRedirectConstantCompareJump 10162520 send the edge on to where that later test goes). Conditions as
        confirmed with compiled probes (docs/history/notes/goto_notes.md, scratch thrprobe.py):
        - the edge P -> T and a test block J with T among J's successors; in the source the edge entered J's test
          with nothing in between (the redirected text sends it to J's compare, which then stands alone);
        - a fact holds at the end of P that decides J's test towards T: P's own branch condition on that edge, or
          the condition of an edge above P on a chain of blocks with one predecessor each;
        - J's compare stands directly in front of its branch and reads values that enter J, constants, or memory
          (read by the compare itself or by the load right in front of it);
        - a value in a register survives calls and stores (only a new definition ends it: SSA identity); a fact
          held in memory dies at any store, call or other memory effect after the load / store it came from;
        - P lies before J in the layout and both are in the same innermost loop.
        One site per J: ("rethread", index of J's compare); the flip re-inserts the test on all its edges.
        -> [(key, description, instruction indexes, J, first index of J's test, [(P idx, T idx)])]"""
        fn, sem = self.fn, self.sem
        B = self.B
        ins = fn.ins
        pos = {b.idx: k for k, b in enumerate(fn.blocks)}
        first = fn.blocks[0].idx
        SWAP, NEG = self._CC_SWAP, rcfn.NEG
        KILL = ("jcc", "retn", "switch")

        def base(v):
            while v.op in ("rd", "trunc", "zext", "sext") and v.a:
                v = v.a[0]
            return v

        def ek(b, loc, sub, depth):
            if sub is not None and b == sub[0]:
                w = sem.out[sub[1]].get(loc)
                if w is not None and not (w.op == "ent" and w.x == (sub[1], loc)):
                    return vk(w, None, depth + 1)
                b = sub[1]
            seen = set()
            while True:
                blk = B.get(b)
                if blk is None or b == first or len(blk.pred) != 1 or b in seen:
                    return ("in", b, loc)
                seen.add(b)
                p = blk.pred[0]
                w = sem.out[p].get(loc) if p in sem.out else None
                if w is not None and not (w.op == "ent" and w.x == (p, loc)):
                    return vk(w, None, depth + 1)
                b = p

        def vk(v, sub, depth=0):
            """canonical key of a value; sub = (J, P): what enters J is read at the end of P"""
            v = base(v)
            if depth > 8:
                return ("v", v.id)
            if v.op == "const":
                return ("k", v.x)
            if v.op == "ent":
                return ek(v.x[0], v.x[1], sub, depth)
            if v.op == "load":
                return ("ld", vk(v.a[0], sub, depth + 1), v.w)
            if v.op in ("ea", "add", "sub", "and", "or", "xor", "shl", "shr", "sar", "mul", "stk", "ga", "init"):
                x = v.x if v.x is None or isinstance(v.x, (int, str)) else repr(v.x)
                return (v.op, x, tuple(vk(a, sub, depth + 1) for a in v.a))
            return ("v", v.id)

        def loads(v, out, depth=0):
            v = base(v)
            if depth > 8:
                return
            if v.op == "load" and v.ins is not None:
                out.append(v.ins)
            for a in v.a:
                if isinstance(a, rcsem.V):
                    loads(a, out, depth + 1)

        def jcc_flags(b):
            jc = [e for e in sem.eff.get(b.idx, ()) if e.op == "jcc"]
            if b.term != "jcc" or len(jc) != 1 or b.succ[0] == b.succ[1]:
                return None
            c = jc[0].a[0]
            if c.op != "cond" or c.x not in SWAP or not c.a:
                return None
            f = c.a[0]
            if f.op != "flags" or f.x not in ("cmp", "test") or len(f.a) < 2:
                return None
            return c, f

        def test_of(b, sub):
            """[(kind, width, key, key, cc, first instruction its memory keys depend on)] of the branch of b:
            the plain test and, for an operand that b also stored (the last memory effect in front of the branch),
            the same test on the stored location"""
            cf = jcc_flags(b)
            if cf is None:
                return []
            c, f = cf
            a0, a1 = f.a[0], f.a[1]
            if f.x == "test" and base(a0) is base(a1):
                kind, ops = "cmp", [a0, None]
            else:
                kind, ops = f.x, [a0, a1]
            keys = [vk(a, sub) if a is not None else ("k", 0) for a in ops]
            ld = []
            for a in ops:
                if a is not None:
                    loads(a, ld)
            out = [(kind, f.w, keys[0], keys[1], c.x, min(ld) if ld else None)]
            effs = [e for e in sem.eff[b.idx] if e.op not in KILL]
            if effs and effs[-1].op == "store" and len(effs[-1].a) == 2:
                st = effs[-1]
                for i, a in enumerate(ops):
                    if a is not None and base(st.a[1]) is base(a):
                        k2 = list(keys)
                        k2[i] = ("ld", vk(st.a[0], sub), st.w)
                        out.append((kind, f.w, k2[0], k2[1], c.x, st.ins))
            return out

        def decide(ft, o, jt):
            """J's outcome under the fact (test ft has outcome o), or None"""
            if ft[0] != jt[0] or ft[1] != jt[1]:
                return None
            cc = ft[4]
            if (ft[2], ft[3]) != (jt[2], jt[3]):
                if ft[0] == "cmp" and (ft[2], ft[3]) == (jt[3], jt[2]):
                    cc = SWAP[cc]
                else:
                    return None
            if ft[0] == "test" and cc not in ("e", "ne"):
                return None
            if cc == jt[4]:
                return o
            if NEG.get(cc) == jt[4]:
                return not o
            return None

        def memkey(k):
            return isinstance(k, tuple) and bool(k) and (k[0] == "ld" or (k[0] == "in" and len(k) > 2 and isinstance(k[2], tuple)) or
                                             any(memkey(x) for x in k[1:] if isinstance(x, tuple)))

        def kills(b, after):
            return any(e.op not in KILL and (after is None or (e.ins is not None and e.ins > after))
                       for e in sem.eff.get(b, ()))

        # innermost natural loop of every block
        idom = self._idoms()

        def dom(a, b):
            while True:
                if a == b:
                    return True
                p = idom.get(b)
                if p is None or p == b:
                    return False
                b = p
        inner = {}
        bodies = []
        for b in fn.blocks:
            for h in b.succ:
                if h in B and b.idx in idom and dom(h, b.idx):
                    body = {h, b.idx}
                    st = [b.idx]
                    while st:
                        q = st.pop()
                        if q == h:
                            continue
                        for p in B[q].pred:
                            if p not in body:
                                body.add(p)
                                st.append(p)
                    bodies.append((len(body), h, body))
        for _n, h, body in sorted(bodies, key=lambda t: -t[0]):
            for q in body:
                inner[q] = h                                   # smaller bodies come later and win
        res = []
        for J in fn.blocks:
            if J.idx == first or not J.pred:
                continue
            cf = jcc_flags(J)
            if cf is None:
                continue
            c, f = cf
            ci = f.ins
            if ci is None or ci != J.end - 2 or ci < J.start:
                continue                                       # the compare directly in front of its branch
            s = ci
            ok = True
            for a in f.a[:2]:
                v = base(a)
                if v.op == "const" or (v.op == "ent" and v.x[0] == J.idx):
                    continue
                if v.op == "load" and v.ins in (ci, ci - 1) and v.ins >= J.start:
                    lv = []
                    loads(v.a[0], lv)
                    if lv:
                        ok = False
                        break
                    s = min(s, v.ins)
                    continue
                ok = False
                break
            if not ok:
                continue
            edges = []
            for T in sorted(set(J.succ)):
                for P in list(B[T].pred):
                    Pb = B.get(P)
                    if Pb is None or P == J.idx or pos.get(P, 1 << 30) >= pos[J.idx] or Pb.succ.count(T) != 1:
                        continue
                    if s == J.start and J.idx in Pb.succ:
                        continue                               # both edges of P would enter J
                    if inner.get(P) != inner.get(J.idx):
                        continue
                    jts = test_of(J, (J.idx, P))
                    if not jts:
                        continue
                    jt = jts[0]
                    jmem = memkey(jt[2]) or memkey(jt[3])
                    facts = []
                    if Pb.term == "jcc":
                        facts.append((P, Pb.succ[0] == T, []))
                    cur, below, seen = P, [P], {P}
                    for _ in range(10):
                        cb = B[cur]
                        if len(cb.pred) != 1 or cb.pred[0] in seen or cur == first:
                            break
                        D = cb.pred[0]
                        seen.add(D)
                        Db = B[D]
                        if Db.term == "jcc" and Db.succ[0] != Db.succ[1]:
                            facts.append((D, Db.succ[0] == cur, list(below)))
                        below.append(D)
                        cur = D
                    hit = False
                    for D, o, blw in facts:
                        for ft in test_of(B[D], None):
                            r = decide(ft, o, jt)
                            if r is None or (J.succ[0] if r else J.succ[1]) != T:
                                continue
                            if jmem and (ft[5] is None or kills(D, ft[5]) or any(kills(q, None) for q in blw)):
                                continue
                            hit = True
                            break
                        if hit:
                            break
                    if hit:
                        edges.append((P, T))
            if edges:
                key = ("rethread", ci)
                desc = "test at ins %d (block at %#x) re-inserted on the edges from %s (threaded past it)" % (
                    ci, J.addr, ", ".join("%#x" % B[p].addr for p, _t in edges))
                res.append((key, desc, [ci, ci + 1] + [B[p].end - 1 for p, _t in edges], J, s, edges))
        return res

    def _rethread(self, items):
        """re-insert the threaded tests of the flipped sites: J's test becomes a block of its own (when J holds
        statements in front of it) and the edges P -> T go to that test again"""
        fn = self.fn
        B = self.B
        for _key, _desc, _pos, J, s, edges in items:
            J2 = J
            if s > J.start:
                J2 = rcfn.Block()
                J2.idx = len(fn.all_blocks)
                J2.start, J2.end, J2.term = s, J.end, "jcc"
                J2.succ, J2.pred, J2.addr = list(J.succ), [J.idx], fn.ins[s].addr
                for t in J.succ:
                    B[t].pred = [J2.idx if q == J.idx else q for q in B[t].pred]
                J.end, J.term, J.succ = s, "fall", [J2.idx]
                fn.all_blocks.append(J2)
                fn.blocks.insert(fn.blocks.index(J) + 1, J2)
                fn.first[s] = J2.idx
                if hasattr(fn, "reach"):
                    fn.reach.add(J2.idx)
                B[J2.idx] = J2
            for P, T in edges:
                Pb = B[P]
                if Pb.succ.count(T) != 1 or J2.idx in Pb.succ:
                    continue
                Pb.succ[Pb.succ.index(T)] = J2.idx
                B[T].pred.remove(P)
                J2.pred.append(P)
            self.notes.append("rethread: test at %#x re-inserted on %d edges" % (J2.addr, len(edges)))
        self.__dict__.pop("_idom", None)

    # ================================================================== SSA resolution
    def _switch_folds(self):
        """The bound check ahead of a jump table (`cmp x, N; ja default`) is part of the switch statement: its
        conditional jump is no statement of its own when nothing but the table jump follows it in the next block."""
        self.sw_fold = {}                                    # switch block -> block of its bound check
        self.sw_guard = set()
        for d in self.fn.blocks:
            if d.term != "switch":
                continue
            sw = self.fn.switches[d.end - 1]
            if sw["guard"] is None or len(d.pred) != 1:
                continue
            p = self.B[d.pred[0]]
            if p.term != "jcc" or p.succ[1] != d.idx or sw["guard"] != p.end - 1 or p.succ[0] == d.idx:
                continue
            if [e.op for e in self.sem.eff[d.idx]] != ["switch"]:
                continue
            self.sem.eff[p.idx] = [e for e in self.sem.eff[p.idx] if e.op != "jcc"]
            self.sw_fold[d.idx] = p.idx
            self.sw_guard.add(p.idx)

    def init(self, loc):
        v = self._inits.get(loc)
        if v is None:
            if isinstance(loc, tuple):
                v = V("init", (), 64, "i", loc) if loc[1] >= 0x28 else V("undef", (), 64, "i", ("slot", loc[1]))
            elif loc == "fl":
                v = V("undef", (), 64, "fl", "entry")
            elif loc.startswith("xmm"):
                v = V("init", (), 128, "v", loc)
            else:
                v = V("init", (), 64, "i", loc)
            self._inits[loc] = v
        return v

    def entry_value(self, b, loc):
        key = (b, loc)
        v = self._ev.get(key)
        if v is not None:
            return v
        blk = self.B[b]
        if b == self.fn.blocks[0].idx:
            v = self.init(loc)
        elif len(blk.pred) == 1:
            v = self.exit_value(blk.pred[0], loc)
        else:
            t = "fl" if loc == "fl" else "v" if (not isinstance(loc, tuple) and loc.startswith("xmm")) else "i"
            v = V("phi", (), 128 if t == "v" else 64, t, key, blk=b)
            self._ev[key] = v
            self.phis.append(v)
            v.a = [self.exit_value(p, loc) for p in blk.pred]
            return v
        self._ev[key] = v
        return v

    def exit_value(self, b, loc):
        st = self.sem.out[b]
        v = st.get(loc)
        if v is None or (v.op == "ent" and v.x == (b, loc)):
            return self.entry_value(b, loc)
        return v

    def strip(self, v):
        while True:
            if v.op == "ent":
                v = self.entry_value(*v.x)
            elif v.op == "phi" and v.id in self._rep:
                v = self._rep[v.id]
            else:
                return v

    @staticmethod
    def same(a, b):
        if a is b:
            return True
        if a.op != b.op:
            return False
        if a.op == "const":
            return a.t == b.t and a.x == b.x and a.w == b.w
        if a.op in ("stk", "ga"):
            return a.x == b.x
        if a.op == "undef":
            return True
        if a.op == "fconst":
            return a.x[0] == b.x[0] and a.w == b.w
        return False

    def _pleaf(self, a):
        """a phi operand as the value it stands for: placeholders and replaced phis resolved, and the plain read
        of a value that is a constant as that constant (`mov r11d, r14d` of a register that holds 0)"""
        s = self.strip(a)
        if s.op in ("rd", "trunc", "zext") and s.t == "i" and len(s.a) == 1:
            q = self._pleaf(s.a[0])
            if q.op == "const" and q.t == "i":
                return const(q.x, s.w, q.ins)
        return s

    def _psame(self, a, b):
        """equal as values of a location: constants of 32 and 64 bits are the same number (a 32-bit register
        write clears the upper half)"""
        if self.same(a, b):
            return True
        return a.op == "const" and b.op == "const" and a.t == "i" and b.t == "i" and a.x == b.x and \
            min(a.w, b.w) >= 32

    def _kill_trivial(self):
        any_ = False
        again = True
        while again:
            changed = True
            while changed:
                changed = False
                for p in self.phis:
                    if p.id in self._rep:
                        continue
                    ops = []
                    for a in p.a:
                        s = self._pleaf(a)
                        if s is p or any(self._psame(s, o) for o in ops):
                            continue
                        ops.append(s)
                    real = [o for o in ops if o.op != "undef"]
                    if len(ops) == 1:
                        self._rep[p.id] = ops[0]
                        changed = any_ = True
                    elif not ops:
                        self._rep[p.id] = V("undef", (), 64, p.t, "phi")
                        changed = any_ = True
                    elif not real:
                        self._rep[p.id] = ops[0]
                        changed = any_ = True
            again = self._kill_sccs()
            any_ = any_ or again
        return any_

    def _kill_sccs(self):
        """phis that feed only each other and have ONE value from outside are that value: a register that keeps
        its value around loops and joins (the compiler's zero register `xor r13d, r13d`, set again on several
        paths, is the constant 0 everywhere). Undefined operands (a register after a call) do not count: the
        compiled code reads a register only where it is defined."""
        live = [p for p in self.phis if p.id not in self._rep]
        if not live:
            return False
        ops = {p.id: [self._pleaf(a) for a in p.a] for p in live}
        byid = {p.id: p for p in live}
        index, low, on, stack, comps = {}, {}, set(), [], []
        n = 0
        for root in live:
            if root.id in index:
                continue
            work = [(root.id, 0)]
            index[root.id] = low[root.id] = n
            n += 1
            stack.append(root.id)
            on.add(root.id)
            while work:
                v, i = work[-1]
                kids = ops[v]
                while i < len(kids) and not (kids[i].op == "phi" and kids[i].id in byid):
                    i += 1
                if i < len(kids):
                    work[-1] = (v, i + 1)
                    w = kids[i].id
                    if w not in index:
                        index[w] = low[w] = n
                        n += 1
                        stack.append(w)
                        on.add(w)
                        work.append((w, 0))
                    elif w in on:
                        low[v] = min(low[v], index[w])
                    continue
                work.pop()
                if work:
                    u = work[-1][0]
                    low[u] = min(low[u], low[v])
                if low[v] == index[v]:
                    comp = []
                    while True:
                        w = stack.pop()
                        on.discard(w)
                        comp.append(w)
                        if w == v:
                            break
                    comps.append(comp)
        changed = False
        for comp in comps:                                  # inner components come first
            if len(comp) < 2:
                continue
            inside = set(comp)
            outer = []
            for i in comp:
                for a in byid[i].a:
                    o = self._pleaf(a)
                    if o.op == "phi" and o.id in inside:
                        continue
                    if not any(self._psame(o, q) for q in outer):
                        outer.append(o)
            real = [o for o in outer if o.op != "undef"]
            if len(real) == 1 or (not real and outer):
                r = real[0] if real else outer[0]
                for i in comp:
                    self._rep[i] = r
                changed = True
        return changed

    def _resolve(self):
        sem = self.sem
        self._ev, self.phis, self._rep, self._inits = {}, [], {}, {}
        self._tr = {}
        self._vec = {}
        self.tls_vars = set()                               # addresses (in .tls) of the thread-local variables
        self._tls_idx = set()                               # instructions that load _tls_index
        for (b, loc) in list(sem.entry):
            self.entry_value(b, loc)
        for b in self.fn.blocks:                             # locations read only through the lazy paths
            for e in sem.eff[b.idx]:
                pass
        self._kill_trivial()
        self._renorm()

    def _renorm(self):
        self._n = {}

        def loc(v):                                        # a location value: a lazy wide read is the part
            v = self.N(v)
            return v.a[0] if v.op == "pw" else v
        for b in self.fn.blocks:
            for e in self.sem.eff[b.idx]:
                self.N(e)
                if e.op == "call":
                    e.x["argv"] = {k: loc(v) for k, v in e.x["argv"].items()}
                elif e.op == "retn":
                    e.x["rax"] = loc(e.x["rax"])
                    e.x["xmm0"] = self.N(e.x["xmm0"])
        for p in self.phis:
            if p.id not in self._rep:
                p.a = [loc(a) for a in p.a]

    def _mark(self, x, w):
        """the read of a full-register value at w bits (kept as a node: the evidence of the value's width)"""
        key = (x.id, w)
        t = self._tr.get(key)
        if t is None:
            t = self._tr[key] = V("trunc", [x], w, "i", None, x.ins)
        return t

    def cell(self, x, rd):
        """the memory cell a value was stored to before it is read back in another type: a local that lives in
        memory (its statement is the store). One cell per value."""
        key = (x.id, "cell")
        c = self._tr.get(key)
        if c is None:
            pos = self.sem.slot_w.get(rd.id) if rd is not None else None
            if pos is None:
                pos = x.ins if x.ins is not None else (rd.ins if rd is not None else None)
            c = self._tr[key] = V("cell", [x], x.w, x.t, None, pos)
        return c

    # ------------------------------------------------------------------ values known to be zero on a path
    def _idoms(self):
        """immediate dominator of every reachable block (Cooper / Harvey / Kennedy)"""
        d = getattr(self, "_idom", None)
        if d is not None:
            return d
        B = self.B
        entry = self.fn.blocks[0].idx
        order, seen, stack = [], {entry}, [(entry, 0)]
        while stack:
            v, i = stack[-1]
            succ = [q for q in B[v].succ if q in B]
            if i < len(succ):
                stack[-1] = (v, i + 1)
                if succ[i] not in seen:
                    seen.add(succ[i])
                    stack.append((succ[i], 0))
            else:
                stack.pop()
                order.append(v)
        rpo = order[::-1]
        num = {v: k for k, v in enumerate(rpo)}
        idom = {entry: entry}
        changed = True
        while changed:
            changed = False
            for v in rpo[1:]:
                new = None
                for q in B[v].pred:
                    if q not in idom:
                        continue
                    if new is None:
                        new = q
                        continue
                    a, b = q, new
                    while a != b:
                        while num[a] > num[b]:
                            a = idom[a]
                        while num[b] > num[a]:
                            b = idom[b]
                    new = a
                if new is not None and idom.get(v) != new:
                    idom[v] = new
                    changed = True
        self._idom = idom
        return idom

    @staticmethod
    def _zkey(v):
        return ("t", v.a[0].id, v.w) if v.op == "trunc" else ("v", v.id, v.w)

    def _zero_facts(self, bi):
        """values that are zero in block bi because a conditional jump tested them: {key: bits}. The optimizer
        puts an assertion on the edges of every conditional branch (GdfInsertAssertions 100c0280 ->
        GdfInsertAssertion 100bf0f0, entered into the value table by HshEnterAssertion 100a2cf0), so in the code
        an `x == 0` edge dominates, x and 0 are one value and a later 0 may be read from x's register
        (`dec r14; jne loop; ...; mov r11d, r14d; ...; setae r11b; movsxd rcx, r11d`)."""
        zf = self.__dict__.setdefault("_zf", {})
        r = zf.get(bi)
        if r is not None:
            return r
        zf[bi] = {}                                         # a query from inside this one sees no facts
        idom = self._idoms()
        out = {}
        d = idom.get(bi)
        if d is not None and d != bi:
            out.update(self._zero_facts(d))
        b = self.B[bi]
        preds = [q for q in b.pred if q in idom]
        if len(preds) == 1:
            q = self.B[preds[0]]
            jc = [e for e in self.sem.eff[q.idx] if e.op == "jcc"]
            if q.term == "jcc" and jc and q.succ[0] != q.succ[1]:
                c = jc[-1].a[0]
                fl = self.N(c.a[0])
                taken = bi == q.succ[0]
                if fl.op == "flags" and ((c.x == "e" and taken) or (c.x == "ne" and not taken)):
                    z = None
                    if fl.x == "res":
                        z = fl.a[0]
                    elif fl.x == "cmp" and len(fl.a) == 3:
                        z = fl.a[2]
                    elif fl.x == "cmp" and is_const(fl.a[1], 0):
                        z = fl.a[0]
                    elif fl.x == "test" and fl.a[0] is fl.a[1]:
                        z = fl.a[0]
                    if z is not None:
                        k = self._zkey(z)
                        out[k] = max(out.get(k, 0), min(fl.w, z.w))
        zf[bi] = out
        return out

    def _zero(self, v, w, ins):
        """are the low w bits of the register value v zero at instruction ins (by a constant or a tested edge)"""
        bi = self.blk_of.get(ins)
        if bi is None:
            return False
        facts = self._zero_facts(bi)
        if not facts:
            return False
        for _ in range(8):
            if v.op == "const" and v.t == "i":
                return v.x & mask(w) == 0
            if v.t != "i":
                return False
            w = min(w, v.w)                                 # above its width a register value is zero
            if facts.get(self._zkey(v), 0) >= w:
                return True
            if v.op in ("trunc", "zext", "sext") and len(v.a) == 1:
                v = v.a[0]
                continue
            return False
        return False

    def narrow(self, x, w, rd=None):
        if x.op == "pw":
            return self.narrow(x.a[0], w, rd)
        if x.op == "part":
            small, old = x.a[0], x.a[1]
            if w <= small.w:
                return self.narrow(small, w)
            if is_const(old, 0) or self._zero(old, w, x.ins):
                return zext(self.narrow(small, small.w), w)
            # The register is read wider than the part written last. The compiler moves a byte variable that
            # lives in a register at the register's width: the spill store of a definition wider than the
            # symbol (ColSpill 101b7860: a destination operand wider than the spilled symbol gets a temporary
            # and a store of the operand's width), reloads, register copies, stack arguments. The bits above
            # the part are not part of the value: the read stays lazy ("pw") and is fine when every consumer
            # narrows it again; a consumer of the wide value is reported (F).
            key = (x.id, "pw", w)
            t = self._tr.get(key)
            if t is None:
                t = self._tr[key] = V("pw", [x], w, "i", None, x.ins)
            return t
        if x.t != "i":
            if x.t == "f" and x.w == w and x.op not in NOMINAL:
                # a float stored to a frame slot and read back as an integer: a union / pointer-cast read of a
                # float that lives in memory (measured: `mov [c], eax; movss xmm0, [c]` for the other direction)
                return V("fbits", [self.cell(x, rd)], w, "i", "mem", rd.ins if rd is not None else x.ins)
            if x.t == "f" and x.w == w:
                return V("fbits", [x], w, "i", None, x.ins)
            return self.refuse("integer read of an xmm value", w, "i", x)
        if x.op in NOMINAL:
            return self._mark(x, w)
        if x.w == w:
            return x
        if w < x.w:
            return trunc(x, w)
        if x.w == 32 or x.op == "const":
            return zext(x, w, None, True)
        return self.refuse("narrow value read wider", w, "i", x)

    def refuse(self, msg, w, t, x):
        """the old reader gives up here.  The lifter (option join) asks for the signature and the calls only: a value nobody
        knows will do"""
        if self.opt.get("join"):
            return V("undef", (), w, t, None, x.ins)
        raise Unsupported(msg)

    def asfloat(self, x, kind, rd=None):
        w = 32 if kind == "f32" else 64
        if x.op == "fconst":
            return V("fconst", (), w, "f", (x.x[0][:w // 8], x.x[1]), x.ins)
        if x.t == "i" and x.op not in NOMINAL and x.op != "part":
            # an integer stored to a frame slot and read back by an SSE instruction: the integer lives in memory
            # and is read through a float pointer / union member. Measured with the compiler: `int c = x << 16;
            # *(float *)&c` and `int c = 0x3f733333; *(float *)&c` give `mov [c], ..; movss xmm0, [c]`.
            if x.w > w:
                x = trunc(x, w)
            if x.w != w:
                return self.refuse("integer read as a wider float", w, "f", x)
            return V("ibits", [self.cell(x, rd)], w, "f", None, rd.ins if rd is not None else x.ins)
        if x.t == "f":
            if x.w == w:
                return x
            return self.refuse("float width mismatch", w, "f", x)
        if x.op in NOMINAL:
            key = (x.id, kind)
            t = self._tr.get(key)
            if t is None:
                t = self._tr[key] = V("asf", [x], w, "f", kind, x.ins)
            return t
        if x.op == "load" and x.t == "v":
            # the low element of a 128-bit load: the same address read as a scalar
            return V("load", [x.a[0]], w, "f", None, x.ins)
        if x.op in ("vlo", "vss"):
            if x.a[-1].t == "f" and x.a[-1].w == w:
                return x.a[-1]                              # the scalar that was put into the low element
            return self.refuse("float width mismatch", w, "f", x)
        if x.t == "v" and x.op in ("vop", "movd", "vset1"):
            return self.vlow(x, kind)
        return self.refuse("scalar read of a 128-bit value (%s)" % x.op, w, "f", x)

    def vlow(self, x, kind):
        """the low element of a computed 128-bit value read as a scalar"""
        key = (x.id, kind, "low")
        t = self._tr.get(key)
        if t is None:
            t = self._tr[key] = V("vlow", [x], 32 if kind == "f32" else 64, "f", kind, x.ins)
        return t

    def vec(self, s):
        """the whole xmm register that holds the scalar s in its low element, as a 128-bit value: the upper
        elements come from the register's value before s was written (the node's `up` record)"""
        if s.t == "v":
            return s
        if s.t != "f":
            return self.refuse("integer value in an xmm operation", 128, "v", s)
        r = self._vec.get(s.id)
        if r is not None:
            return r
        up = s.up
        kind = "f32" if s.w == 32 else "f64"
        if up is None or s.op in NOMINAL:
            r = V("vss", [s], 128, "v", kind, s.ins)
        else:
            c = self.vec(self.F(up[1]))
            if up[0] == "mask":
                k = V("fconst", (), 128, "v", (up[3], up[4]), s.ins)
                r = V("vop", [c, k], 128, "v", (up[2], None, "vv", "f", "f"), s.ins)
            elif c.op in ("vss", "fconst", "undef", "vset1") and c.op != "vset1" or c.op == "undef":
                r = V("vss", [s], 128, "v", kind, s.ins)    # nothing known above the low element
            elif c.op == "vlo":
                r = V("vlo", [c.a[0], s], 128, "v", kind, s.ins)
            else:
                r = V("vlo", [c, s], 128, "v", kind, s.ins)
        self._vec[s.id] = r
        return r

    def scalar_of(self, x, kind):
        """a resolved xmm value as the scalar in its low element"""
        w = 32 if kind == "f32" else 64
        if x.t == "f":
            return x
        if x.op == "fconst":
            return V("fconst", (), w, "f", (x.x[0][:w // 8], x.x[1]), x.ins)
        if x.op in ("vlo", "vss") and x.a[-1].t == "f" and x.a[-1].w == w:
            return x.a[-1]
        if x.op == "load" and x.t == "v":
            return V("load", [x.a[0]], w, "f", None, x.ins)
        if x.t == "v":
            return self.vlow(x, kind)
        return x

    def N(self, v):
        r = self._n.get(v.id)
        if r is not None:
            return r
        op = v.op
        if op == "ent":
            r = self.N(self.entry_value(*v.x))
        elif op == "phi":
            r = v
            if v.id in self._rep:
                r = self.N(self.strip(v))
        elif op == "rd":
            r = self.narrow(self.N(v.a[0]), v.w, v)
        elif op == "rdx":
            r = self.asfloat(self.N(v.a[0]), v.x, v)
        else:
            self._n[v.id] = v
            v.a = [self.N(a) for a in v.a]
            if v.up is not None:
                v.up[1] = self.N(v.up[1])
            r = v
            if op == "trunc":
                x = v.a[0]
                r = self.narrow(x, v.w) if x.op in NOMINAL or x.op in ("part", "pw") else trunc(x, v.w)
            elif op == "load" and v.a[0].op == "tlsarr":
                r = V("tlsptr", (), 64, "i", None, v.ins)   # gs:[0x58] = TEB.ThreadLocalStoragePointer
            elif op == "load" and v.a[0].op == "ea" and v.a[0].a and v.a[0].a[0].op == "tlsptr":
                # ThreadLocalStoragePointer[_tls_index]: the block of this module's thread-local variables
                if v.w != 64 or v.a[0].x != (True, True, 8, 0):
                    raise Unsupported("thread-local block access")
                work = list(v.a[0].a[1:])                   # the load of _tls_index is part of the access
                while work:
                    q = work.pop()
                    self._tls_idx.add(q.ins)
                    work.extend(q.a)
                r = V("tlsblk", (), 64, "i", None, v.ins)
            elif op in ("ea", "add") and any(q.op == "tlsblk" for q in v.a):
                r = self._tls_addr(v)
            elif op in SLICED and any(a.op == "pw" for a in v.a):
                r = self._sliced(v)
            elif op in ("zext", "sext") and v.a[0].op == "pw":
                r = self.narrow(v.a[0].a[0], v.w)           # the extension of an undefined upper part
            elif op in ("zext", "sext"):
                x = v.a[0]
                if x.op == "part":
                    x = self.narrow(x, x.a[0].w)
                    v.a = [x]
                if x.op == "const" and x.t == "i":
                    r = const(x.x if op == "zext" else sval(x), v.w, x.ins)
                elif x.w == v.w and x.op not in NOMINAL:
                    r = x
        self._n[v.id] = r
        return r

    def _sliced(self, v):
        """an operation whose low bits depend on the low bits of its operands only (cmov, and / or / xor, add /
        sub), with an operand that is a register read wider than the part written last: the operation on the
        defined low part. The bits of the result above it are as undefined as the operand's."""
        s = min(a.a[0].a[0].w for a in v.a if a.op == "pw")
        k0 = 1 if v.op == "select" else 0
        args = list(v.a[:k0]) + [self.narrow(a, s) for a in v.a[k0:]]
        small = V(v.op, args, s, "i", v.x, v.ins)
        part = V("part", [small, V("undef", (), 64, "i", "pw")], 64, "i", None, v.ins)
        return self.narrow(part, v.w)

    def _tls_addr(self, v):
        """block base + section offset of a thread-local variable (a constant in the game, a SECREL fixup in our
        object): the address of that variable, a global declared __declspec(thread)"""
        disp, scaled = 0, False
        if v.op == "ea":
            hb, hi, sc, disp = v.x
            if hi and sc != 1:
                scaled = True
        blk = [q for q in v.a if q.op == "tlsblk"]
        rest = [q for q in v.a if q.op != "tlsblk"]
        if len(blk) != 1 or scaled or any(not is_const(q) for q in rest):
            raise Unsupported("thread-local address with a variable part")
        im = self.fn.im
        start = [im.base + r for name, r, _v, _raw, _s in im.secs if name.startswith(".tls")]
        if not start:
            raise Unsupported("thread-local access without a .tls section")
        va = start[0] + disp + sum(sval(q) for q in rest)
        self.tls_vars.add(va)
        return V("ga", (), 64, "i", va, v.ins)

    # ================================================================== signatures
    def _own_sig(self):
        """our parameters (kind, parsed type, name) and return type from the PDB skeleton"""
        import devcalls
        import pdbfull
        sk = self.sk
        self.own_hidden = False
        ps = []
        has_this = bool(sk.get("class")) and not pdbfull._static_member(sk)
        dv = sk.get("dev_rva")
        proc = None
        if dv:
            try:
                proc = devcalls.procs().get("%x" % int(dv, 16))
            except Exception:                              # noqa: BLE001
                proc = None
        if proc and "pkinds" in proc:
            has_this = not proc.get("static")
            self.own_hidden = bool(proc.get("hidden"))
        names = [l.get("name") for l in sk.get("locals") or [] if l.get("depth") == 0]
        if has_this:
            ps.append(["r", ("p",), "self"])
        if self.own_hidden:
            ps.append(["r", ("p",), "result"])
        for t in sk.get("params") or []:
            p = rcsig.parse_type(t)
            ps.append(["x" if p and p[0] == "f" else "r", p, None])
        if "params" not in sk:
            # no debug record: the argument registers and stack slots the code reads before it writes them,
            # those it hands on untouched to the functions it calls or jumps to included
            reads, nstack, _complete = rcsig.live_in(self.va)
            for k in rcsig.kinds_from_live(reads, nstack):
                ps.append(["x" if k == "x" else "r", ("?",), None])
        else:
            # a debug record that lists fewer parameters than the code reads (a record of another build): an
            # argument register the code reads before it writes it is a parameter all the same. Without it the
            # value counts as undefined, and every call that hands it on loses that argument and the ones behind
            reads, nstack, _complete = rcsig.live_in(self.va)
            kinds = [k for k in rcsig.kinds_from_live(reads, nstack) if k != "s"]
            if len(kinds) > len(ps):
                self.notes.append("the code reads %d register parameters, the debug record lists %d" % (
                    len(kinds), len(ps)))
                for k in kinds[len(ps):]:
                    ps.append(["x" if k == "x" else "r", ("?",), None])
        self.params = ps
        self.own_ret = rcsig.parse_type(sk.get("return")) if "return" in sk else ("?",)
        if self.own_hidden:
            self.own_ret = ("p",)
        try:
            self.dev = devcalls.callees(self.addr)
        except Exception:                                  # noqa: BLE001
            self.dev = {}

    def is_undef(self, v):
        v = core(v) if v.op != "part" else v
        if v.op == "part":
            return self.is_undef(v.a[0])
        if v.op == "undef":
            return True
        if v.op == "init":
            loc = v.x
            if isinstance(loc, tuple):
                return False
            if loc in ARG_G:
                i = ARG_G.index(loc)
                return i >= len(self.params) or self.params[i][0] != "r"
            if loc in ARG_X:
                i = ARG_X.index(loc)
                return i >= len(self.params) or self.params[i][0] != "x"
            return True
        return False

    def callsig(self, c):
        import devcalls
        import pdbfull
        tgt = c.x["target"]
        if tgt is None:
            return None
        s = self.dev.get(tgt)

        def fixed(s):
            # the debug record lists a variadic function's `...` as a last parameter `void` (a function without
            # parameters has an empty list): the fixed parameters, and the mark
            ps = s.get("params") or []
            if ps and ps[-1] == "void":
                return dict(s, params=ps[:-1]), True
            return s, False
        if s and "pkinds" in s:
            ret = ("p",) if s.get("hidden") else rcsig.parse_type(s.get("ret"))
            s, var = fixed(s)
            return {"args": rcsig.from_pdb(s, not s.get("static")), "ret": ret, "src": "dev", "var": var,
                    "pt": devcalls.pointees(s, not s.get("static"))}
        sk2 = pdbfull.get("0x%x" % tgt)
        if sk2 and "params" in sk2:
            ret = rcsig.parse_type(sk2.get("return"))
            if ret != ("?",):
                has_this = bool(sk2.get("class")) and not pdbfull._static_member(sk2)
                sk2, var = fixed(sk2)
                return {"args": rcsig.from_pdb(sk2, has_this), "ret": ret, "src": "pdb", "var": var,
                        "pt": devcalls.pointees(sk2, has_this)}
        reads, nstack, complete = rcsig.live_in(tgt)
        kinds = [(k, ("?",)) for k in rcsig.kinds_from_live(reads, nstack)]
        if tgt in variadic():
            n = variadic()[tgt]
            return {"args": (kinds + [("?", ("?",))] * n)[:n], "ret": ("?",), "src": "va", "var": True}
        return {"args": kinds, "ret": ("?",), "src": "live" if complete else "live-"}

    def _calls(self):
        self.calls = []
        for b in self.fn.blocks:
            for e in self.sem.eff[b.idx]:
                if e.op == "call":
                    self._call_args(e)
                    self.calls.append(e)

    def _call_args(self, c):
        sig = self.callsig(c)
        argv, wr, rsp = c.x["argv"], c.x["wr"], c.x["rsp"]
        args = []

        def slot(i):
            return argv.get(("s", rsp + 0x20 + 8 * (i - 4))) if rsp is not None else None

        def pick(i, kind):
            if i >= 4:
                return slot(i), "r"
            g, x = argv[ARG_G[i]], argv[ARG_X[i]]
            if kind in ("?", "s"):
                fg, fx = ARG_G[i] in wr, ARG_X[i] in wr
                if fx != fg:
                    kind = "x" if fx else "r"
                else:
                    kind = "x" if self.is_undef(g) and not self.is_undef(x) else "r"
            return (g if kind == "r" else x), kind

        n_sig = 0
        if sig:
            for i, (kind, pt) in enumerate(sig["args"]):
                raw, kind = pick(i, kind)
                if raw is None or self.is_undef(raw):
                    self.notes.append("call %x: argument %d of the signature (%s) is not set" % (
                        c.x["target"] or 0, i, sig["src"]))
                    break
                args.append([raw, kind, pt])
            n_sig = len(args)
            if sig.get("var") and n_sig == len(sig["args"]):
                # variadic callee: the arguments after the fixed ones are the argument registers and outgoing
                # stack slots written for this call (in this block, after the previous call)
                for i in range(n_sig, 16):
                    if i < 4:
                        if not (ARG_G[i] in wr or ARG_X[i] in wr):
                            break
                        raw, kind = pick(i, "?")
                    else:
                        raw, kind = (slot(i), "r") if self._slot_for_call(c, i) else (None, "r")
                    if raw is None or self.is_undef(raw):
                        break
                    args.append([raw, kind, ("?",)])
        if not sig or sig["src"] == "live-" or (sig["src"] == "live" and n_sig == len(sig["args"])):
            # caller side: registers written for this call since the last call of the block
            last = len(args) - 1
            for i in range(len(args), self._fnptr_limit(c)):
                if ARG_G[i] in wr or ARG_X[i] in wr:
                    last = i
            if not sig and last < 0 and c.a:
                last = 0 if not self.is_undef(argv[ARG_G[0]]) and (self._vcall_this(c) or self._pair(c)) else -1
            if sig and sig["src"] == "live":
                # a complete callee scan gives the registers the callee reads. A register this function loads for
                # the call and nothing else reads before the call is an argument all the same: the compiler
                # writes no dead code, the callee just ignores that parameter (an unused `this`)
                keep = len(args) - 1
                for i in range(len(args), last + 1):
                    for reg in (ARG_G[i], ARG_X[i]):
                        w = wr.get(reg)
                        if w is not None and not any(self._mentions(self.fn.ins[k], reg) and not self._arg_copy(
                                self.fn.ins[k], reg) for k in range(w + 1, c.ins)):
                            keep = i
                last = keep
            for i in range(len(args), last + 1):
                raw, kind = pick(i, "?")
                if raw is None or self.is_undef(raw):
                    break
                args.append([raw, kind, ("?",)])
            if len(args) >= 4 and (not sig or sig["src"] != "live"):
                i = len(args)
                while True:
                    raw = slot(i)
                    if raw is None or self.is_undef(raw):
                        break
                    args.append([raw, "r", ("?",)])
                    i += 1
        c.x["args"] = args
        c.x["sig"] = sig
        c.x["nsig"] = n_sig
        # a stack argument is stored with the parameter's own width (probe 2026-12-22, agent 4: byte / word /
        # dword / qword stores for unsigned char / short / int / __int64 parameters, also for constants)
        sw = {}
        for i in range(4, len(args)):
            k = wr.get(("s", rsp + 0x20 + 8 * (i - 4))) if rsp is not None else None
            if k is not None and self.fn.ins[k].ops and self.fn.ins[k].ops[0].k == "m":
                sw[i] = self.fn.ins[k].ops[0].w
        c.x["sw"] = sw

    def _pair(self, c):
        """`if (p->f) p->f(p->x)`: a function pointer and the value it is called with lie side by side in memory, x in front of f.
        x was loaded (or stored) in front of the test of f, so the block of the call does not write the register again"""
        import os
        ins = self.fn.ins
        o = ins[c.ins].ops[0]
        if os.environ.get("RCOBJ_pair") == "0" or o.k != "r" or o.reg in ("rcx", "rsp"):
            return False
        at = {b.idx: b for b in self.fn.blocks}
        b = next(b for b in self.fn.blocks if b.start <= c.ins < b.end)
        K = list(range(c.ins - 1, b.start - 1, -1))
        for _i in range(2):
            if len(b.pred) != 1 or b.pred[0] not in at:
                break
            b = at[b.pred[0]]
            K += list(range(b.end - 1, b.start - 1, -1))

        def cells(reg):
            """[(base, displacement, instruction)]: where the value of reg lies in memory"""
            out = []
            for k in K:
                x = ins[k]
                if x.mn == "call":
                    break
                if x.mn == "mov" and len(x.ops) == 2:
                    a, z = x.ops
                    if a.k == "m" and z.k == "r" and z.reg == reg and z.w == 64 and a.base and not a.index:
                        out.append((a.base, a.disp, k))
                    if a.k == "r" and a.reg == reg:
                        if a.w == 64 and z.k == "m" and z.base and not z.index:
                            out.append((z.base, z.disp, k))
                        break
                elif x.ops and x.ops[0].k == "r" and x.ops[0].reg == reg and x.mn not in ("cmp", "test", "push"):
                    break
            return out
        F = cells(o.reg)
        for q, d, i in cells("rcx"):
            for r, e, j in F:
                if q == r and e == d + 8 and not any(
                        ins[k].ops and ins[k].ops[0].k == "r" and ins[k].ops[0].reg == q and ins[k].mn not in ("cmp", "test", "push")
                        for k in range(min(i, j), max(i, j))):
                    return True
        return False

    def _slot_for_call(self, c, i):
        """the outgoing stack argument slot i is written in the call's block after the previous call"""
        rsp = c.x["rsp"]
        if rsp is None:
            return False
        k = c.x["wr"].get(("s", rsp + 0x20 + 8 * (i - 4)))
        return k is not None and k < c.ins and not any(self.fn.ins[j].mn == "call" for j in range(k + 1, c.ins))

    @staticmethod
    def _arg_copy(x, reg):
        """`mov <argument register>, reg`: a constant two arguments of one call carry is loaded once and copied
        (`mov r9d, 1` / `mov r8d, r9d`); that copy is no other use of reg"""
        return x.mn == "mov" and len(x.ops) == 2 and x.ops[0].k == "r" and x.ops[1].k == "r" and \
            x.ops[1].reg == reg and x.ops[0].reg in ARG_G and x.ops[0].reg != reg

    def _fnptr_limit(self, c):
        """an indirect call through an argument register (`call [rdx+18h]`, `call r8`): that register holds the
        function pointer or the table it is read from, so it and the argument registers after it carry no
        argument (the compiler takes a scratch register that the call's arguments leave free)"""
        o = self.fn.ins[c.ins].ops[0]
        reg = o.base if o.k == "m" else o.reg if o.k == "r" else None
        return ARG_G.index(reg) if reg in ARG_G else 4

    def _dead_loads(self):
        """A `mov reg, [mem]` whose value nothing uses and whose register is overwritten before any call could
        take it: the compiler removes dead loads, so the read itself is the statement: a volatile read."""
        live = self._live()
        vol = ("rax", "rcx", "rdx", "r8", "r9", "r10", "r11")
        for v, reg, k, b in self.sem.movloads:
            node = self.N(v)
            if node.op != "load" or node.id in live or node.t != "i" or k in self._tls_idx or k in self.fn.sw_ins:
                continue
            if any(u.op == "load" and u.ins == k for u in live.values()):
                continue
            if not self._reg_dies(reg, k + 1, b, set(), vol):
                self.notes.append("dead load at ins %d: its register reaches a call or the return" % k)
                continue
            e = V("vread", [node], node.w, "i", None, k, True)
            e.blk = b
            effs = self.sem.eff[b]
            i = 0
            while i < len(effs) and (effs[i].ins is None or effs[i].ins <= k):
                i += 1
            effs.insert(i, e)
            self.notes.append("dead load at ins %d: volatile read" % k)

    def _reg_dies(self, reg, k, b, seen, vol):
        """True when on every path from instruction k of block b the register is written again before a call
        could take it as an argument or the function returns it"""
        if (b, k) in seen:
            return True
        seen.add((b, k))
        blk = self.B[b]
        ins = self.fn.ins
        for j in range(k, blk.end):
            x = ins[j]
            mn = x.mn.split()[-1]
            if mn == "call" or (mn == "jmp" and j == blk.end - 1 and blk.term not in ("jmp", "switch")):
                if reg in ARG_G:
                    return False
                if reg in vol:
                    return True
                continue
            if mn == "ret":
                return reg != "rax" and reg in vol
            if self._mentions(x, reg):
                return True
        if not blk.succ:
            return reg in vol
        return all(self._reg_dies(reg, self.B[s2].start, s2, seen, vol) for s2 in blk.succ if s2 in self.B)

    def _vcall_this(self, c):
        """True when the called address is loaded through the object in rcx (a virtual call's `this`)"""
        f = core(c.a[0])
        this = core(c.x["argv"][ARG_G[0]])
        seen = 0
        while f.op in ("load", "ea") and seen < 6:
            f = core(f.a[0])
            seen += 1
            if f is this:
                return True
        return False

    def _returns(self):
        """the value each return leaves in rax / xmm0"""
        rt = self.own_ret
        rets = []
        for b in self.fn.blocks:
            for e in self.sem.eff[b.idx]:
                if e.op == "retn":
                    rets.append(e)
        self.rets = rets
        if rt == ("?",):
            # a class by value in a register, an enum, or no PDB type: decide from what reaches rax
            defined = [e for e in rets if not self.is_undef(e.x["rax"]) and not self._garbage_ret(e)]
            if "return" not in self.sk and any(self._entry_rax(e.x["rax"], set()) for e in rets):
                # a way to a return on which rax is still what it was at entry: nothing is returned
                rt = None
            elif defined and len(defined) == len(rets):
                rt = ("i", 0, None)
                # agent 5 (census 0x140981fd0): without a debug record a value left in rax that later
                # instructions read (a stored value) may as well be no return value at all: site "retvoid"
                own = [e for e in rets if e.x.get("tail") is None]
                if "return" not in self.sk and own and not self._rax_transfer(rets) and \
                        not any(e.x.get("tail") is not None for e in rets):
                    key = ("retvoid", max(e.ins for e in own))
                    self.sites[key] = "value left in rax at the returns: returned, or void"
                    if key in self.flip:
                        rt = None
            elif not defined:
                rt = None if "return" in self.sk and self.sk.get("return") == "void" else ("i", 0, None) if \
                    defined else None
            else:
                rt = ("i", 0, None)
        if rt is None and self._rax_transfer(rets):
            # R transfer: the compiler emits no dead code, so a write of rax that nothing reads before the `ret`
            # is the return value, whatever the PDB prototype says (constructors that return `this`)
            rt = ("i", 0, None)
            self.notes.append("return value from the rax transfer (the PDB says void)")
        if rt is None and "return" not in self.sk and self.own_ret == ("?",):
            # agent 5 (census 0x140ca6740): the same for xmm0 without a debug record: a write of xmm0 that nothing
            # reads before every `ret` is a float / double return value (width from the writing instruction)
            fw = self._xmm0_transfer(rets)
            if self.opt.get("join") and self._vector_ret(rets):
                rt = ("v", 128)
            elif fw:
                # canonical when no path returns a bare constant (a 0.0 that is also stored to a local may be the
                # local's value, which this reading cannot print): else site "retfloat"
                def has_const(v, seen):
                    v = core(v)
                    while v.op in ("vlow", "asf", "rd", "rdx", "ent") and v.a:
                        v = core(v.a[0])
                    if v.op in ("fconst", "const"):
                        return True
                    if v.op == "phi" and v.id not in seen:
                        seen.add(v.id)
                        return any(has_const(o, seen) for o in v.a)
                    return False
                cst = any(has_const(e.x["xmm0"], set()) for e in rets if e.x.get("tail") is None)
                key = ("retfloat", max(e.ins for e in rets))
                if cst:
                    self.sites[key] = "xmm0 written before every ret: a float return value, or void"
                if (key in self.flip) == cst:
                    rt = ("f", fw)
                    self.notes.append("float return value from the xmm0 transfer (no debug record)")
        if rt == ("i", 0, None):
            hw = self._ret_width_hint(rets)
            if hw:
                rt = ("i", hw, None)
        self.ret_ty = rt
        self.ret_zeroed = rt == ("i", 8, None) and getattr(self, "ret_zeroed", False)
        for e in rets:
            if rt is None:
                e.x["val"] = None
            elif rt[0] == "f":
                e.x["val"] = e.x["xmm0"]
            else:
                e.x["val"] = e.x["rax"]

    def _ret_width_hint(self, rets):
        """Width of the return type from the instructions that leave the value in rax; 0 without evidence.
        Measured with the real compiler (checkpoint 13m): a byte variable is copied with `movzx r32, r8`, so a
        `movzx eax, r8` whose source register already held a zero-extended byte converts nothing: the function
        returns a byte. A write of al alone means the same (a wider type defines all of eax). A 32-bit value that
        is no constant, left in eax without an extension, means a 32-bit type (a wider signed type takes `movsxd`
        or `cdqe`); a call result or parameter that only passes through says nothing."""
        kinds = []
        for e in rets:
            if e.x.get("tail") is None:
                self._ret_kinds(e.x["rax"], set(), kinds)
        ks = set(kinds)
        self.ret_zeroed = "p0" in ks and not ks & {"p8", "p", "d64", "d32"}
        ks = {"p8" if x == "p0" else x for x in ks}
        if "d64" in ks:
            return 0
        if ("z8" in ks or "p8" in ks) and not ks & {"d32", "c"}:
            return 8
        if "d32" in ks and "p8" not in ks and "z8" not in ks:
            return 32
        return 0

    def _ret_kinds(self, v, seen, out):
        if v.id in seen:
            return
        seen.add(v.id)
        ins = self.fn.ins
        if v.op == "part":
            up = core(v.a[1]) if len(v.a) > 1 and v.a[1] is not None else None
            out.append("p" if v.a[0].w != 8 else "p0" if up is not None and up.op == "const" and up.x == 0 else "p8")
        elif v.op == "phi":
            for a in v.a:
                self._ret_kinds(a, seen, out)
        elif v.op == "ret" and v.x == "rax" and self._ret8_call(v):
            # agent 6 (form retbyte, probe a6/pr6.cpp): a call result read as al and returned untouched: the callee
            # returns a byte, and so does this function (an int return of that value needs `xor eax, eax` where the
            # path knows it is 0, a byte return reuses al)
            out.append("p8")
        elif v.op in NOMINAL or v.op == "undef":
            wide = False
            for sv, cw, k in self.sem.copies:
                if cw == 64 and ins[k].ops[0].reg == "rax" and self.strip(sv) is v:
                    wide = True
            out.append("d64" if wide else "n")
        elif v.op == "const":
            out.append("d64" if v.w == 64 and v.x >> 32 else "c")
        elif v.t != "i":
            out.append("d64")
        elif v.op == "zext" and v.a[0].w == 8 and v.w == 32:
            src = self.sem.zxsrc.get(v.ins)
            out.append("z8" if src is not None and ins[v.ins].mn == "movzx" and self._clean8(src, set()) else "a")
        elif v.op == "trunc" and v.w == 32 and v.a[0].op in NOMINAL:
            out.append("d32")
        elif v.w == 32:
            out.append("d32")
        elif v.w == 64:
            out.append("d64")
        else:
            out.append("a")

    def _ret8_call(self, v):
        """the call that made v (rax) is followed, in its block, by a read of al before any other read or write of
        rax / eax / ax"""
        ins = self.fn.ins
        k = v.ins
        if k is None or k not in self.blk_of:
            return False
        end = self.B[self.blk_of[k]].end
        for j in range(k + 1, end):
            x = ins[j]
            if x.mn in ("call", "cdq", "cqo", "cdqe", "cwde", "mul", "div", "idiv"):
                return False
            if any(o.k == "m" and "rax" in (o.base, o.index) for o in x.ops):
                return False
            rr = [o for o in x.ops if o.k == "r" and o.reg == "rax"]
            if rr:
                return x.mn in ("test", "cmp") and rr[0] is x.ops[0] and all(o.w == 8 and not o.hi for o in rr)
        return False

    def _clean8(self, v, seen):
        """the register value is a byte extended with zeros (a byte variable widened where it was defined)"""
        v = self.strip(v)
        if v.id in seen:
            return True
        seen.add(v.id)
        if v.op == "zext":
            return v.a[0].w <= 8
        if v.op == "const" and v.t == "i":
            return v.x < 256
        if v.op == "phi":
            return bool(v.a) and all(self._clean8(a, seen) for a in v.a)
        return False

    def _entry_rax(self, v, seen):
        """the value can be what rax held when the function was entered (directly or through a join)"""
        v = core(v) if v.op != "part" else v
        if v.op == "part":
            return self._entry_rax(v.a[0], seen)
        if v.op == "init":
            return v.x == "rax"
        if v.op == "stk" and v.x == 0:
            return True                                       # `mov rax, rsp` of the prologue
        if v.op == "phi":
            if v.id in seen:
                return False
            seen.add(v.id)
            return any(self._entry_rax(a, seen) for a in v.a)
        return False

    def _garbage_ret(self, e):
        v = core(e.x["rax"]) if e.x["rax"].op != "part" else e.x["rax"]
        return v.op == "init"

    _RAX_IMPLICIT = ("cmpxchg", "mul", "div", "idiv", "cdq", "cqo", "cdqe", "cwde", "cbw", "xadd", "stosd", "stosq",
                     "stosb", "stosw", "scasb")

    def _rax_transfer(self, rets):
        """True when every `ret` (tail jumps aside) is reached with rax written by a non-call instruction that no
        later instruction reads, or with the result of a call still in rax, and at least one is such a write"""
        own = [e for e in rets if e.x.get("tail") is None]
        if not own:
            return False
        hit = 0
        for e in own:
            r = self._rax_written(self.blk_of[e.ins], set())
            if r is None:
                return False
            hit += r
        return hit > 0

    def _xmm0_transfer(self, rets):
        """32 / 64 when every own `ret` is reached with xmm0 written by a non-call instruction after the block's
        last call and not read again (the same width everywhere), else 0"""
        own = [e for e in rets if e.x.get("tail") is None]
        if not own:
            return 0
        ws = set()
        for e in own:
            b = self.blk_of[e.ins]
            seen = set()
            todo = [b]
            while todo:
                bi = todo.pop()
                if bi in seen:
                    continue
                seen.add(bi)
                blk = self.B[bi]
                w = self.sem.writers[bi].get("xmm0")
                calls = [c.ins for c in self.sem.eff[bi] if c.op == "call"]
                if w is not None and (not calls or w > max(calls)):
                    # later reads of xmm0 may only be stores of it (`xorps xmm0, xmm0; movss [r], xmm0`: one 0.0
                    # for a local and the return)
                    if any(self._mentions(self.fn.ins[k], "xmm0") and not (
                            self.fn.ins[k].mn in ("movss", "movsd", "movaps", "movups") and
                            self.fn.ins[k].ops[0].k == "m") for k in range(w + 1, blk.end)):
                        return 0
                    mn = self.fn.ins[w].mn
                    if not mn.startswith(("movs", "cvt", "adds", "subs", "muls", "divs", "sqrts", "mins", "maxs",
                                          "xorps", "movaps")):
                        return 0
                    ws.add(64 if mn.endswith("sd") or mn in ("cvtss2sd", "cvtsi2sd") else 32)
                    continue
                if calls or w is not None or bi == self.fn.blocks[0].idx or not blk.pred:
                    return 0
                if any(self._mentions(self.fn.ins[k], "xmm0") for k in range(blk.start, blk.end)):
                    return 0
                todo += list(blk.pred)
        return ws.pop() if len(ws) == 1 else 0

    def _vector_ret(self, rets):
        """every `ret` is reached with a whole vector in xmm0 that an instruction behind the last call wrote: a result of 16 bytes"""
        own = [e for e in rets if e.x.get("tail") is None]
        for e in own:
            v = core(e.x["xmm0"])
            if v.t != "v" or v.op in ("init", "undef", "call", "phi", "ent"):
                return False
            bi = self.blk_of[e.ins]
            w = self.sem.writers[bi].get("xmm0")
            if w is None or any(c.op == "call" and c.ins > w for c in self.sem.eff[bi]):
                return False
            if any(self._mentions(self.fn.ins[k], "xmm0") for k in range(w + 1, self.B[bi].end)):
                return False
        return bool(own)

    def _mentions(self, x, reg):
        if x.mn.split()[-1] in self._RAX_IMPLICIT and reg == "rax":
            return True
        for o in x.ops:
            if (o.k == "r" and o.reg == reg) or (o.k == "m" and reg in (o.base, o.index)):
                return True
        return False

    def _rax_written(self, b, seen):
        """1: rax is written in block b (or on every way into it) by an instruction after the last call and not
        mentioned again; 0: a call result is left in rax; None: neither"""
        if b in seen:
            return 0
        seen.add(b)
        blk = self.B[b]
        ins = self.fn.ins
        w = self.sem.writers[b].get("rax")
        calls = [e for e in self.sem.eff[b] if e.op == "call" and not e.x.get("tail")]
        if w is not None:
            if ins[w].mn.split()[-1] in ("pop", "xchg") or ins[w].mn == "mov" and ins[w].ops[1].k == "r" and ins[w].ops[1].reg == "rsp" or any(self._mentions(ins[k], "rax") for k in range(w + 1, blk.end)):
                return None
            return 1
        if calls:
            last = max(c.ins for c in calls)
            if any(self._mentions(ins[k], "rax") for k in range(last + 1, blk.end)):
                return None
            return 0
        if any(self._mentions(ins[k], "rax") for k in range(blk.start, blk.end)):
            return None
        if b == self.fn.blocks[0].idx or not blk.pred:
            return None
        out = 0
        for p in blk.pred:
            r = self._rax_written(p, seen)
            if r is None:
                return None
            out |= r
        return out

    # ================================================================== liveness and widths
    def kids(self, u):
        if u.op == "part":
            return u.a[:1]                                 # the value before under the part is not read
        if u.op == "call":
            return list(u.a) + [a[0] for a in u.x.get("args", [])]
        if u.op == "retn":
            return [u.x["val"]] if u.x.get("val") is not None else []
        return u.a

    def _live(self):
        live = {}
        work = []
        for b in self.fn.blocks:
            for e in self.sem.eff[b.idx]:
                work.append(e)
        while work:
            u = work.pop()
            if u.id in live:
                continue
            live[u.id] = u
            for k in self.kids(u):
                if k.id not in live:
                    work.append(k)
        return live

    def _widths(self):
        """effective width of every full-register value (phi, parameter, call result) from the widths it is read
        at; float kind of xmm values; then the final rewrite of the graph"""
        live = self._live()
        users = collections.defaultdict(list)
        for u in live.values():
            for k in self.kids(u):
                users[k.id].append(u)
        W, K = {}, {}
        for v in live.values():
            if v.op == "phi" and v.t == "fl" and not self.opt.get("join"):
                raise Unsupported("flags through a join")
        nom = [v for v in live.values() if v.op in NOMINAL and v.t != "fl"]
        # webs first: phis linked directly share one width
        parent = {}

        def find(i):
            while parent.get(i, i) != i:
                parent[i] = parent.get(parent[i], parent[i])
                i = parent[i]
            return i
        for p in nom:
            if p.op == "phi":
                for a in p.a:
                    if a.op == "phi" and a.id in live:
                        ra, rb = find(p.id), find(a.id)
                        if ra != rb:
                            parent[ra] = rb
        ev = collections.defaultdict(int)
        fk = {}
        fv = set()                                     # webs read as whole 128-bit registers by a packed operation
        for x in nom:
            for u in users[x.id]:
                w = 0
                if u.op == "trunc":
                    w = u.w
                elif u.op == "asf":
                    fk[find(x.id)] = u.x
                    continue
                elif u.op in ("vop", "vint"):
                    sig = u.x[2] if u.op == "vop" else "v"
                    if any(a is x and k == "v" for a, k in zip(u.a, sig)):
                        fv.add(find(x.id))
                    continue
                elif u.op == "vlo":
                    if u.a[1] is x:
                        fk[find(x.id)] = u.x
                    continue                           # as the value before a scalar write: no evidence
                elif u.op == "phi":
                    continue                           # resolved below through the web / operand rule
                elif u.op == "part":
                    w = 0
                elif u.op == "call":
                    for raw, kind, pt in u.x["args"]:
                        if raw is x:
                            if pt and pt[0] == "i":
                                w = max(w, pt[1])
                            elif pt and pt[0] == "p":
                                w = max(w, 64)
                            elif pt and pt[0] == "f":
                                fk[find(x.id)] = "f32" if pt[1] == 32 else "f64"
                    if u.a and u.a[0] is x:
                        w = 64
                elif u.op == "retn":
                    rt = self.ret_ty
                    if rt and rt[0] == "i":
                        w = rt[1]
                    elif rt and rt[0] == "p":
                        w = 64
                    elif rt and rt[0] == "f":
                        fk[find(x.id)] = "f32" if rt[1] == 32 else "f64"
                elif u.op == "store" and u.t == "v":
                    fk.setdefault(find(x.id), "v")
                else:
                    w = 64
                ev[find(x.id)] = max(ev[find(x.id)], w)
        # a register copy is made at the declared width of the value (`mov r32, r32` an int, `mov r64, r64` 64 bits;
        # a byte or word variable is copied with movzx / movsx), whatever its readers use: `x & 1` of an int is
        # `test bl, 1`. Measured with the real compiler, checkpoint 13m.
        for sv, cw, _k in self.sem.copies:
            x = self.strip(sv)
            if x.op in NOMINAL and x.id in live and x.t == "i":
                r = find(x.id)
                if cw > ev[r]:
                    ev[r] = cw
        # the variable a 32-bit register copy, a 32-bit constant load or `lea r32` writes is at least 32 bits wide
        # (a byte / word variable is written with a byte / word move, movzx or movsx): a floor, applied below when
        # the readers alone would make it narrower
        lo32 = set()
        for x in nom:
            if x.op == "phi" and x.t == "i" and isinstance(x.x, tuple) and isinstance(x.x[1], str) and \
                    x.x[0] in self.B and any(self._w32_def(p, x.x[1]) for p in self.B[x.x[0]].pred):
                lo32.add(find(x.id))
        # defaults where nothing reads the value at a known width
        changed = True
        guard = 0
        while changed and guard < 20:
            changed = False
            guard += 1
            for x in nom:
                r = find(x.id)
                if x.t == "v" or r in fk:
                    continue
                w = ev[r]
                if x.op == "phi":
                    # a phi read through other phis only, or wider operands than readers
                    for u in users[x.id]:
                        if u.op == "phi":
                            w = max(w, ev[find(u.id)])
                    if w == 0:
                        for a in x.a:
                            aw = ev[find(a.id)] if a.op in NOMINAL else (a.a[0].w if a.op == "part" else
                                                                         a.w if a.t == "i" else 0)
                            if a.op == "const":
                                aw = 0
                            w = max(w, aw)
                elif x.op == "ret" and w == 0 and self._ret_unknown(x):
                    # the result of a callee whose return type is unknown, read at no known width itself but
                    # joined into variables: the width the caller keeps it at (`mov [m], al` of the variable)
                    for u in users[x.id]:
                        if u.op == "phi":
                            w = max(w, ev[find(u.id)])
                if w > ev[r]:
                    ev[r] = w
                    changed = True
        for x in nom:
            r = find(x.id)
            if r in fv:
                K[x.id] = "v"
                continue
            if r in fk:
                K[x.id] = fk[r]
                continue
            if x.t == "v":
                # an xmm value nobody reads as a scalar: take the kind of a float operand, else 128 bits
                k = "v"
                if x.op == "phi":
                    for a in x.a:
                        if a.t == "f":
                            k = "f32" if a.w == 32 else "f64"
                        elif a.op in ("vlo", "vss") and a.a[-1].t == "f":
                            k = "f32" if a.a[-1].w == 32 else "f64"
                    if any(a.op in ("vop", "movd", "vset1") for a in x.a):
                        k = "v"
                elif x.op == "init" and x.x in ARG_X:
                    i = ARG_X.index(x.x)
                    if i < len(self.params) and self.params[i][1] and self.params[i][1][0] == "f":
                        k = "f32" if self.params[i][1][1] == 32 else "f64"
                elif x.op == "ret":
                    sig = x.a[0].x.get("sig")
                    if sig and sig["ret"] and sig["ret"][0] == "f":
                        k = "f32" if sig["ret"][1] == 32 else "f64"
                if k == "v" and x.op in ("ret", "init"):
                    # read only through a join: the kind of the variable it is assigned to
                    for u in users[x.id]:
                        if u.op == "phi" and fk.get(find(u.id)) in ("f32", "f64") and find(u.id) not in fv:
                            k = fk[find(u.id)]
                K[x.id] = k
                continue
            w = ev[r]
            if x.op == "init":
                pt = self._param_type(x.x)
                if pt and pt[0] == "i":
                    w = max(w, pt[1])
                elif pt and pt[0] == "p":
                    w = 64
            elif x.op == "ret":
                sig = x.a[0].x.get("sig")
                rt = sig["ret"] if sig else ("?",)
                if rt and rt[0] == "i":
                    w = max(w, rt[1])
                elif rt and rt[0] == "p":
                    w = 64
            if r in lo32 and 0 < w < 32:
                w = 32
            W[x.id] = w or 64
        for x in nom:                                  # one width per web
            if x.id in W:
                W[x.id] = max(W[y.id] for y in nom if y.id in W and find(y.id) == find(x.id))
        self.W, self.K = W, K
        self._webroot = find
        # rewrite
        self._f = {}
        for x in nom:
            if x.id in W:
                x.w, x.t = W[x.id], "i"
            elif x.id in K:
                if K[x.id] == "v":
                    x.w, x.t = 128, "v"
                else:
                    x.w, x.t = (32 if K[x.id] == "f32" else 64), "f"
        for b in self.fn.blocks:
            for e in self.sem.eff[b.idx]:
                self.F(e)
                if e.op == "call":
                    for a in e.x["args"]:
                        a[0] = self._fit_arg(self.F(a[0]) if a[0].op != "part" else a[0], a)
                elif e.op == "retn" and e.x.get("val") is not None:
                    e.x["val"] = self._fit_ret(e.x["val"])
        self._reread_tests()
        self.live = self._live()

    @staticmethod
    def _ret_unknown(x):
        """the call of result x has no known integer / pointer / float return type"""
        c = x.a[0] if x.a else None
        sig = c.x.get("sig") if c is not None and isinstance(c.x, dict) else None
        rt = sig["ret"] if sig else ("?",)
        return not rt or rt[0] not in ("i", "p", "f")

    def _w32_def(self, b, loc):
        """is the value of register loc at the end of block b written by `mov r32, r32`, `mov r32, imm` or
        `lea r32, [..]` (the last write on the way, through blocks with one predecessor)"""
        seen = set()
        while b not in seen:
            seen.add(b)
            k = self.sem.writers.get(b, {}).get(loc)
            if k is None:
                blk = self.B.get(b)
                if blk is None or len(blk.pred) != 1:
                    return False
                b = blk.pred[0]
                continue
            if not isinstance(k, int) or k >= len(self.fn.ins):
                return False
            x = self.fn.ins[k]
            if not x.ops or x.ops[0].k != "r" or x.ops[0].w != 32:
                return False
            if x.mn == "mov" and len(x.ops) == 2 and x.ops[1].k in ("r", "i") and \
                    not (x.ops[1].k == "r" and x.ops[1].w != 32):
                return True
            return x.mn == "lea"
        return False

    def _reread_tests(self):
        """A second `test r, r` on a loaded value, where the first test has already settled the outcome, is in the
        game only when the source read the memory again into another variable and an interlocked operation or a
        call lies between the two tests (compiled probes t_reload / t_expr / t_field / t_call keep both tests;
        a copy of the variable, no write between, or a plain store between fold the second one). Read back as
        two tests of one variable the compiler folds the second. So the second test gets its own read of the
        same address at the head of its block.  site ("reread", ins of the second test): keep the one variable."""
        self._force_named = set()
        B = {b.idx: b for b in self.fn.blocks}

        def test_of(b):
            if b.term != "jcc":
                return None
            e = next((e for e in self.sem.eff[b.idx] if e.op == "jcc"), None)
            c = e.a[0] if e is not None else None
            if c is None or c.op != "cond" or c.x not in ("e", "ne"):
                return None
            f = c.a[0]
            if f.op != "flags" or f.x != "test" or len(f.a) != 2 or f.a[0] is not f.a[1]:
                return None
            return c, f

        for b in self.fn.blocks:
            t1 = test_of(b)
            if t1 is None:
                continue
            v = t1[1].a[0]
            if v.op != "load" or v.t != "i" or v.w != 64 or v.a[0].op != "ea":
                continue
            b2 = B[b.succ[1] if t1[0].x == "e" else b.succ[0]]         # where the value is not zero
            if len(b2.pred) != 1 or b2.idx == b.idx:
                continue
            t2 = test_of(b2)
            if t2 is None or t2[1].a[0] is not v:
                continue
            if not any(e.op in ("ilock", "call") for e in self.sem.eff[b2.idx]):
                continue
            key = ("reread", t2[1].ins)
            self.sites[key] = "second test of the value loaded at ins %s" % (v.ins,)
            if key in self.flip:
                continue
            a = v.a[0]
            a2 = V("ea", a.a, a.w, a.t, a.x, b2.start)
            n = V("load", [a2], v.w, v.t, v.x, b2.start)
            t2[1].a = [n, n]
            self._force_named.add(n.id)
            self.notes.append("second test at ins %s reads the memory again (the game keeps a test the first "
                              "one settles)" % (t2[1].ins,))

    def _param_type(self, loc):
        if isinstance(loc, tuple):
            i = 4 + (loc[1] - 0x28) // 8
        elif loc in ARG_G:
            i = ARG_G.index(loc)
        elif loc in ARG_X:
            i = ARG_X.index(loc)
        else:
            return None
        return self.params[i][1] if i < len(self.params) else None

    def fit(self, v, w):
        """a raw location value (phi operand, argument, return value) as a value of w bits"""
        if v.op == "pw":
            v = v.a[0]
        if v.op == "part":
            small, old = v.a[0], v.a[1]
            small = self.F(small)
            if w <= small.w:
                return trunc(small, w)
            if is_const(old, 0):
                return zext(small, w)
            return small                                   # the upper bits are not part of the value
        if v.t != "i":
            return v
        if v.w == w:
            return v
        if v.w > w:
            return trunc(v, w)
        if v.op == "const":
            return const(v.x, w, v.ins)
        if v.w == 32:
            return zext(v, w, None, True)
        return v

    def _fit_arg(self, v, a):
        kind, pt = a[1], a[2]
        if kind == "x":
            if v.t == "v" and v.op == "fconst":
                w = pt[1] if pt and pt[0] == "f" else 32
                return V("fconst", (), w, "f", (v.x[0][:w // 8], v.x[1]), v.ins)
            if v.t == "v" and v.op in ("vlo", "vss", "vop", "movd", "vset1"):
                return self.scalar_of(v, "f64" if pt and pt[0] == "f" and pt[1] == 64 else "f32")
            return v
        if v.op == "part":
            v2 = self.fit(v, v.a[0].w)
            return v2
        if pt and pt[0] == "i" and v.t == "i":
            if v.w >= pt[1]:
                return self.fit(v, pt[1])
            return v
        if pt and pt[0] == "p" and v.t == "i":
            return self.fit(v, 64)
        return v

    def _fit_ret(self, v):
        rt = self.ret_ty
        v = self.F(v) if v.op != "part" else v
        if rt[0] == "f":
            if v.op == "fconst" and v.t == "v":
                return V("fconst", (), rt[1], "f", (v.x[0][:rt[1] // 8], v.x[1]), v.ins)
            if v.t == "v" and v.op in ("vlo", "vss", "vop", "movd", "vset1"):
                return self.scalar_of(v, "f32" if rt[1] == 32 else "f64")
            return v
        if rt[0] == "p":
            return self.fit(v, 64)
        if rt[1]:
            return self.fit(v, rt[1])
        if v.op == "part":
            return self.fit(v, v.a[0].w)
        return v

    def F(self, v):
        r = self._f.get(v.id)
        if r is not None:
            return r
        self._f[v.id] = v
        op = v.op
        r = v
        if op == "phi":
            v.a = [self._fiti(self.F(a) if a.op != "part" else a, v) if v.t == "i" else self._fitx(self.F(a), v)
                   for a in v.a]
        elif op == "trunc":
            x = self.F(v.a[0])
            if x.t != "i":
                r = self.refuse("integer read of a float value", v.w, "i", v)
            elif x.w == v.w:
                r = x
            elif x.w > v.w:
                r = trunc(x, v.w)
            elif x.w == 32:
                r = zext(x, v.w, None, True)
            else:
                r = x
        elif op == "asf":
            x = self.F(v.a[0])
            if x.t == "f" and x.w == v.w:
                r = x
            elif x.op == "fconst":
                r = V("fconst", (), v.w, "f", (x.x[0][:v.w // 8], x.x[1]), x.ins)
            elif x.t == "v":
                r = self.vlow(x, v.x)                      # a value used as a whole register and as its low float
            else:
                r = self.refuse("xmm value read as float and as something else", v.w, "f", v)
        elif op == "part":
            v.a = [self.F(a) if a.op != "part" else a for a in v.a[:1]] + v.a[1:]
        elif op == "pw":
            r = self.refuse("partial register value read wider", v.w, "i", v)
        else:
            v.a = [self.F(a) if a.op != "part" else self.fit(a, a.a[0].w) for a in v.a]
            if op in ("vop", "vint"):
                sig = v.x[2] if op == "vop" else "v"
                raw = list(v.a)
                v.a = [self.vec(a) if k == "v" else a for a, k in zip(v.a, sig)]
                if op == "vop" and v.x[0] == "_mm_shuffle_ps" and v.x[1] == 0 and raw[0] is raw[1]:
                    # one float in all four elements. Measured with the compiler: _mm_set1_ps(x) is `movss d, x;
                    # shufps d, d, 0` for x in memory or in a register; _mm_set_ss(x) + shuffle of a register x
                    # is `movaps d, x; shufps d, d, 0`
                    x0 = raw[0]
                    if x0.op == "vlo" and x0.a[1].t == "f" and x0.a[1].w == 32:
                        r = V("vset1", [x0.a[1]], 128, "v", None, v.ins)
                    elif x0.op == "vss" and x0.a[0].op in ("load", "ibits") and x0.a[0].w == 32:
                        r = V("vset1", [x0.a[0]], 128, "v", None, v.ins)
            elif op == "store" and v.t == "v":
                v.a[1] = self.vec(v.a[1])
            elif op == "vlo":
                c = self.vec(v.a[0])
                if c.op in ("vss", "undef") or (c.op == "fconst" and c.x[0] == b"\0" * 16):
                    r = V("vss", [v.a[1]], 128, "v", v.x, v.ins)
                else:
                    v.a[0] = c.a[0] if c.op == "vlo" else c
            elif op == "vlow":
                if v.a[0].t == "f":
                    r = v.a[0]
            if op == "zext":
                x = v.a[0]
                if x.op == "zext" and v.x == "imp" and x.x != "imp":
                    r = v                                  # the 64-bit read of a movzx result stays one value
                else:
                    r = x if x.w == v.w else (zext(x, v.w, v.ins, v.x == "imp") if x.op in ("const", "zext") else v)
            elif op == "sext":
                x = v.a[0]
                r = x if x.w == v.w else (sext(x, v.w, v.ins) if x.op in ("const", "sext") else v)
        self._f[v.id] = r
        return r

    def _fitx(self, a, phi):
        if a.op == "fconst" and phi.t == "f" and (a.t != "f" or a.w != phi.w):
            return V("fconst", (), phi.w, "f", (a.x[0][:phi.w // 8], a.x[1]), a.ins)
        if phi.t == "f" and a.t == "v":
            return self.scalar_of(a, "f32" if phi.w == 32 else "f64")
        if phi.t == "f" and a.t == "i" and a.op not in NOMINAL and a.op != "part":
            # the variable's memory was written through an integer pointer on this path (`mov [f], eax` on one
            # path, `movss [f], xmm` on the other, `movss xmm, [f]` after the join): the same cell as a read of
            # the integer in the block of the store
            x = trunc(a, phi.w) if a.w > phi.w else a
            if x.w != phi.w:
                return self.refuse("integer read as a wider float", phi.w, "f", a)
            return V("ibits", [self.cell(x, None)], phi.w, "f", None, a.ins)
        if phi.t == "v" and a.t == "f":
            return self.vec(a)
        return a

    def _fiti(self, a, phi):
        if a.t == "f" and a.op not in NOMINAL and a.w == phi.w:
            return V("fbits", [self.cell(a, None)], phi.w, "i", "mem", a.ins)      # the reverse of _fitx
        return self.fit(a, phi.w)

    # ================================================================== analysis: uses, symbols, statements
    def nameable(self, v):
        return v.op not in LEAF and v.op not in ("flags", "store", "jcc", "switch", "retn", "call", "part", "trunc",
                                                 "asf", "vlow", "repstr") \
            and not (v.op == "zext" and v.x == "imp") and v.t != "fl" and not (v.op == "intrin" and v.w == 0)

    def ckids(self, u):
        """core values an expression node reads (flags are transparent: a condition reads the compared values)"""
        out = []
        for k in self.kids(u):
            if k.op == "flags":
                out += [core(a) for a in self._flag_args(k)]
            else:
                out.append(core(k))
        return out

    def _flag_args(self, f):
        if f.x == "cmp" and len(f.a) == 3:
            return f.a[:2] if not self._res_live(f) else [f.a[2]]
        return f.a

    def _res_live(self, f):
        """True when the result of the sub / dec that set these flags is used as a value too (then the test reads
        that value); decided once per flags node"""
        r = self._resl.get(f.id)
        if r is None:
            r = False
            res = f.a[2]
            for u in self._users.get(res.id, ()):
                if u is not f and u.op != "flags":
                    r = True
            self._resl[f.id] = r
        return r

    def _analyze(self):
        fn = self.fn
        live = self.live
        self._resl = {}
        self._users = collections.defaultdict(list)
        for u in live.values():
            for k in self.kids(u):
                self._users[k.id].append(u)
        # a return block that only returns: its merged value is one `return x;` per path, not a variable
        self.retphi = {}
        if self.opt["returns"] == "multi" and self.ret_ty is not None:
            for b in fn.blocks:
                if not self.is_pure_ret(b):
                    continue
                e = self._retn(b)
                val = e.x.get("val")
                c = core(val) if val is not None else None
                if c is not None and c.op == "phi" and c.x[0] == b.idx:
                    us = [u for u in self._users.get(c.id, ()) if u.id in live]
                    if all(u is e or (u.op in ("trunc", "zext", "asf") and all(
                            w is e for w in self._users.get(u.id, ()) if w.id in live)) for u in us):
                        self.retphi[b.idx] = c
        rp = {p.id for p in self.retphi.values()}
        # webs: phis linked directly are one variable
        self.web = {}
        webs = collections.OrderedDict()
        for p in sorted((v for v in live.values() if v.op == "phi" and v.id not in rp),
                        key=lambda v: (self.B[v.x[0]].start, str(v.x[1]))):
            r = self._webroot(p.id)
            webs.setdefault(r, []).append(p)
            self.web[p.id] = r
        self.webs = webs
        for p in live.values():
            if p.op == "phi" and p.t == "fl":
                raise Unsupported("flags through a join")
            if p.op in ("tlsarr", "tlsptr", "tlsblk"):
                raise Unsupported("thread-local block used as a value")
        self._lcopy = self._lost_copies()
        self.xrep = set()                # ids of values written out at each use across blocks (site xrepeat)
        self.named = set()               # ids of values that get their own local
        self.bound = {}                  # value id -> web root: the value's definition is an assignment to the web
        self.temp_phi = set()
        self.named |= self._ghost_named()
        self.named |= self._force_named
        self.named |= {v.id for v in live.values() if v.op == "cell"}
        self.named |= self._addneg_names()
        self.named |= self._ringmask_names()
        self._nulltest = self._nulltest_vals()
        self.named |= self._lcopy
        self._lpos = self._early_loads()
        for _it in range(40):
            self._build_items()
            if not self._validate():
                break
        else:
            raise Unsupported("naming did not settle")
        for d in self.sw_fold:                               # evaluated ahead of the bound check in our text
            for it in self.items[d]:
                if it["k"] != "asg" and self._reads_memory(self._root_value(it), 0):
                    raise Unsupported("load between a switch bound check and its jump")
        self._reorder()
        self.ret_init = self.ret_init_blocks = None
        if self.xret is not None:
            self._merge_init()

    def _lost_copies(self):
        """agent 5 (census 0x141d4ecc0): a joined variable (web) holds the value of its phi p only until the web is
        assigned again; a use of p in a block that every path reaches through another join q of the same web (q
        dominated by p's block) sees the new value in the printed text, while the bytes still read p's value (a copy
        the compiler kept, `mov rcx, rax` at the loop top). Printing the web there computes another program. Such
        uses read a copy of p made where p is defined (`t = v;` at the top of p's block). Site "lostcopy" (key = the
        first ins of p's block): no copy. -> ids of the copies (named)"""
        out = set()
        idom = self._idoms()
        for r, ps in self.webs.items():
            if len(ps) < 2:
                continue
            for p in ps:
                bp = p.x[0]
                qs = [q.x[0] for q in ps if q is not p and q.x[0] != bp and self._dominates(idom, bp, q.x[0])]
                if not qs:
                    continue

                def late(blk):
                    return blk != bp and any(self._dominates(idom, qb, blk) for qb in qs)
                hits = []
                for u in list(self._users.get(p.id, ())):
                    if u.id not in self.live or any(h[0] is u for h in hits):
                        continue
                    if u.op == "phi":
                        if self.web.get(u.id) == r:
                            continue
                        js = [j for j, o in enumerate(u.a) if o is p and late(self.B[u.x[0]].pred[j])]
                        if js:
                            hits.append((u, js))
                    else:
                        ub = self.blk_of.get(u.ins)
                        if ub is not None and late(ub) and any(a is p for a in u.a):
                            hits.append((u, None))
                if not hits:
                    continue
                key = ("lostcopy", self.B[bp].start)
                self.sites[key] = "uses of a joined variable's old value behind a later join: a copy made at ins %d" % (
                    self.B[bp].start)
                if key in self.flip:
                    continue
                c = V("cell", [p], p.w, p.t, None, self.B[bp].start)
                self.live[c.id] = c
                self._users[p.id].append(c)
                for u, js in hits:
                    if js is None:
                        u.a = [c if a is p else a for a in u.a]
                    else:
                        for j in js:
                            u.a[j] = c
                    self._users[c.id].append(u)
                    if not any(a is p for a in u.a):
                        self._users[p.id] = [w for w in self._users[p.id] if w is not u]
                out.add(c.id)
        return out

    def _addneg_names(self):
        """agent 5 (census t41c / m41b, probes scratch a5/m1-m3.cpp): the compiler writes `v - C` (C > 0, integer)
        as `add r, -C` when v is a variable (a named local or a parameter) and as `sub r, C` when v is an
        expression temporary (pointer arithmetic and its own range tests are `sub` either way). So the computed
        operand of a two-address `add r, imm` with a negative immediate was held in a variable: it is named.
        Site "addneg" (key = ins of the add): the operand written inline."""
        out = set()
        for v in list(self.live.values()):
            if v.op != "add" or v.ins is None or len(v.a) != 2 or core(v.a[1]).op != "const" or v.t not in ("i", "p"):
                continue
            x = self.fn.ins[v.ins]
            if x.mn != "add" or len(x.ops) != 2 or x.ops[0].k != "r" or x.ops[1].k != "i" or x.ops[0].w not in (32, 64):
                continue
            w = x.ops[0].w
            iv = x.ops[1].val & ((1 << w) - 1)
            if not iv >> (w - 1) & 1:
                continue
            u = core(v.a[0])
            if u.op in LEAF or u.id not in self.live or not self.nameable(u) or u.id in self._force_named:
                continue
            key = ("addneg", v.ins)
            self.sites[key] = "add of a negative immediate at ins %d: its operand is a variable (or inline)" % v.ins
            if key not in self.flip:
                out.add(u.id)
        return out

    def _nulltest_vals(self):
        """agent 6 (form nulltest, probe a6/pr12.cpp): the compiler drops `if (p != 0)` when p is a variable it has
        already dereferenced (`v = a + 8; *(T *)v = 1; if (v != 0)` loses the test), and keeps it when the
        dereference wrote the address out (`*(T *)(a + 8) = 1`) or went through an inlined helper. So a
        `test r, r; je / jne` of a computed pointer that an earlier load or store used as its address means the
        source's dereferences did not go through the tested variable: those addresses are printed as the
        pointer's expression (rcemit.lval). -> value ids"""
        tests = []
        for b in self.fn.blocks:
            for e in self.sem.eff[b.idx]:
                if e.op != "jcc" or not e.a:
                    continue
                c = e.a[0]
                f = c.a[0] if c.a else None
                if c.x not in ("e", "ne") or f is None or f.op != "flags" or f.x != "test" or len(f.a) != 2 or \
                        f.a[0] is not f.a[1]:
                    continue
                p = core(f.a[0])
                if p.op in ("add", "ea") and p.w == 64 and p.t == "i" and p.id in self.live:
                    tests.append((p, f.ins))
        if not tests:
            return set()
        acc = collections.defaultdict(list)

        def base_of(a):
            a = core(a)
            if a.op == "ea" and a.x[0] and a.a:
                return core(a.a[0])
            return a
        for b in self.fn.blocks:
            for e in self.sem.eff[b.idx]:
                if e.op == "store" and e.a and e.ins is not None:
                    acc[base_of(e.a[0]).id].append(e.ins)
        for v in self.live.values():
            if v.op == "load" and v.a and v.ins is not None:
                acc[base_of(v.a[0]).id].append(v.ins)
        out = set()
        for p, k in tests:
            if k is None or not any(i < k for i in acc.get(p.id, ())):
                continue
            key = ("nulltest", k)
            self.sites[key] = "null test at ins %d of a pointer dereferenced before: addresses written out, or the variable" % k
            self.site_pos[key] = [k] + [i for i in acc.get(p.id, ()) if i < k]
            if key not in self.flip:
                out.add(p.id)
        return out

    def _ringmask_names(self):
        """agent 6 (form ringmask, probes a6/pr1.cpp pr2.cpp pr9.cpp): `(x + C) & M` with M = 2^k - 1 and
        (M + 1) / 2 <= C <= M is rewritten by the compiler as `(x - (M + 1 - C)) & M` (`dec`, `sub`), through a
        named variable and an inlined helper alike; only a select of the variable hides the add from the mask:
        `t = x + C; (t & M ? t : t) & M` keeps `add r, C; and r, M`. So `add r32, C` followed by `and r32, M` in the
        bytes is that form: the add is named and the and is printed with the select (rcemit.ex)."""
        out = set()
        self._ringmask = set()
        for v in list(self.live.values()):
            if v.op != "and" or len(v.a) != 2 or core(v.a[1]).op != "const" or v.w != 32:
                continue
            m = core(v.a[1]).x & 0xffffffff
            if m < 3 or m & (m + 1):
                continue
            u = core(v.a[0])
            if u.op != "add" or len(u.a) != 2 or core(u.a[1]).op != "const" or u.ins is None or \
                    u.id not in self.live or not self.nameable(u):
                continue
            c = core(u.a[1]).x & 0xffffffff
            x = self.fn.ins[u.ins]
            if x.mn != "add" or len(x.ops) != 2 or x.ops[1].k != "i" or not (m + 1) // 2 <= c <= m:
                continue
            out.add(u.id)
            self._ringmask.add(v.id)
        return out

    _VOLATILE = ("rax", "rcx", "rdx", "r8", "r9", "r10", "r11")

    @staticmethod
    def _rd(x, reg):
        """instruction x reads register reg (explicit operands; the destination of a plain move / lea excluded)"""
        for j, o in enumerate(x.ops):
            if o.k == "m" and reg in (o.base, o.index):
                return True
            if o.k == "r" and o.reg == reg and not (j == 0 and x.mn in ("mov", "lea", "movzx", "movsx", "movsxd")):
                return True
        return False

    def _early_loads(self):
        """agent 5 (census t41c / m41b template A; probes scratch a5/h1.cpp S1, h2.cpp): registers are given in the
        statement order of the source, the scheduler moves instructions afterwards. A load through the parameter
        register P (its last read) followed by a load of a global into another volatile register R2 whose value
        later moves into P (`lea P, [R2+c]` / `mov P, R2`, no call between): had the source read the global after
        the dereference, P would have been free and the global would sit in P itself. So the global's load is the
        earlier statement. -> {value id of the global load: statement position}. Site "ldorder" (key = ins of
        the global load): the byte order."""
        out = {}
        ins = self.fn.ins
        loads = {v.ins: v for v in self.live.values() if v.op == "load" and v.ins is not None}
        for b in self.fn.blocks:
            for k1 in range(b.start, b.end - 1):
                k2 = k1 + 1
                x1, x2 = ins[k1], ins[k2]
                if x1.mn != "mov" or x2.mn != "mov" or len(x1.ops) != 2 or len(x2.ops) != 2:
                    continue
                if x1.ops[0].k != "r" or x1.ops[1].k != "m" or x2.ops[0].k != "r" or x2.ops[1].k != "m":
                    continue
                p = x1.ops[1].base
                if p is None or p in ("rsp", "rip", "rbp") or x1.ops[1].index is not None:
                    continue
                r2 = x2.ops[0].reg
                if x2.ops[1].base not in (None, "rip") or x2.ops[1].index is not None or r2 == p or \
                        r2 == x1.ops[0].reg or r2 not in self._VOLATILE or x2.ops[0].w != 64 or k2 not in loads:
                    continue
                ok = False
                for k in range(k2 + 1, len(ins)):
                    x = ins[k]
                    if x.mn.startswith(("call", "ret", "jmp")) and k != k2:
                        if not x.mn.startswith("jmp") or x.ops and x.ops[0].k != "i":
                            break
                    w0 = x.ops[0] if x.ops else None
                    if w0 is not None and w0.k == "r" and w0.reg == p and x.mn in ("mov", "lea"):
                        ok = self._rd(x, r2) and not self._rd(x, p)
                        break
                    if self._rd(x, p) or (w0 is not None and w0.k == "r" and w0.reg in (p, r2)):
                        break
                if not ok:
                    continue
                key = ("ldorder", k2)
                self.sites[key] = "global load at ins %d after a load through %s: earlier statement (or byte order)" % (
                    k2, p)
                if key not in self.flip:
                    out[loads[k2].id] = k1 - 0.5
        return out

    def _merge_init(self):
        """returns=merged: `T r = c0; ... return r;`. The return paths that only set the result to one constant
        (a block whose one statement is `r = c0;` and that goes on to the exit) lose that statement; r is set to
        c0 once at the top instead, and the emptied blocks drop out of the structure (rcflow._exit_thru), so the
        early exits nest as `if` bodies. c0 is the constant most such paths leave. Only when no other write of r
        can reach one of those blocks (r still holds c0 there)"""
        X = self.B[self.xret]
        e = self._retn(X)
        val = e.x.get("val") if e is not None else None
        p = core(val) if val is not None else None
        if p is None or p.op != "phi" or p.x[0] != X.idx:
            return
        r = self.web.get(p.id)
        if r is None:
            return
        cands = collections.OrderedDict()
        for q in X.pred:
            its = self.items.get(q)
            if not its or len(its) != 1:
                continue
            it = its[0]
            c = core(it["v"]) if it["k"] == "asg" else None
            if c is None or it["web"] != r or it["phi"] is not p or c.op != "const" or q == self.fn.blocks[0].idx:
                continue
            cands.setdefault((c.t, c.w, c.x), []).append(q)
        if not cands:
            return
        key = max(cands, key=lambda k: len(cands[k]))       # ties: the first in layout order
        chosen = set(cands[key])
        writers = set()
        for bi, its in self.items.items():
            for it in its:
                if it["k"] == "asg" and it["web"] == r and bi not in chosen:
                    writers.add(bi)
                elif it["k"] == "def" and self.bound.get(it["v"].id) == r:
                    writers.add(bi)
                elif it["k"] == "eff" and it.get("lhs") is not None and self.bound.get(it["lhs"].id) == r:
                    writers.add(bi)
        seen, work = set(), list(writers)
        while work:                                          # does another write of r reach a chosen block?
            bi = work.pop()
            for s in self.B[bi].succ:
                if s in chosen:
                    return
                if s not in seen:
                    seen.add(s)
                    work.append(s)
        self.ret_init = self.items[min(chosen, key=lambda q: self.B[q].start)][0]
        self.ret_init_blocks = {q: self.items[q] for q in chosen}   # rcflow.text restores them when one of the
        for q in chosen:                                            # emptied blocks cannot leave the structure
            self.items[q] = []

    def _reads_memory(self, v, depth):
        if v is None or depth > 40:
            return v is not None
        if v.op in ("load", "call", "ret", "ilock", "store"):
            return True
        return any(self._reads_memory(k, depth + 1) for k in self.kids(v) if k.id not in self.named)

    # ---- ghost locals: a named local that no instruction references still takes a parameter home slot
    def _ghost_slots(self):
        """number of home slots that the game leaves unused although it uses space that comes later in the
        compiler's allocation order: a local that no instruction references sits there.
        Measured with the oracle (rc_plan, Rules): locals go to the home slots beyond the declared parameters
        first, then to the frame; a local that is stored before its address escapes may be overlaid on the home
        of a declared parameter that is large enough (StackPack::ColorStackElements); MdmCalculateFrameInfo /
        SavePushCallees then give the free home slots to the register saves in ascending order."""
        sem = self.sem
        used = set()
        spans = [(off, off + max(n, 1)) for off, n, _kind, _k in sem.acc] + [(o[0], o[1]) for o in sem.objs]
        spans += [(off, off + 8) for off in list(sem.saves) + list(sem.homes)]
        for lo, hi in spans:
            for s in range(4):
                if lo < 16 + 8 * s and hi > 8 + 8 * s:
                    used.add(s)
        save_slots = {(off - 8) // 8 for off in sem.saves if 8 <= off < 40}
        psize = []
        for _kind, ty, _n in self.params[:4]:
            wide = ty is None or ty[0] in ("p", "?") or (len(ty) > 1 and ty[1] == 64)
            psize.append(8 if wide else 4)
        frame_any, frame_def = [], []          # sizes of small locals in the frame / outside the parameter homes
        for o in sem.objs:
            if o[1] - o[0] > 8 or (o[0] >= 8 and (o[0] - 8) // 8 < len(psize)):
                continue
            if o[1] <= 0:
                frame_any.append(o[1] - o[0])
            first = [a for a in sem.acc if o[0] <= a[0] < o[1]]
            if first and min(first, key=lambda a: a[3])[2] == "w":
                frame_def.append(o[1] - o[0])
        n = 0
        for s in range(4):
            if s in used:
                continue
            if any(j > s for j in save_slots):
                n += 1
            elif s >= len(psize) and frame_any:
                n += 1
            elif s < len(psize) and any(sz <= psize[s] for sz in frame_def):
                n += 1
        return n

    def _ghost_named(self):
        """ids of the flag-only interlocked increments / decrements whose result the source kept in a named local:
        `long c = _InterlockedDecrement(p); if (c == 0)`. The code is the same `lock dec; jne` as for the direct
        test, but the local keeps a stack home (see _ghost_slots). Site dimension "ilockname"."""
        cand = []
        for b in self.fn.blocks:
            for e in self.sem.eff[b.idx]:
                if e.op == "ilock" and e.x in ("dec", "inc") and e.id in self.live:
                    us = [u for u in self._users.get(e.id, ()) if u.id in self.live]
                    if us and all(u.op == "flags" for u in us):
                        cand.append(e)
        if not cand:
            return set()
        n = 0 if self.opt["ilockname"] == "never" else self._ghost_slots()
        if n:
            self.notes.append("%d unreferenced parameter home slot(s): named interlocked result" % n)
        out = set()
        for i, e in enumerate(cand):
            key = ("ilockname", e.ins)
            self.sites[key] = "result of the interlocked %s at ins %d: named local or direct test" % (e.x, e.ins)
            on = i < n
            if key in self.flip:
                on = not on
            if on:
                out.add(e.id)
        return out

    def find_writer(self, b, loc, seen=None):
        seen = seen or set()
        while b not in seen:
            seen.add(b)
            w = self.sem.writers[b].get(loc)
            if w is None and loc in ("rax", "xmm0"):
                # a call writes its result register: the table drops rax / xmm0 at every call (clobbered), so
                # without this the search ran past the call to an older write further up (2026-12-22: the value
                # `x = f();` of a single-exit function was assigned above the call)
                cs = [e.ins for e in self.sem.eff[b] if e.op == "call" and not e.x.get("tail")]
                if cs:
                    w = max(cs)
            if w is not None:
                return b, w
            blk = self.B[b]
            if b == self.fn.blocks[0].idx or len(blk.pred) != 1:
                return None
            b = blk.pred[0]
        return None

    def _uses(self):
        """use sites of core values: value id -> [(user node, block idx, position)]"""
        uses = collections.defaultdict(list)
        for u in self.live.values():
            if u.op in ("trunc", "asf", "flags", "part") or (u.op == "zext" and u.x == "imp"):
                continue
            if u.op == "phi":
                continue                                   # phi operands are assignment statements (below)
            blk = self.blk_of.get(u.ins) if u.ins is not None else None
            for k in self.ckids(u):
                uses[k.id].append((u, blk, u.ins))
        return uses

    def _build_items(self):
        fn = self.fn
        uses = self._uses()
        # assignments of phi operands
        asg = collections.defaultdict(list)
        self.bound = {}
        raw = []                                           # (block, pos, web, operand, phi, pred, writer located)
        for r, ps in self.webs.items():
            for p in ps:
                blk = self.B[p.x[0]]
                for j, o in enumerate(p.a):
                    if o.op == "phi" and self.web.get(o.id) == r and o.id not in self.temp_phi:
                        continue
                    if o.op == "undef":
                        continue
                    pj = blk.pred[j]
                    wr = self.find_writer(pj, p.x[1])
                    c = core(o)
                    if self.bound.get(c.id) == r:
                        continue
                    if wr is not None:
                        bw, iw = wr
                    else:
                        bw, iw = pj, None
                    if c is o and self.nameable(c) and c.ins is not None and c.ins == iw and c.id not in self.bound \
                            and ("unbind", c.id) not in self.named:
                        self.bound[c.id] = r
                        continue
                    pos = iw if iw is not None else self.B[bw].end - 0.5
                    raw.append((bw, pos, r, o, p, pj, iw is not None))
        # one constant reaching a variable over several edges is assigned once: the game has one instruction for
        # it (`xor ebx, ebx` at the top), not one per path into the join. The edges whose writer was not found
        # (the path runs through a join) carry the very same value node: where the located assignment dominates
        # them the variable still holds it (a write in between would have made another node)
        located = {}

        def ckey(r, c):                                    # one constant of one instruction, whatever node carries it
            return (r, c.ins, c.x) if c.op == "const" and c.ins is not None else None
        for bw, pos, r, o, p, pj, loc in raw:
            if loc and ckey(r, core(o)) is not None:
                located.setdefault(ckey(r, core(o)), (bw, pos))
        idom = self._idoms()

        def dominated(a, b):
            n = 0
            while b != a and idom.get(b, b) != b and n < 10000:
                b = idom[b]
                n += 1
            return b == a
        once = set()
        raw = self._asg_top(raw, idom)
        for bw, pos, r, o, p, pj, loc in raw:
            c = core(o)
            ck = ckey(r, c)
            at = located.get(ck) if ck is not None else None
            if at is not None:
                key = ("asgonce", int(at[1]))
                self.sites[key] = "constant %s reaching variable over several edges at ins %d: one assignment" % (
                    c.x, int(at[1]))
                if ASG_ONCE != (key in self.flip):
                    if loc:
                        if (ck, pos) in once:
                            continue
                        once.add((ck, pos))
                    elif dominated(at[0], pj):
                        continue
            if c.op == "const" and loc and pos < self.B[bw].end - 1:
                # site "asglate" (agent 4, census 0x141dbcc70): a constant the compiler scheduled early is the
                # block's last statement in the source (`u = n++; i = 0;`)
                key = ("asglate", int(pos))
                self.sites[key] = "constant assignment at ins %d: where it stands, or at the end of its block" % int(pos)
                if key in self.flip:
                    pos = self.B[bw].end - 0.5
            asg[bw].append((pos, r, o, p, pj))
            uses[c.id].append((p, bw, pos))
        for bi, p in self.retphi.items():                   # a returned value is used at the end of its path
            blk = self.B[bi]
            for j, o in enumerate(p.a):
                if o.op != "undef":
                    uses[core(o).id].append((self._retn(blk), blk.pred[j], self.B[blk.pred[j]].end - 0.25))
        self.uses = uses
        # named values
        for vid, us in uses.items():
            v = self.live.get(vid)
            if v is None or not self.nameable(v) or vid in self.bound:
                continue
            if vid in self.named:
                continue
            vb = self.blk_of.get(v.ins)
            if len(us) >= 2 or any(ub != vb for _u, ub, _p in us):
                if len(us) >= 2 and self._repeatable(v, us):
                    continue
                if any(ub != vb for _u, ub, _p in us) and (len(us) >= 2 or self._reads_memory(v, 0)) and \
                        self._xrepeat(v, us):
                    continue
                self.named.add(vid)
        # values that continue the variable they are computed from (`x = x & m`), in instruction order
        phi_ops = {core(o).id for ps in self.webs.values() for p in ps for o in p.a}
        for vid in sorted((i for i in self.named if not isinstance(i, tuple) and i in self.live),
                          key=lambda i: (self.live[i].ins or 0, i)):
            r = self._inplace_web(self.live[vid], uses, phi_ops)
            if r is not None:
                self.named.discard(vid)
                self.bound[vid] = r
        # statement items per block
        items = {}
        for b in fn.blocks:
            its = []
            seen_def = set()
            for e in self.sem.eff[b.idx]:
                if e.op in ("jcc", "retn", "switch"):
                    continue
                its.append({"pos": e.ins, "k": "eff", "e": e})
            for vid in list(self.named) + list(self.bound):
                if isinstance(vid, tuple):
                    continue
                v = self.live.get(vid)
                if v is None or self.blk_of.get(v.ins) != b.idx or vid in seen_def:
                    continue
                seen_def.add(vid)
                if v.op == "ret":
                    for it in its:
                        if it["k"] == "eff" and it["e"] is v.a[0]:
                            it["lhs"] = v
                    continue
                if v.op in ("ilock", "intrin"):
                    for it in its:
                        if it["k"] == "eff" and it["e"] is v:
                            it["lhs"] = v
                    continue
                its.append({"pos": self._lpos.get(v.id, v.ins), "k": "def", "v": v})
            for pos, r, o, p, pj in asg.get(b.idx, ()):
                its.append({"pos": pos, "k": "asg", "web": r, "v": o, "phi": p})
            order = {"def": 0, "eff": 1, "asg": 2}
            its.sort(key=lambda it: (it["pos"], order[it["k"]],
                                     self._def_rank(it["v"]) if it["k"] == "def" else 0,
                                     it["v"].id if it["k"] == "def" else 0))
            items[b.idx] = its
        self.items = items

    def _asg_top(self, raw, idom):
        """site "asgtop" (agent 4, census 0x141dbcc70): a constant that reaches a variable's single join over
        one or more edges is the variable's default, assigned once ahead of the branches (in the nearest block
        that dominates every assignment of the variable) instead of on each path that keeps it; the paths that
        set another value overwrite it. Offered where no other assignment can reach a default edge; one site per
        dominating block (all defaults assigned there flip together). -> raw with the flipped defaults moved"""
        B = self.B
        byweb = collections.defaultdict(list)
        for t in raw:
            byweb[t[2]].append(t)
        moved = []
        drop = set()
        for r, ents in byweb.items():
            ps = self.webs.get(r) or []
            if len(ps) != 1:
                continue
            J = ps[0].x[0]
            if any(self._dominates(idom, J, q) for q in B[J].pred):
                continue                                   # a loop header
            consts = collections.defaultdict(list)
            for t in ents:
                c = core(t[3])
                if c.op == "const":
                    consts[c.x].append(t)
            if not consts or len(consts) == len(ents) and len(consts) == 1:
                continue
            blocks = {t[0] for t in ents}
            D = None
            for bk in blocks:
                D = bk if D is None else self._common_dom(idom, D, bk)
            if D is None or D == J:
                continue
            for cx, cents in sorted(consts.items(), key=lambda kv: (-len(kv[1]), str(kv[0]))):
                others = [t for t in ents if t not in cents]
                # blocks from which a default edge is reached without passing the join
                reach, stack = set(), [t[5] for t in cents]
                while stack:
                    q = stack.pop()
                    if q in reach or q == J:
                        continue
                    reach.add(q)
                    stack.extend(x for x in B[q].pred if x in B)
                if any(t[0] in reach or t[0] == D for t in others):
                    continue
                if not all(self._dominates(idom, D, t[0]) for t in cents):
                    continue
                key = ("asgtop", B[D].end - 1)
                self.sites[key] = "default %s of a variable assigned once in block at ins %d" % (cx, B[D].end - 1)
                self.site_pos[key] = [B[D].end - 1] + [int(t[1]) for t in cents]
                if key in self.flip:
                    drop.update(id(t) for t in cents)
                    t0 = cents[0]
                    moved.append((D, B[D].end - 0.5, r, t0[3], t0[4], t0[5], False))
                break                                      # one default per variable
        if not drop:
            return raw
        return [t for t in raw if id(t) not in drop] + moved

    def _call_order_ok(self, root, src, pos, clob, b):
        """site "callinline" (agent 4, census 0x141fc1080): the call src whose result a statement reads is crossed
        only by other calls folded into the same statement, and the compiler evaluates the statement's calls in
        the bytes' order: binary operators left operand first unless the right holds more calls, call arguments
        last first, a store's value before its address (compiled probes 2026-12-22). Then the result can stay in
        the expression instead of a named local."""
        cross = [c for c in clob if src.ins < c.ins < pos and c is not src]
        if not cross or any(c.op != "call" for c in cross) or self._reads_between(b, src.ins, pos, root):
            return False
        seq = []
        self._eval_calls(root, root, seq, 0)
        if src.ins not in seq:
            return False
        k = seq.index(src.ins)
        return all(c.ins in seq and seq.index(c.ins) > k for c in cross)

    def _keep_call(self, root, src, pos, clob, b, path=()):
        """site "callinline" (one per function): a call result that later calls of its statement cross and that no
        enclosing value computed ahead of them can carry stays in the expression when the compiler's evaluation
        order keeps the bytes' call order (flipped), against a named local (canonical). A result inside a value
        named in this pass waits for the next pass (it is checked in that value's own statement then)."""
        key = ("callinline", 0)
        if key in self.flip and any(p.id in self.named or p.id in self.bound for p in path):
            return True
        if not self._call_order_ok(root, src, pos, clob, b):
            return False
        self.sites[key] = "call results left in their statements where the evaluation order keeps the call order"
        self.site_pos.setdefault(key, []).append(src.ins)
        return key in self.flip

    def _ncalls(self, v, root, depth):
        if depth > 30 or (v is not root and (v.op in LEAF or v.id in self.named or v.id in self.bound)):
            return 0
        n = 1 if v.op == "ret" else 0
        return n + sum(self._ncalls(k, root, depth + 1) for k in self.ckids(v))

    def _eval_calls(self, v, root, out, depth):
        """instruction indexes of the calls folded into root, in the compiler's evaluation order"""
        if depth > 30 or (v is not root and (v.op in LEAF or v.id in self.named or v.id in self.bound)):
            return
        if v.op in ("ret", "call"):
            c = v.a[0] if v.op == "ret" else v
            if c.op != "call":
                return
            for raw, _k, _t in reversed(c.x.get("args") or []):
                self._eval_calls(core(raw), root, out, depth + 1)
            out.append(c.ins)
            return
        kids = self.ckids(v)
        if v.op == "store" and len(kids) == 2:
            kids = [kids[1], kids[0]]
        elif len(kids) == 2:
            a, c = kids
            if v.op in ("add", "mul", "and", "or", "xor") and (self.opt["commute"] == "swap") != (
                    ("commute", v.ins) in self.flip):
                a, c = c, a
            kids = [a, c] if self._ncalls(a, root, depth + 1) >= self._ncalls(c, root, depth + 1) else [c, a]
        for k in kids:
            self._eval_calls(k, root, out, depth + 1)

    @staticmethod
    def _dominates(idom, a, b):
        """block a dominates block b"""
        n = 0
        while b != a and idom.get(b, b) != b and n < 10000:
            b = idom[b]
            n += 1
        return b == a

    @staticmethod
    def _common_dom(idom, a, b):
        seen = set()
        x, n = a, 0
        while n < 10000:
            seen.add(x)
            if idom.get(x, x) == x:
                break
            x = idom[x]
            n += 1
        x, n = b, 0
        while x not in seen and n < 10000:
            if idom.get(x, x) == x:
                return x if x in seen else None
            x = idom[x]
            n += 1
        return x if x in seen else None

    def _def_rank(self, v, depth=0):
        """order among the values named at one instruction: a value computed from another of them comes behind
        it (a narrow load and its extension share the instruction; the set they are collected from has no order,
        so the extension could be printed ahead of the load it reads)"""
        if depth > 8:
            return 0
        best, stack, seen = 0, list(v.a), set()
        while stack:
            k = stack.pop()
            if k.id in seen or k.op == "phi" or k.ins != v.ins:
                continue
            seen.add(k.id)
            if k.id in self.named or k.id in self.bound:
                best = max(best, 1 + self._def_rank(k, depth + 1))
            else:
                stack.extend(k.a)
        return best

    _INPLACE = ("add", "sub", "and", "or", "xor", "btr", "bts", "btc", "shl", "shr", "sar", "inc", "dec", "neg",
                "not", "imul", "rol", "ror")

    def _inplace_web(self, v, uses, phi_ops):
        """v is computed by a two-address instruction in the register of a variable with several assignments
        (a phi web), and that is the only read of the variable's value: the source updated the variable in place
        (`cur &= 0x7fffffff`). A new variable for the result is another lifetime for the register allocator: on
        the spin-lock loop (compiled probes t_T / t_R / t_R2) the new variable gave other registers and merged
        two call tails, the in-place form gave the game's instructions.
        -> the web root, or None.  site ("inplace", ins): the flip keeps the new variable."""
        if v.ins is None or not v.a or v.op in ("phi", "load", "ret", "ilock", "intrin", "select", "cond", "cell"):
            return None
        x = self.fn.ins[v.ins]
        if x.mn not in self._INPLACE or not x.ops or x.ops[0].k != "r" or (x.mn == "imul" and len(x.ops) != 2):
            return None
        u = core(v.a[0])
        r = self.web.get(u.id) if u.op == "phi" else self.bound.get(u.id)
        if r is None or u.id in phi_ops or len(uses.get(u.id, ())) != 1:
            return None
        p0 = self.webs[r][0]
        if p0.x[1] != x.ops[0].reg or v.w != p0.w or v.t != p0.t:
            return None
        key = ("inplace", v.ins)
        self.sites[key] = "value at ins %s (%s): the variable updated in place, or a new variable" % (v.ins, x.mn)
        self.site_pos[key] = [v.ins]
        if key in self.flip:
            return None
        return r

    def _repeatable(self, v, us):
        """opt multiuse=repeat: a pure expression (no call / interlocked) may be written out at every use"""
        mode = self.opt["multiuse"]
        key = ("multiuse", v.ins)
        if v.op in ("ret", "ilock", "intrin", "select", "cond"):
            return False
        self.sites[key] = "value at ins %s (%s) used %d times" % (v.ins, v.op, len(us))
        if mode == "named" and self._rmw_load(v):
            mode = "repeat"                       # the read of a read-modify-write statement: see _rmw_load
        if key in self.flip:
            mode = "repeat" if mode == "named" else "named"
        if mode != "repeat":
            return False
        vb = self.blk_of.get(v.ins)
        if any(ub != vb for _u, ub, _p in us):
            return False
        # every load inside must stay valid up to the last use: checked by _validate (it names what fails)
        return self._pure(v, 0)

    def _xrepeat(self, v, us):
        """site "xrepeat" (agent 4, census 0x141dbcc70): a pure value (a masked load) used in several blocks is
        written out at every use (`if ((m & 7) == 0) .. else if ((m & 7) == 1) ..`, the compiler keeps one
        register) against one named local; offered when every use block is dominated by the definition and no call
        or store lies on any path from the definition to a use"""
        if v.op in ("ret", "ilock", "intrin", "select", "cond", "phi", "cell") or v.ins is None or \
                not self._pure(v, 0):
            return False
        D = self.blk_of.get(v.ins)
        idom = self._idoms()
        clob = ("call", "store", "ilock", "vread", "repstr", "intrin")
        for _u, ub, upos in us:
            if ub is None or not self._dominates(idom, D, ub):
                return False
            if ub == D:
                if any(e.op in clob and v.ins < e.ins < upos for e in self.sem.eff[D]):
                    return False
                continue
            seen, stack = set(), [ub]
            while stack:
                q = stack.pop()
                if q in seen or q == D:
                    continue
                seen.add(q)
                stack.extend(p for p in self.B[q].pred if p in self.B)
            for q in seen:
                if any(e.op in clob and (q != ub or e.ins < upos) for e in self.sem.eff[q]):
                    return False
            if any(e.op in clob and e.ins > v.ins for e in self.sem.eff[D]):
                return False
        key = ("xrepeat", v.ins)
        self.sites[key] = "value at ins %d used in %d blocks: written out at each use" % (v.ins, len(us))
        if key in self.flip:
            self.xrep.add(v.id)
            return True
        return False

    _RMW_MN = ("inc", "dec", "add", "sub", "and", "or", "xor", "shl", "shr", "sar", "neg", "not")

    def _rmw_load(self, v):
        """v is a load whose register is changed in place and stored back to where it was read
        (`movsxd rcx, [M]` ... `inc ecx` / `mov [M], ecx`): the read of a read-modify-write statement (`M++`,
        `M += c`, `M |= c`). The other uses of that register are other reads of M in the source, which the
        compiler merged into the one load; a local that holds M gives `lea eax, [rdx + 1]` and the store ahead
        of the other uses instead (measured with the compiler on 8 source forms of an array append)."""
        if v.op != "load" or v.ins is None or v.t != "i":
            return False
        b = self.blk_of.get(v.ins)
        ka = self._addr_key(v.a[0])
        x0 = self.fn.ins[v.ins]
        if ka is None or len(x0.ops) != 2 or x0.ops[0].k != "r" or x0.ops[1].k != "m":
            return False
        reg = x0.ops[0].reg
        for e in self.sem.eff[b]:
            if e.op != "store" or e.ins <= v.ins or e.w != v.w or self._addr_key(e.a[0]) != ka:
                continue
            val = core(e.a[1])
            if val.ins is None or not v.ins < val.ins < e.ins or not val.a or core(val.a[0]) is not v:
                continue
            x = self.fn.ins[val.ins]
            if x.mn in self._RMW_MN and x.ops and x.ops[0].k == "r" and x.ops[0].reg == reg:
                return True
        return False

    def _hoist(self, v, path, c, b):
        """The load / call result v cannot be folded into its statement: the store or call c lies in between.
        Named in its place: the largest expression around v that the code had finished ahead of c, i.e. the
        statement as it stood in front of c (`r = base + n; n++; return r;`). None: v itself gets the name."""
        if c is None or v.ins is None:
            return None
        for q in path:                                     # outermost first
            if q.ins is None or self.blk_of.get(q.ins) != b or not v.ins < q.ins < c.ins:
                continue
            if not self.nameable(q) or q.id in self.named or q.id in self.bound or q.op in ("cond", "select"):
                continue
            key = ("hoist", q.ins)
            self.sites[key] = "expression at ins %s was finished ahead of the store / call at ins %s" % (q.ins, c.ins)
            if key in self.flip:
                return None
            return q
        return None

    def _pure(self, v, depth):
        if depth > 6:
            return False
        if v.op in ("ret", "ilock", "intrin", "call"):
            return False
        for k in self.ckids(v):
            if k.op in LEAF or k.id in self.named or k.id in self.bound:
                continue
            if not self._pure(k, depth + 1):
                return False
        return True

    # ---- fold validation: a load / call folded into a later statement must not cross a clobber
    def _clobbers(self, b):
        return [e for e in self.sem.eff[b] if e.op in ("store", "call", "ilock", "intrin", "repstr")]

    def may_alias(self, st, ld):
        """may the store effect st change what the load node ld reads"""
        if st.op != "store":
            return True
        a, bq = st.a[0], ld.a[0]
        wa, wb = st.w // 8, ld.w // 8
        ka, kb = self._addr_key(a), self._addr_key(bq)
        if ka is None or kb is None:
            return True
        if ka[0] != kb[0]:
            # different globals never overlap; a local whose address is known and a global never overlap
            if ka[0][0] in ("g", "s") and kb[0][0] in ("g", "s"):
                return False
            # a local and an access through a pointer: only once the local's address has been taken
            for k1, k2 in ((ka, kb), (kb, ka)):
                if k1[0][0] == "s" and k2[0][0] == "v" and not self._escaped_before(k1[0][1], max(st.ins, ld.ins)):
                    return False
            return True
        return ka[1] < kb[1] + wb and kb[1] < ka[1] + wa

    def _escaped_before(self, objstart, ins):
        """True when the address of the stack object at objstart is taken by an instruction before ins"""
        o = self._obj(objstart)
        lo, hi = (o[0], o[1]) if o else (objstart, objstart + 1)
        return any(kind in ("lea", "idx") and lo <= off < hi and k < ins for off, _n, kind, k in self.sem.acc)

    def _reorder(self):
        """opt order=offset: a run of adjacent stores to one object is written in ascending offset order (the order
        of a member-wise copy or initialisation). In a scheduled function the game's order of such stores is the
        scheduler's, not the source's (rc_passes, section 2). Kept only where no load inside the run changes side
        with a store it may alias."""
        for b in self.fn.blocks:
            its = self.items[b.idx]
            out, i = [], 0
            while i < len(its):
                j = i
                key0 = self._store_key(its[i])
                while key0 is not None and j < len(its) and self._store_key(its[j]) is not None and \
                        self._store_key(its[j])[0] == key0[0]:
                    j += 1
                if j == i:                                  # not a store with a known address
                    out.append(its[i])
                    i += 1
                    continue
                run = its[i:j]
                if len(run) >= 2:
                    new = sorted(run, key=lambda it: self._store_key(it)[1])
                    site = ("order", run[0]["pos"])
                    self.sites.setdefault(site, "%d stores at ins %s: game order or ascending offsets" % (
                        len(run), run[0]["pos"]))
                    want = (self.opt["order"] == "offset") != (site in self.flip)
                    if want and new != run and self._order_ok(run, new):
                        run = new
                out.extend(run)
                i = max(j, i + 1)
            self.items[b.idx] = out

    def _store_key(self, it):
        if it["k"] != "eff" or it["e"].op != "store":
            return None
        e = it["e"]
        k = self._addr_key(e.a[0])
        if k is None:
            return None
        return (k[0], k[1], e.w // 8)

    def _run_loads(self, v, out, depth=0):
        if v.op in LEAF or v.id in self.named or v.id in self.bound or depth > 8:
            return
        if v.op == "load":
            out.append(v)
        for k in self.ckids(v):
            self._run_loads(k, out, depth + 1)

    def _order_ok(self, run, new):
        keys = [self._store_key(it) for it in run]
        for a in range(len(keys)):                        # the stores must not overlap each other
            for c in range(a + 1, len(keys)):
                if keys[a][1] < keys[c][1] + keys[c][2] and keys[c][1] < keys[a][1] + keys[a][2]:
                    return False
        npos = {id(it): n for n, it in enumerate(new)}
        for it in run:
            loads = []
            self._run_loads(it["e"].a[1], loads)
            self._run_loads(it["e"].a[0], loads)
            for ld in loads:
                for other in run:
                    if other is it:
                        continue
                    st = other["e"]
                    if self.may_alias(st, ld) and (st.ins < ld.ins) != (npos[id(other)] < npos[id(it)]):
                        return False
        return True

    def _addr_key(self, a):
        """(base identity, constant offset) of an address, or None when it has a variable part"""
        if a.op == "ga":
            return ("g", a.x), 0
        if a.op == "stk":
            o = self._obj(a.x)
            return ("s", o[0] if o else a.x), a.x - (o[0] if o else a.x)
        if a.op == "ea":
            hb, hi, sc, disp = a.x
            if hi:
                return None
            base = core(a.a[0])
            if base.op == "stk":
                o = self._obj(base.x)
                return ("s", o[0] if o else base.x), base.x + disp - (o[0] if o else base.x)
            if base.op == "ga":
                return ("g", base.x + disp), 0
            return ("v", base.id), disp
        return ("v", core(a).id), 0

    def _obj(self, off):
        for o in self.sem.objs:
            if o[0] <= off < o[1]:
                return o
        return None

    def _validate(self):
        """name the folded values whose evaluation would move across something that can change them.
        True when a value was newly named (the items are rebuilt then)."""
        changed = False
        for b in self.fn.blocks:
            clob = self._clobbers(b.idx)
            for it in self.items[b.idx]:
                changed |= self._check_root(self._root_value(it), it["pos"], b.idx, clob, it)
            # the branch condition and the return value are evaluated at the end of the block
            for e in self.sem.eff[b.idx]:
                if e.op in ("jcc", "switch"):
                    changed |= self._check_root(e, e.ins, b.idx, clob, None)
                elif e.op == "retn" and e.x.get("val") is not None and b.idx not in self.retphi:
                    changed |= self._check_root(e, e.ins, b.idx, clob, None)
        for bi, p in self.retphi.items():
            blk = self.B[bi]
            for j, o in enumerate(p.a):
                if o.op != "undef":
                    pj = blk.pred[j]
                    changed |= self._check_root(o, self.B[pj].end - 0.25, pj, self._clobbers(pj), {"k": "asg"})
        return changed

    def _reads_between(self, b, lo, hi, root):
        """a statement or branch condition of block b, evaluated behind instruction lo and ahead of position hi,
        reads memory: a call folded into a statement at hi would run after that read instead of before it (the
        callee may write what is read: `ok = f(&x); if (x) ...`)"""
        roots = [(it["pos"], self._root_value(it)) for it in self.items[b]]
        roots += [(e.ins, e) for e in self.sem.eff[b] if e.op in ("jcc", "switch")]
        for pos, r in roots:
            if r is root or pos is None or not lo < pos < hi:
                continue
            stack, seen = [r], set()
            while stack:
                v = stack.pop()
                if v.id in seen:
                    continue
                seen.add(v.id)
                if v.op == "load":
                    return True
                if v is not r and (v.op in LEAF or v.id in self.named or v.id in self.bound):
                    continue
                stack.extend(self.ckids(v))
        return False

    def _root_value(self, it):
        if it["k"] == "eff":
            return it["e"]
        return it["v"]

    def _check_root(self, root, pos, b, clob, it):
        changed = False
        stack = [(k, ()) for k in self.ckids(root)] if root.op not in LEAF else []
        if it is not None and it["k"] == "asg":
            stack = [(core(root), ())]
        seen = set()
        while stack:
            v, path = stack.pop()
            if v.id in seen:
                continue
            seen.add(v.id)
            if v.op in LEAF or v.id in self.named or (v.id in self.bound and v is not root):
                continue
            if v.op == "flags" or v.id in self.xrep:
                continue
            vb = self.blk_of.get(v.ins)
            if v.ins is not None and vb == b and v.ins < pos:
                bad = False
                first = None
                if v.op == "load":
                    for c in clob:
                        if v.ins < c.ins < pos:
                            if self.may_alias(c, v):
                                bad = True
                                first = c
                                break
                elif v.op in ("ret", "ilock", "intrin"):
                    src = v.a[0] if v.op == "ret" else v
                    for c in clob:
                        if src.ins < c.ins < pos and c is not src:
                            bad = True
                            first = c
                            break
                    if not bad and self._reads_between(b, src.ins, pos, root):
                        bad = True
                    # (site callinline: _keep_call below)
                if bad and self.nameable(v):
                    h = self._hoist(v, path, first, b)
                    if not (h is None and v.op == "ret" and self._keep_call(root, v.a[0], pos, clob, b, path)):
                        self.named.add((h if h is not None else v).id)
                        changed = True
                        continue
            elif v.ins is not None and vb != b and self.nameable(v) and v.op not in ("cond",):
                # a value of another block folded here: it gets a name (its use is cross-block)
                if v.id not in self.named and v.id not in self.bound:
                    self.named.add(v.id)
                    changed = True
                continue
            for k in self.ckids(v):
                stack.append((k, path + (v,)))
        return changed


# ====================================================================== candidates and CLI
def decompile(addr, opts=None):
    """C++ text of one reading of the function at addr; raises rcfn.Unsupported"""
    d = Dec(addr, opts)
    return d.text(), d


def candidates(addr, cap=40):
    """yield (label, text) of candidate sources: the canonical reading first, then one dimension changed at a time,
    then per-site flips of the sites the canonical reading found"""
    seen = set()
    base = None
    try:
        text, base = decompile(addr)
    except Unsupported:
        raise
    seen.add(text)
    yield "canonical", text
    n = 1
    plans = []
    for dim, choices in DIMENSIONS.items():
        for ch in choices[1:]:
            plans.append((("%s=%s" % (dim, ch)), {dim: ch}))
    for key, desc in list(base.sites.items()):
        plans.append(("flip %s@%s" % key, {"flip": [key]}))
    for label, opts in plans:
        if n >= cap:
            return
        try:
            text, _d = decompile(addr, opts)
        except Unsupported:
            continue
        except Exception:                                  # noqa: BLE001
            continue
        if text in seen:
            continue
        seen.add(text)
        n += 1
        yield label, text


def _plans(dec, opts, failed, hint):
    """single changes on top of opts, most promising first: [(label, new opts)].
    hint: game instruction indexes at the rows that differ (None: no order)"""
    flips = list(opts.get("flip") or ())
    near, dims, far, second = [], [], [], []
    pro = [k for k, x in enumerate(dec.fn.ins) if x.addr < dec.fn.prolog_end]
    frame_diff = hint is not None and any(h <= (pro[-1] if pro else 0) for h in hint)
    for key, _desc in dec.sites.items():
        label = "flip %s@%s" % key
        if label in failed:
            continue
        o = dict(opts)
        o["flip"] = [f for f in flips if f != key] if key in flips else flips + [key]
        if key[0] == "objsize" and hint is not None:
            # a frame decision: it shows in the prologue and at every access of the object
            d = 0 if frame_diff else min((abs(q - h) for h in hint for q in dec.site_pos.get(key, ())),
                                         default=1 << 20)
            (near if d <= 3 else far).append((d, label, o))
            continue
        if hint is None or not isinstance(key[1], (int, float)):
            far.append((1 << 20, label, o))
            continue
        d = min((abs(q - h) for h in hint for q in dec.site_pos.get(key, (key[1],))), default=1 << 20)
        if key[0] == "ilockname":
            d = 0 if frame_diff else 1 << 19          # a frame decision: shows in the prologue, not at the site
        if key[0] in LATE_KINDS:
            second.append((d, label, o))              # broad, speculative kinds: behind the near sites
            continue
        (near if d <= 3 else far).append((d, label, o))
    late = []
    for dim, choices in DIMENSIONS.items():
        for ch in choices:
            label = "%s=%s" % (dim, ch)
            if ch == opts.get(dim, choices[0]) or label in failed:
                continue
            # the one-exit reading: only for a reading that prints two or more return statements
            if label == "returns=merged" and getattr(dec, "n_returns", 2) < 2:
                continue
            # compound conditions: only for a reading with a pair of condition blocks to join
            if label == "conds=compound" and getattr(dec, "n_sc", 1) < 1:
                continue
            o = dict(opts)
            o[dim] = ch
            # it changes the whole structure: behind the other dimensions
            (late if label == "returns=merged" else dims).append((0, label, o))
    near.sort(key=lambda t: t[0])
    far.sort(key=lambda t: t[0])
    second.sort(key=lambda t: t[0])
    return [(label, o) for _d, label, o in near + second + dims + late + far]


def search(addr, check, cap=40, opts0=None, locked=(), start=None):
    """guided search over the candidates: check(text) -> None when the text does not compile, else
    (rows, [game instruction addresses at the differing rows]). The canonical reading first; then single changes
    (site flips nearest to the differing instructions first, dimension alternatives, remaining sites); a change
    that lowers the rows is kept and the search goes on from there. At most cap compiles.
    opts0: start from this reading instead of the canonical one; locked: plan labels never tried (the start's
    structural choices stay fixed); start: the start's label (prefix of the result label).
    -> {"first", "best", "label", "text", "tried", "errors"}"""
    out = {"first": None, "best": None, "label": None, "text": None, "tried": 0, "errors": 0, "opts": {}}
    opts = dict(opts0 or {})
    text, dec = decompile(addr, opts)
    idx = {x.addr: k for k, x in enumerate(dec.fn.ins)}
    seen = {text}
    r = check(text)
    out["tried"] = 1
    if r is None:
        out["errors"] += 1
        cur, hint = None, None
    else:
        cur, hint = r[0], [idx[a] for a in r[1] if a in idx]
        out.update(first=cur, best=cur, label=start or "canonical", text=text, opts=opts)
    failed = set(locked)
    errs = set(locked)                                     # labels that do not decompile / compile: never again
    labels = [start] if start else []
    while out["tried"] < cap and cur != 0:
        progress = False
        for label, o in _plans(dec, opts, failed, hint):
            if out["tried"] >= cap:
                break
            try:
                t2, d2 = decompile(addr, o)
            except Exception:                              # noqa: BLE001  (Unsupported and internal faults)
                failed.add(label)
                errs.add(label)
                continue
            if t2 in seen:
                failed.add(label)
                continue
            seen.add(t2)
            r = check(t2)
            out["tried"] += 1
            if r is None:
                out["errors"] += 1
                failed.add(label)
                errs.add(label)
                continue
            if cur is None or r[0] < cur:
                cur, hint = r[0], [idx[a] for a in r[1] if a in idx]
                opts, dec = o, d2
                labels.append(label)
                out.update(best=cur, label=" + ".join(labels), text=t2, opts=o)
                if out["first"] is None:
                    out["first"] = None
                progress = True
                # agent 4: a change that did not help alone can help on top of the new reading (coupled choices,
                # census 0x140b80020: the load written out at the call only after the call is split): the labels
                # that compiled get another try
                failed = set(errs)
                break
            failed.add(label)
        if not progress:
            break
    return out


# structural decisions: a reading that is right in one of them can compile to MORE rows than a wrong one until a
# second choice is right as well (0x141b0bf50: rethread + returns=merged is the true structure at 10 rows, the
# early-return reading 2 rows), so one greedy path from the canonical reading cannot cross over; msearch starts a
# greedy search from each structural reading with these choices fixed
STRUCT_DIMS = ("returns", "conds")
LATE_KINDS = ("xrepeat",)                  # site kinds tried after the near sites and the switches (agent 4)
MAX_STARTS = 8


def _struct_lock(dec):
    """plan labels of the structural decisions: every value of STRUCT_DIMS and every rethread site"""
    lk = {"%s=%s" % (dim, ch) for dim in STRUCT_DIMS for ch in DIMENSIONS[dim]}
    lk |= {"flip %s@%s" % k for k in dec.sites if k[0] == "rethread"}
    return lk


def _starts(addr, dec0, text0, moved):
    """the structural readings to start from beside the canonical search: [(label or None, opts)].
    The rethread sites all flipped (and each alone when there are two or three) x returns=merged (where the
    reading prints two or more returns) x conds=compound (where it has a condition pair); fewest changes first,
    readings with the same text once. moved: the canonical search's path changed a structural choice; then the
    canonical structure with those choices fixed is a start of its own (first)."""
    thr = [k for k in dec0.sites if k[0] == "rethread"]
    rsets = [[]]
    if thr:
        rsets.append(list(thr))
        if 2 <= len(thr) <= 3:
            rsets += [[k] for k in thr]
    seen = {text0}
    out = [(0, 0, None, {})] if moved else []
    for rs in rsets:
        o = {"flip": list(rs)} if rs else {}
        lab = ["flip rethread@%s" % k[1] for k in rs]
        try:
            t, d = decompile(addr, o)
        except Exception:                                  # noqa: BLE001
            continue
        variants = [(o, lab, t, d)]
        if d.n_returns >= 2:
            o2 = dict(o, returns="merged")
            try:
                t2, d2 = decompile(addr, o2)
                variants.append((o2, ["returns=merged"] + lab, t2, d2))
            except Exception:                              # noqa: BLE001
                pass
        for o2, lab2, t2, d2 in list(variants):
            if d2.n_sc >= 1:
                o3 = dict(o2, conds="compound")
                try:
                    t3, _d3 = decompile(addr, o3)
                    variants.append((o3, ["conds=compound"] + lab2, t3, _d3))
                except Exception:                          # noqa: BLE001
                    pass
        for o2, lab2, t2, _d2 in variants:
            if not lab2 or t2 in seen:
                continue
            seen.add(t2)
            out.append((len(lab2), len(out), " + ".join(lab2), o2))
    out.sort(key=lambda s: (s[0], s[1]))
    return [(label, o) for _n, _k, label, o in out]


def msearch(addr, check, cap=40, start_cap=None, max_starts=MAX_STARTS):
    """search() from several starts: the canonical search first and unchanged (cap compiles); unless it reached
    0 rows, one greedy search per structural reading (_starts) with the structural choices fixed, start_cap
    compiles each. The lowest rows over all starts win, ties keep the earlier start (canonical first), so the
    result is never worse than search(). Equal texts are compiled once (shared cache).
    -> search()'s dict; "tried" = compiles over all starts, "start" = the winning start, "starts" =
    [[label, best rows, compiles], ...]"""
    n = [0]
    cache = {}

    def chk(text):
        if text not in cache:
            cache[text] = check(text)
            n[0] += 1
        return cache[text]
    res = search(addr, chk, cap)
    res["start"] = "canonical"
    res["starts"] = [["canonical", res["best"], n[0]]]
    if res["best"] != 0:
        try:
            text0, dec0 = decompile(addr, {})
            lk = _struct_lock(dec0)
            moved = any(x in lk for x in (res["label"] or "").split(" + "))
            starts = _starts(addr, dec0, text0, moved)[:max_starts]
        except Exception:                                  # noqa: BLE001
            starts = []
        for label, o in starts:
            n0 = n[0]
            try:
                r2 = search(addr, chk, start_cap or cap, o, lk, label)
            except Exception:                              # noqa: BLE001
                continue
            name = label or "canonical (structure fixed)"
            res["starts"].append([name, r2["best"], n[0] - n0])
            if r2["best"] is not None and (res["best"] is None or r2["best"] < res["best"]):
                for k in ("best", "label", "text", "opts"):
                    res[k] = r2[k]
                res["start"] = name
                if r2["best"] == 0:
                    break
    res["tried"] = n[0]
    res["errors"] = sum(1 for v in cache.values() if v is None)
    return res


def main(argv):
    import rcbase
    import rccmp
    addr = argv[0]
    opts = {}
    cand = 0
    i = 1
    while i < len(argv):
        if argv[i] == "--opt":
            k, v = argv[i + 1].split("=")
            opts[k] = v
            i += 2
        elif argv[i] == "--cand":
            cand = int(argv[i + 1])
            i += 2
        else:
            i += 1
    if "--dump" in argv:
        d = Dec(addr, opts)
        print(d.fn.dump())
        for b in d.fn.blocks:
            print("B%d" % b.idx, [(it["k"], it["pos"]) for it in d.items[b.idx]])
        print("notes", d.notes)
        return
    if "--all" in argv:
        cs = list(candidates(addr))
    else:
        text, d = decompile(addr, opts)
        cs = [("opts %s" % opts, text)]
        if d.notes:
            print("// notes: %s" % "; ".join(d.notes))
    if "--check" not in argv:
        print(cs[cand][1] if "--all" in argv else cs[0][1])
        return
    import pdbfull
    sk = pdbfull.get(addr)
    fl = rcbase.flags_for(addr)
    for label, text in cs:
        r = rccmp.compile_and_compare(text, fl, int(addr, 16), sk["size"])
        if not r["ok"]:
            print("== %s: does not compile\n%s" % (label, r["err"][-800:]))
            continue
        print("== %s: rows %d (game %d ins, ours %d)" % (label, r["rows"], r["ng"], r["no"]))
        if "--all" not in argv:
            for n, ln in enumerate(text.split("\n")):
                print("%3d  %s" % (n + 1, ln))
            print(rccmp.side(r))


if __name__ == "__main__":
    main(sys.argv[1:])
