"""rcord: the scheduler's own record of a compile, laid beside the game's order.

capture(text, flags) -> {name: {"list": [tuple, final order], "blocks": [block]}}
    block = {"nodes": [node, order in front of the scheduler]}; node = {"t" tuple, "i" position, "st" static priority, "h" height,
    "ns" successors, "np" predecessors, "fl" flags, "lat" .., "succ": [(tuple, latency, kind, breakable)]}
first(addr, text, flags) -> the first pick of every block that differs, with the scheduler's reason
CLI: rcord.py ADDR [k=v ..]
"""
import collections
import json
import re
import struct
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcbatch  # noqa: E402
import rcil  # noqa: E402
import rctrace  # noqa: E402

CC = 0xff                                                    # a conditional jump


def capture(text, flags, timeout=300, only=None):
    t = rctrace.Tracer()
    il = rcil.IL(t)
    out, cur = {}, {}

    def fname():
        return t.cstr(t.u32(t.u32(il.func()) + 4), 400)

    def graph(t, c):
        try:
            n = fname()
            if only and only not in n:
                return None
            g = c.ecx
            head, tail = t.u32(g), t.u32(g + 4)
            B, p, k = [], head, 0
            while p and k < 200:
                b = t.mem(p, 0x44)
                tup, = struct.unpack_from("<I", b, 0x1c)
                st, dy, ea = struct.unpack_from("<III", b, 0x2c)
                np, ns, sp = struct.unpack_from("<HHH", b, 0x24)
                h, i = struct.unpack_from("<HH", b, 0x38)
                S, e = [], struct.unpack_from("<I", b, 0xc)[0]
                while e and len(S) < 400:
                    x = t.mem(e, 0x18)
                    to, = struct.unpack_from("<I", x, 0xc)
                    lat, kd = struct.unpack_from("<HB", x, 0x14)
                    S.append((to, lat, kd))
                    e, = struct.unpack_from("<I", x, 0)
                op = t.u32(tup + 8) & 0xffff if tup else 0
                mem = []
                if tup and t.u8(tup + 0xd) & 1:
                    for q in struct.unpack("<II", t.mem(tup + 0x30, 8)):
                        m = 0
                        while q and m < 40:
                            y = t.mem(q, 0x40)
                            if y[0xc] == 6:
                                al, = struct.unpack_from("<I", y, 0x28)
                                lo = t.u32(t.tls() + 0xec48)
                                z = struct.unpack("<IIIi", t.mem(t.u32(t.tls() + 0xec1c) + 16 * (al - lo), 16)) if al >= lo else None
                                mem.append((al, z, struct.unpack_from("<I", y, 0x10)[0], struct.unpack_from("<I", y, 0x1c)[0]))
                            q, m = struct.unpack_from("<I", y, 4)[0], m + 1
                B.append({"p": p, "t": tup, "i": i, "st": st, "h": h, "ns": ns, "np": np, "sp": sp, "fl": b[0x40], "u": b[0x3c],
                          "fu": struct.unpack_from("<H", b, 0x3e)[0], "succ": S, "op": op, "mem": mem})
                if p == tail:
                    break
                p, = struct.unpack_from("<I", b, 0)
                k += 1
            out.setdefault(n, {"list": [], "blocks": []})["blocks"].append({"nodes": B, "ready": []})
        except MemoryError:
            pass
        return None

    def ready(t, c, saved):
        """the ready list of a cycle with the dynamic priorities, in the order the picks are tried"""
        try:
            n = fname()
            if n not in out or not out[n]["blocks"]:
                return
            p, R = t.u32(t.tls() + 0x11420), []
            while p and len(R) < 100:
                b = t.mem(p, 0x44)
                R.append((p, struct.unpack_from("<I", b, 0x30)[0], struct.unpack_from("<I", b, 0x34)[0]))
                p, = struct.unpack_from("<I", b, 0x10)
            out[n]["blocks"][-1]["ready"].append((saved, R))
        except MemoryError:
            pass

    def done(t, c, saved):
        try:
            n = fname()
            if n not in out:
                return
            f = il.func()
            p, L = t.u32(t.u32(t.u32(f + 8)) + 0x1c), []
            while p and len(L) < 100000:
                b = t.mem(p, 0x10)
                if b[0xd] & 1:
                    L.append((p, struct.unpack_from("<I", b, 8)[0] & 0xffff, b[0xc]))
                p, = struct.unpack_from("<I", b, 4)
            out[n]["list"] = L
        except MemoryError:
            pass
    t.on("SchSchedGraph", enter=graph)
    t.on("SchmdComputeDynamicPriority", enter=lambda t, c: c.edx + 1, leave=ready)
    t.on(0x100bf7e0, enter=lambda t, c: 1, leave=done)
    r = t.run(text, list(flags), timeout=timeout)
    return {"rc": r["rc"], "out": r.get("out", ""), "funcs": out}


R64 = "rax rcx rdx rbx rsi rdi rbp r8 r9 r10 r11 r12 r13 r14 r15".split()
FAM = {}
for r in R64:
    if r[1:].isdigit():
        for s in ("", "d", "w", "b"):
            FAM[r + s] = r
    else:
        b = r[1:]
        for s in {r, "e" + b, b, b + "l", b[0] + "l"}:
            FAM.setdefault(s, r)


def txt(x):
    return re.sub(r"^[0-9a-f]+ ", "", str(x).strip())


def form(s):
    """an instruction without registers (stack offsets too)"""
    s = re.sub(r"\[rsp[^\]]*\]|\[rbp [^\]]*\]", "[S]", s)
    s = re.sub(r"\bxmm\d+\b", "x", s)
    s = re.sub(r"\b[a-z][a-z0-9]*\b", lambda m: "r" if m.group(0) in FAM else m.group(0), s)
    if s.startswith("j") or s.startswith("call 0x"):
        s = s.split()[0]
    return re.sub(r"\[(?:0x14[0-9a-f]{7}|rip[^\]]*)\]", "[G]", s)


def cls(s):
    """ld load, st store, fl compare / test, mv register copy, k constant, lea, call, j, alu"""
    m, _, o = s.partition(" ")
    a = o.split(", ")
    if m in ("cmp", "test", "comiss", "ucomiss", "comisd", "ucomisd", "bt"):
        return "fl"
    if m == "lea":
        return "lea"
    if m == "call" or m[0] == "j":
        return m[:4] if m == "call" else "j"
    if "[" in a[0]:
        return "st"
    if "[" in o:
        return "ld"
    if m in ("mov", "movaps", "movzx", "movsxd", "movsx") and len(a) == 2:
        return "k" if a[1][0].isdigit() else "mv"
    return "k" if m.startswith("xor") and len(set(a)) == 1 else "alu"


def pair(G, O):
    """game instruction -> our instruction, inside runs between common jumps / calls: equal text first, then equal form"""
    g, o = [txt(x) for x in G], [txt(x) for x in O]
    M, used = {}, set()
    for f in (lambda s: s, form):
        P = collections.defaultdict(list)
        for j, s in enumerate(o):
            if j not in used:
                P[f(s)].append(j)
        for i, s in enumerate(g):
            if i in M or not P.get(f(s)):
                continue
            # the occurrence with the nearest neighbours
            prev = max((k for k in M if k < i), default=None)
            want = i if prev is None else M[prev] + i - prev
            j = min(P[f(s)], key=lambda j: abs(j - want))
            M[i] = j
            used.add(j)
            P[f(s)].remove(j)
    return M


KIND = {0: "none"}


def reason(B, picked, a, b):
    """why the scheduler took b (ours) and not a (the game's) when `picked` were out"""
    N = {n["p"]: n for n in B["nodes"]}
    A, C = N[a], N[b]
    block = [(n, e) for n in B["nodes"] for e in n["succ"] if e[0] == a and n["p"] not in picked and n["t"]]
    if block:
        # follow to the root: which unpicked predecessors of a hold it
        return "waits", [(n["p"], e[1], e[2]) for n, e in block]
    if A["st"] == C["st"]:
        return "tie", []
    w = []
    if (A["st"] ^ C["st"]) >> 23:
        w.append("B")
    elif (A["st"] ^ C["st"]) >> 15 & 0xff:
        w.append("L")
    elif (A["st"] ^ C["st"]) >> 10 & 31:
        w.append("nsucc")
    elif (A["st"] ^ C["st"]) >> 5 & 31:
        w.append("height")
    else:
        w.append("low")
    return ("prio " if C["st"] > A["st"] else "late ") + w[0], [A["st"], C["st"]]


def record(addr, text, flags, size=None):
    import rctruth
    va = int(addr, 16)
    size = size or rctruth.size_of(addr)
    r = rcbatch.run([(0, text, va, size)], flags)[0]
    if not r.get("ok"):
        return None
    c = capture(text, flags)
    f = next((v for k, v in c["funcs"].items() if "rt_fn" in k), None)
    if f is None:
        return {"err": "no record", "r": r}
    O = [x for x in r["O"] if not txt(x).startswith("nop")]
    G = [x for x in r["G"] if not txt(x).startswith("nop")]
    return {"r": r, "f": f, "O": O, "G": G}


def firsts(R):
    """[(block, game instruction, our instruction, reason, detail, state)] the first differing pick of every block"""
    f, O, G = R["f"], R["O"], R["G"]
    L = [x for x in f["list"] if x[2] not in (0x17, 0x18, 0x16)]
    if len(L) != len(O):
        return "count %d tuples %d instructions" % (len(L), len(O))
    at = {x[0]: i for i, x in enumerate(L)}
    M = pair(G, O)
    back = {j: i for i, j in M.items()}
    out = []
    for n, B in enumerate(f["blocks"]):
        T = [x for x in B["nodes"] if x["t"] in at]
        if len(T) < 2:
            continue
        ours = sorted(T, key=lambda x: at[x["t"]])
        have = [x for x in ours if at[x["t"]] in back]
        game = sorted(have, key=lambda x: back[at[x["t"]]])
        for k, (a, b) in enumerate(zip(game, have)):
            if a is not b:
                pk = {x["p"] for x in have[:k]} | {x["p"] for x in ours if x not in have}
                w, d = reason(B, pk, a["p"], b["p"])
                N = {x["p"]: x for x in T}
                if w == "waits":
                    d = [(txt(O[at[N[p]["t"]]]) if p in N else "?", l, "%02x" % kd) for p, l, kd in d]
                    kinds = {x[2] for x in d}
                out.append((n, a, b, w, d, len(have) == len(T)))
                break
    return out


def show(addr, opts):
    import rcread
    t = rcread.start(addr, opts)
    t = t[0] if isinstance(t, tuple) else t
    fl = list(rcread.L0_flags(addr)[0])
    R = record(addr, t, fl)
    i = t.index("rt_fn(")
    print(t[t.rindex("\n", 0, i) + 1:])
    print("rows", rcread.dist(R["r"]))
    F = firsts(R)
    if isinstance(F, str):
        print(F)
        return
    f, O, G = R["f"], R["O"], R["G"]
    L = [x for x in f["list"] if x[2] not in (0x17, 0x18, 0x16)]
    at = {x[0]: i for i, x in enumerate(L)}
    M = {j: i for i, j in pair(G, O).items()}
    for n, a, b, w, d, whole in F:
        B = f["blocks"][n]
        print("block", n, "game picks <%s>" % txt(O[at[a["t"]]]), "ours <%s>" % txt(O[at[b["t"]]]), w, d, "" if whole else "(partial)")
        N = {x["p"]: k for k, x in enumerate(B["nodes"])}
        ops = {x["p"]: x for x in B["nodes"]}
        for x in B["nodes"]:
            if x["t"] in at:
                j = at[x["t"]]
                print("   %2d ours %3d game %4s  st %06x h %2d ns %d fl %x fu %d u %d  %-46s -> %s" % (
                    x["i"], j, M.get(j), x["st"], x["h"], x["ns"], x["fl"], x["fu"], x["u"], txt(O[j])[:46],
                    " ".join("%d:%d/%02x" % (N[e[0]], e[1], e[2]) for e in x["succ"] if e[0] in N)) +
                    "".join("  {%d %s %x%s}" % (al, z, ty, " vol" if f & 0x2000 else "") for al, z, ty, f in x["mem"]))


if __name__ == "__main__":
    show(sys.argv[1], dict(x.split("=", 1) for x in sys.argv[2:]))
