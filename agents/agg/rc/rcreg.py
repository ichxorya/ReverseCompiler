"""rcreg: why a text with the right instructions gets other registers than the game.

The real compiler runs the text under the recorder (rcncol); every emitted instruction is traced back to its tuple, every
register of the tuple to the allocator's lifetime, and the game's instruction at the same place tells which register that
lifetime has in the game.  The first lifetime in the allocator's own processing order (NColProcessCandidate) with another
register is the ROOT, the later ones are consequences.

    study([(key, text, va, size)], flags) -> {key: report}     report = {"reg": True, "root": {...}, ...} or {"why": ..}
    rcreg.py ADDR [k=v ..] [all]       first text of the lifter: the root and the lifetimes around it
"""
import re
import struct
import sys
from pathlib import Path

import rcbatch  # noqa: E402
import rccoff  # noqa: E402
import rcil  # noqa: E402
import rcncol  # noqa: E402
import rcread  # noqa: E402

R64 = "rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15".split()
CANON = {}
for _n in range(16):
    for _t in (rcil.R64, rcil.R32, rcil.R16, rcil.R8):
        CANON[_t[_n]] = rcil.R64[_n]
CANON.update(ah="rax", ch="rcx", dh="rdx", bh="rbx")
CANON.update({"xmm%d" % i: "xmm%d" % i for i in range(16)})
TOK = re.compile(r"\b(?:%s)\b|\[|\]" % "|".join(sorted(CANON, key=len, reverse=True)))
SAVED = {"rbx", "rbp", "rsi", "rdi", "r12", "r13", "r14", "r15"} | {"xmm%d" % i for i in range(6, 16)}
RO = {"cmp", "test", "push", "comiss", "ucomiss", "comisd", "ucomisd", "bt", "jmp", "call"}
WO = {"mov", "lea", "movzx", "movsx", "movsxd", "movss", "movsd", "movaps", "movups", "movd", "movq", "movdqa", "movdqu", "cvtsi2ss",
      "cvttss2si", "cvtss2sd", "cvtsd2ss", "cvtsi2sd", "cvttsd2si", "pop"}


def pname(i):
    """canonical name of a physical register number of the compiler (sub registers map to the 64-bit one)"""
    n = rcil.REGNAME.get(i)
    if n:
        return CANON[n]
    return PNAME.get(i, "reg%d" % i)


PNAME = {}


def toks(text):
    """[(register, inside brackets)] of an instruction text"""
    out, d = [], 0
    for m in TOK.finditer(text.partition(" ")[2]):
        t = m.group(0)
        if t == "[":
            d = 1
        elif t == "]":
            d = 0
        else:
            out.append((CANON[t], d))
    return out


class Rec(rcncol.NCol):
    """rcncol with the place of every register operand and the final offset of every tuple; functions named rt_fn only"""

    def __init__(self):
        super().__init__()
        self.il = rcil.IL(self.t)
        self.by = {}
        self.t.on("EncEmitFunc", leave=self._emitted)
        self.t.on("NColMdGetRegOrder", enter=lambda t, c: True, leave=self._walk)

    def _avail_in(self, t, c):
        r = super()._avail_in(t, c)
        if self.cur is not None and self.cur["order"]:
            self.cur["trying"] = (t.arg(c, 1), t.arg(c, 2))
        return r

    def _avail_out(self, t, c, s):
        super()._avail_out(t, c, s)
        if s is not None:
            s["walk"] = self.cur.pop("walk", None)
            self.cur.pop("trying", None)

    def _walk(self, t, c, s):
        """the fixed order asked for: for every register its free stretch around the lifetime and the preference windows"""
        if self.cur is None or not self.cur.get("trying") or self.cur.get("walk"):
            return
        a, e = self.cur["trying"]
        tls = t.tls()
        blk, av, win = t.u32(t.u32(tls + 0xf650) + 4 * a), t.u32(tls + 0xf65c), t.u32(tls + 0xf6a0)
        nb = t.u32(tls + 0xf690)
        pb = t.u32(tls + 0x113f4)
        out = []
        for j in range(20):
            r = t.u32(c.eax + 4 * j)
            if not r:
                break
            S = pb + r * 100
            i4 = t.u32(S + 0x20)
            free, seen = [], set()
            p, b = t.u32(av + 4 * (blk * 0x16c + i4)), blk
            for _ in range(400):                              # the list of a register runs over the block borders
                if not p or p in seen:
                    break
                seen.add(p)
                nx, pv, lo, hi = struct.unpack("<IIII", t.mem(p, 16))
                if lo > e:
                    p = pv
                    if p and t.u32(p + 0xc) < a:
                        break
                    continue
                if hi >= a:
                    free.append((lo, hi))
                p = nx if hi < e or not free else 0
            W, p = [], t.u32(win + 4 * t.u32(t.u32(S + 0xc) + 0x20))
            for _ in range(200):
                if not p:
                    break
                nx, _pv, lo, hi = struct.unpack("<IIII", t.mem(p, 16))
                if lo < e and hi > a:
                    W.append((lo, hi))
                p = nx
            out.append((r, sorted(set(free)), W))
        self.cur["walk"] = out

    def _name(self):
        t = self.t
        f = self.il.func()
        return t.cstr(t.u32(t.u32(f) + 4), 400)

    def _liveness(self, t, c):
        nm = self._name()
        self.cur = None
        if "rt_fn" not in nm:
            return
        super()._liveness(t, c)
        self.cur["name"] = nm
        self.il.reset()
        self.by[nm] = self.cur

    def _best(self, t, c):
        if self.cur is not None and self.cur["order"]:
            self.cur["order"][-1]["best"] = self.cur["order"][-1].get("best", 0) + 1

    def _prio(self, t, c):
        r = super()._prio(t, c)
        if self.cur is not None:
            self.cur["ops"] = self._ops()                     # lifetimes and tuple numbers as the allocator sees them
            # registers written or read by name in the list (calls, parameters)
        return r

    def _ops(self):
        """{tuple pointer: ([(lifetime, physical)] destinations, sources, copy?)}"""
        t, out, lt = self.t, {}, self.cur.setdefault("lts", {})

        def leaf(o, L):
            if o["k"] == 1:
                s = o["sym"]
                if s not in lt:
                    b = t.u32(s + 0xc) or s
                    lt[s] = (0 if self.il.sym(s)["phys"] else t.u32(b + 0x38), self.il.sym(s))
                n, y = lt[s]
                L.append((n, o.get("phys") or (y["id"] if y["phys"] else 0), y["name"]))
            elif o["k"] in (5, 6):
                for k in ("base", "index"):
                    if o.get(k):
                        leaf(self.il.leaf(o[k]), L)
        for r in self.il.read():
            if r["fl"] & 1:
                D, S = [], []
                for o in r["dst"]:
                    leaf(o, D if o["k"] == 1 else S)
                for o in r["src"]:
                    leaf(o, S)
                out[r["p"]] = (D, S, r["op"], r["line"])
        return out

    def _done(self, t, c, s):
        if self.cur is not None:
            try:
                self.cur["final"] = self._ops()
            except MemoryError:
                self.cur["final"] = None
        self.cur = None

    def _emitted(self, t, c, s=None):
        try:
            r = self.by.get(self._name())
        except MemoryError:
            return
        if r is None:
            return
        r["at"] = [(x["p"], x["sz"]) for x in self.il.read() if x["fl"] & 1 and 0 < x["sz"] < 32]


def joined(items):
    """the texts of one compiler run (as rcbatch.objects makes it)"""
    import rcobj
    head, seen, P = [], set(), []
    for k, x, va, size in items:
        h, b = rcbatch.parts(rcobj.raised(x, va))
        for ln in h:
            if ln not in seen:
                seen.add(ln)
                head.append(ln)
        P.append(rcbatch._EXT.sub(lambda m: "extern " if ";" in b[m.end():].split("\n", 1)[0] else "", b))
    return "\n".join(head + ["namespace N%d_ {\n%s\n}" % (n, b) for n, b in enumerate(P)]) + "\n"


def record(items, flags):
    """{key: allocator record} of texts that are known to compile"""
    R = Rec()
    r = R.trace(joined(items), flags)
    out = {}
    if r["rc"]:
        return out
    for nm, f in R.by.items():
        m = re.search(r"@N(\d+)_@@", nm)
        if m:
            out[items[int(m.group(1))][0]] = f
    return out


def plainkey(x):
    """an instruction without its registers and without what the linker fills in"""
    t = body(x)
    if t[0] == "j" or t.startswith("call 0x"):
        return t.split()[0]
    t = re.sub(r"\[rip[^\]]*\]", "[rip]", t)
    return TOK.sub(lambda m: m.group(0) if m.group(0) in "[]" else "R", t)


def pairing(G, O):
    """{our instruction number: the game's}, None when the instructions are not the same.  Order may differ inside a
    stretch without jumps, labels and calls (the scheduler)"""
    if len(G) != len(O):
        return None
    g, o = [plainkey(x) for x in G], [plainkey(x) for x in O]
    out, i, n = {}, 0, len(G)
    while i < n:
        j = i
        while j < n and not (g[j][0] == "j" or g[j].startswith(("call", "ret"))):
            j += 1
        if g[j:j + 1] != o[j:j + 1]:
            return None
        A, B = list(range(i, j)), list(range(i, j))
        if sorted(g[i:j]) != sorted(o[i:j]):
            return None
        for exact in (True, False):                           # the same registers first, then the nearest place
            for q in list(B):
                C = [k for k in A if g[k] == o[q] and (not exact or toks(body(G[k])) == toks(body(O[q])))]
                if C:
                    k = min(C, key=lambda k: abs(k - q))
                    out[q] = k
                    A.remove(k)
                    B.remove(q)
        if j < n:
            out[j] = j
        i = j + 1
    return out


def body(x):
    return re.sub(r"^\s*[0-9a-f]{4,} ", "", str(x))


def assign(rec, G, O):
    """{lifetime: {(our register, game register): [instruction numbers]}}"""
    out = {}
    F, at = rec.get("final") or {}, [p for p, _z in rec.get("at") or ()]
    rec["fit"] = (len(at), len(O))
    rec["num"] = {}
    M = pairing(G, O)
    for i, o in enumerate(O):
        g = G[M[i]]
        p = at[i] if i < len(at) else None
        if p not in F:
            continue
        rec["num"][p] = i
        D, S = F[p][0], F[p][1]
        a, b = toks(body(o)), toks(body(g))
        if len(a) != len(b):
            continue
        mn = o.mn
        for j, ((r, m), (q, _m)) in enumerate(zip(a, b)):
            L = S if m or j or mn in RO else D + ([] if mn in WO else S)
            for lt, ph, _n in L:
                if lt and pname(ph) == r:
                    out.setdefault(lt, {}).setdefault((r, q), []).append(i)
    return out


def study(items, flags):
    """reports for texts with the flags of one compiler run"""
    X = rcbatch.run(items, flags)
    out, todo = {}, []
    for it in items:
        r = X.get(it[0]) or {}
        if not r.get("ok"):
            out[it[0]] = {"why": "error"}
        elif rcread.dist(r) == 0:
            out[it[0]] = {"why": "exact"}
        elif pairing(r["G"], r["O"]) is None:
            out[it[0]] = {"why": "other instructions", "rows": rcread.dist(r)}
        else:
            todo.append(it)
    if todo:
        T = record(todo, flags)
        for it in todo:
            f = T.get(it[0])
            r = X[it[0]]
            if f is None or not f.get("final") or not f.get("at"):
                out[it[0]] = {"why": "no record"}
            else:
                out[it[0]] = root(f, r["G"], r["O"])
                out[it[0]]["rows"] = rcread.dist(r)
    return out


def root(rec, G, O):
    A = assign(rec, G, O)
    out = {"reg": True, "rec": rec, "A": A, "G": G, "O": O, "root": None}
    game = {}
    for lt, V in A.items():
        n = {}
        for (r, q), I in V.items():
            n[q] = n.get(q, 0) + len(I)
        game[lt] = n
    out["game"] = game
    for k, d in enumerate(rec["order"]):
        V = A.get(d["idx"])
        if not V:
            continue
        got = {pname(x["reg"]) for x in d["tries"]}
        bad = [(r, q) for r, q in V if r != q]
        if bad and out["root"] is None:
            out["first"] = k if out.get("first") is None else out["first"]
            if any(r in got for r, q in bad):                 # a register the allocator gave, not one a later step put in
                out["root"] = k
                break
    return out


def show(rep, every=False):
    if not rep.get("reg"):
        print(rep)
        return
    rec, A = rep["rec"], rep["A"]
    for k, d in enumerate(rec["order"]):
        V = A.get(d["idx"], {})
        mark = "ROOT" if k == rep["root"] else " diff" if any(r != q for r, q in V) else ""
        if not every and rep["root"] is not None and k > rep["root"] + 12 and not mark:
            continue
        s = d["sym"]
        B = rec["blocks"]
        tb = {r["i"]: r["blk"] for r in rec["tuples"]}
        print("#%-3d lt%-3d %-8s sz%d %s prio %-5d [%d..%d] b%d..%d %s ap %s%s ours>game %s  %s" % (
            k, d["idx"], s["name"] or "t%d" % s["id"], s["size"], "one" if tb[d["start"]] == tb[d["end"]] else "many", d["prio"], d["start"],
            d["end"], tb[d["start"]], tb[d["end"]], d["ranges"] if len(d["ranges"]) > 1 else "", d["apps"][:12],
            " partner " + pname(d["partner"]) if "partner" in d else "",
            " ".join("%s>%s@%s" % (r, q, ",".join(map(str, I[:4]))) for (r, q), I in V.items()), mark))
        if mark:
            for x in d["tries"]:
                print("        [%d..%d] offered %s -> %s%s" % (x["start"], x["end"], [pname(p) for p in x["pref"]], pname(x["reg"]),
                                                               "" if x["full"] else " (partial)"))
                if x.get("walk"):
                    print("          walk", "; ".join("%s%s%s" % (pname(r), F, " win%s" % W if W else "") for r, F, W in x["walk"][:9]))


def meet(A, B):
    return any(a < d and c < b for a, b in A for c, d in B)


def near(A, B):
    """tuples between two lifetimes that do not meet"""
    return min(max(c - b, a - d) for a, b in A for c, d in B)


PAIR = re.compile(r"\[(r\w+) \+ (r\w+)(?=[ \]])")


def sameaddr(t):
    return PAIR.sub(lambda m: "[" + " + ".join(sorted(m.groups())), t)


def reason(rep):
    """(class, details) of the root"""
    k = rep["root"]
    if k is not None:
        M = pairing(rep["G"], rep["O"])
        if all(sameaddr(body(o)) == sameaddr(body(rep["G"][M[i]])) for i, o in enumerate(rep["O"]) if o.mn[0] != "j" and o.mn != "call"):
            return "address operands swapped", ""             # [a+b] and [b+a]: no decision of the allocator
    if k is None:
        M = pairing(rep["G"], rep["O"])
        if rep.get("first") is not None:
            return "changed after the allocator", ""
        return "order of instructions only" if any(a != b for a, b in M.items()) else "no register seen", ""
    rec, A, game = rep["rec"], rep["A"], rep["game"]
    d = rec["order"][k]
    got = {pname(x["reg"]) for x in d["tries"]}
    bad = sorted((I[0], r, q) for (r, q), I in A[d["idx"]].items() if r != q and r in got)
    at, ro, rg = bad[0]
    rep["ro"], rep["rg"], rep["at"] = ro, rg, at
    tb = {r["i"]: r["blk"] for r in rec["tuples"]}
    one = lambda x: tb[x["start"]] == tb[x["end"]]
    if any(not x["full"] for x in d["tries"]) or len(d["tries"]) > 1:
        return "split", "%s>%s" % (ro, rg)
    if not d["tries"]:
        return "no try", ""
    x = d["tries"][-1]
    if x["reg"] == 0 or pname(x["reg"]) != ro:
        return "other register recorded", "%s %s" % (pname(x["reg"]), ro)
    off = [pname(p) for p in x["pref"]]
    G = lambda e: max(game.get(e["idx"], {"": 0}).items(), key=lambda v: v[1])[0]
    late = [e for e in rec["order"][k + 1:] if G(e) == ro]
    Y = [e for e in late if meet(e["ranges"], d["ranges"])]
    fl = ro.startswith("xmm")
    t = "f " if fl else "s " if ro in SAVED and rg in SAVED else ""
    if Y:
        y = Y[0]
        rep["y"] = y
        if (one(y), one(d)) == (True, True):
            w = "tie" if y["prio"] == d["prio"] else "one block, priority %+d" % (y["prio"] - d["prio"])
            c = "order tie" if y["prio"] == d["prio"] else "order one-block"
        else:
            w = "%s/%s prio %d %d" % ("one" if one(d) else "many", "one" if one(y) else "many", d["prio"], y["prio"])
            c = "order many" if not one(d) and not one(y) else "order mixed"
        if ro in off:
            c += " (ours partner)"
        if rg in off:
            c += " (game partner)"
        return t + c, "%s>%s %s y=%s" % (ro, rg, w, y["sym"]["name"] or "t%d" % y["sym"]["id"])
    if rg in off:
        return t + "partner blocked in ours", "%s>%s" % (ro, rg)
    a, e = d["ranges"][0][0], d["ranges"][-1][1]
    W = {pname(r): (n, F, w) for n, (r, F, w) in enumerate(x.get("walk") or [])}
    N = [q for q in late if near(q["ranges"], d["ranges"]) <= 12]
    ny = min(N, key=lambda q: near(q["ranges"], d["ranges"])) if N else None
    rep["ny"] = ny
    if ro in off:
        return t + "ours partner", "%s>%s%s" % (ro, rg, " later %d" % near(ny["ranges"], d["ranges"]) if ny else "")
    if rg in W and ro in W:
        n, F, w = W[rg]
        cov = all(any(lo <= p and hi >= q for lo, hi in F) for p, q in d["ranges"])
        if cov and w:
            return t + "window in ours", "%s>%s" % (ro, rg)
        if cov and a - min(lo for lo, hi in F if hi >= a) < 1 and n < W[ro][0]:
            return t + "gap in ours", "%s>%s" % (ro, rg)
        if n > W[ro][0] and not (rg in SAVED and ro not in SAVED):
            m, F0, _w = W[ro]
            free = [f for f in F0 if f[0] <= a and f[1] >= e]
            rep["free"] = free
            return t + "ours free, busy in game", "%s>%s %s%s" % (ro, rg, [(a - lo, hi - e) for lo, hi in free], " y %d" % near(ny["ranges"], d["ranges"]) if ny else "")
        if not cov:
            Z = [q for q in rec["order"][:k] if G(q) == rg and meet(q["ranges"], d["ranges"])]
            rep["z"] = Z[0] if Z else None
            return t + "busy in ours", "%s>%s by %s" % (ro, rg, (Z[0]["sym"]["name"] or "t%d" % Z[0]["sym"]["id"]) if Z else "a fixed register")
        return t + "free in both", "%s>%s %s" % (ro, rg, F)
    return t + "not in the walk", "%s>%s" % (ro, rg)


def roots(rep):
    """numbers of our instructions that the root decision is about -> (first ring, second ring)

    First ring: the root lifetime and the one that holds its register in the game's text (the later one of the two decisions).
    Second ring: what lies in front when the tuple numbers decide (preference window, gap)."""
    if not rep.get("reg") or rep["root"] is None:
        return None
    try:
        c, _w = reason(rep)
    except Exception:
        return None
    A = rep["A"]
    at = lambda e: {i for I in A.get(e["idx"], {}).values() for i in I} if e else set()
    d = rep["rec"]["order"][rep["root"]]
    one = at(d) | at(rep.get("y")) | at(rep.get("z"))
    if not one:
        one = {rep.get("at", 0)}
    two = set(at(rep.get("ny")))
    if "window" in c or "gap" in c or "free" in c or "partner" in c:
        two |= set(range(max(0, min(one) - 16), min(one)))
    return one, two - one


def lines(text, va, size, flags):
    """lines of the text behind the root of a pure register difference -> (first ring, second ring), None: other differences"""
    try:
        rep = study([(0, text, va, size)], list(flags))[0]
    except Exception:
        return None
    R = roots(rep)
    if R is None:
        return None
    O = rep["O"]
    return [{O[i].line for i in r if i < len(O) and O[i].line} for r in R]


def main(argv):
    import rctruth
    a = argv[0]
    o = dict(x.split("=", 1) for x in argv[1:] if "=" in x)
    t = rcread.start(a, o)
    size = rctruth.size_of(a)
    i = t.index("rt_fn(")
    print(t[t.rindex("\n", 0, i) + 1:])
    rep = study([(0, t, int(a, 16), size)], list(rcread.L0_flags(a)[0]))[0]
    if rep.get("reg"):
        nu = {}
        P = rep["rec"]["tuples"]
        for r in P:
            if r["p"] in rep["rec"]["num"]:
                nu.setdefault(rep["rec"]["num"][r["p"]], r["i"])
        for i, (g, q) in enumerate(zip(rep["G"], rep["O"])):
            print("%3d t%-4s %-44s %s" % (i, nu.get(i, ""), body(q), "" if body(g) == body(q) else body(g)))
        print("reason", reason(rep))
    show(rep, "all" in argv)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
