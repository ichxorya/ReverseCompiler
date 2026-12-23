"""rceh: the C++ exception tables of the game's functions (FuncInfo of __CxxFrameHandler3): states, what unwinding a state
does (funclet: destructor of a frame object, delete of a new block, inlined body), and where the states hold in the code

  rceh.py show ADDR          tables of one function with its funclets
  rceh.py survey             forms of the funclets over the whole game
"""
import collections
import json
import re
import struct
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcpe  # noqa: E402


def info(va):
    """tables of the function at va, or None: {"states": [(to, action va or 0)], "ip": [(va, state)], "tries": n, "help": offset}"""
    im = rcpe.image()
    u = im.unwind(va)
    if not u or u["handler_rva"] not in rcpe.cxx_handlers():
        return None
    b = im.base
    rva = struct.unpack("<I", im.read(b + u["lsda_rva"], 4))[0]
    magic, n, um, nt, tm, ni, ipm, help_ = struct.unpack("<IiIIIIIi", im.read(b + rva, 32))
    if magic & 0x1fffffff not in (0x19930520, 0x19930521, 0x19930522) or n > 4000 or ni > 100000:
        return None
    st = []
    for i in range(n):
        to, act = struct.unpack("<iI", im.read(b + um + 8 * i, 8))
        st.append((to, b + act if act else 0))
    ip = []
    for i in range(ni):
        a, s = struct.unpack("<Ii", im.read(b + ipm + 8 * i, 8))
        ip.append((b + a, s))
    tr = []
    for i in range(nt):
        lo, hi, chi, nc, ca = struct.unpack("<iiiiI", im.read(b + tm + 20 * i, 20))
        hs = []
        for j in range(nc):
            adj, ty, off, h, fr = struct.unpack("<IIiIi", im.read(b + ca + 20 * j, 20))
            hs.append((adj, b + ty if ty else 0, off, b + h, fr))
        tr.append((lo, hi, chi, hs))
    return {"states": st, "ip": ip, "tries": tr, "help": help_, "magic": magic, "prolog": u["prolog"], "frame_reg": u["frame_reg"]}


PARENTS = ROOT / "data" / "exc_ehparent.json"
_PAR = {}


def pieces():
    """{piece va: (parent va, "cleanup" | "catch", state | try block, number of the catch)} for the whole game.  A catch piece
    carries the tables of its parent in its own unwind record: it is no parent itself."""
    if not _PAR:
        if not PARENTS.exists():
            out = {}
            for f in json.load(open(ROOT / "local" / "f4check" / "function_index.json", encoding="utf-8"))["functions"]:
                va = int(f["address"], 16)
                try:
                    x = info(va) if f["kind"] == "pdata" else None
                except (struct.error, IndexError, ValueError, TypeError):
                    x = None
                if x is None or any(h[3] == va for t in x["tries"] for h in t[3]):
                    continue
                for k, (_to, act) in enumerate(x["states"]):
                    if act:
                        out.setdefault(act, (va, "cleanup", k, 0))
                for k, t in enumerate(x["tries"]):
                    for j, h in enumerate(t[3]):
                        out.setdefault(h[3], (va, "catch", k, j))
            json.dump({hex(a): [hex(p[0])] + list(p[1:]) for a, p in out.items()}, open(PARENTS, "w"))
        for a, p in json.load(open(PARENTS)).items():
            _PAR[int(a, 16)] = (int(p[0], 16), p[1], p[2], p[3])
    return _PAR


def parent(va):
    """the function a cleanup or catch piece belongs to: (its va, kind, state or try block, number of the catch), or None"""
    return pieces().get(va)


def owner(addr):
    """the address (text) of the function whose source text holds the code at addr: the parent of a piece, else addr itself"""
    p = parent(int(addr, 16))
    return addr if p is None else hex(p[0])


_ROWS = {}


def funclet(va):
    """(kind, frame offset, callee va, rows) of a cleanup funclet; kind: obj = destructor of the object at the frame offset,
    ptr = call with a pointer kept in the frame, body = anything else"""
    if va in _ROWS:
        return _ROWS[va]
    import rccmp
    im = rcpe.image()
    rf = im.runtime_function(va)
    size = rf[1] - rf[0] if rf and im.base + rf[0] == va else 64
    rows = rccmp.game(va, size)
    T = []
    for r in rows:
        T.append((r.mn, r.ops))
        if r.mn in ("ret", "jmp") and not rf:
            break
    rows = rows[:len(T)]                                      # small ones have no record of their own: up to the jump
    core = [(m, o, r) for (m, o), r in zip(T, rows)]
    out = ("body", None, None, rows)
    calls = [x for x in core if x[0] in ("call", "jmp")]
    lea = [x for x in core if x[0] == "lea" and "rcx" in str(x[2])]
    out = classify(core, calls) + (rows,)
    _ROWS[va] = out
    return out


def classify(core, calls):
    P = []
    for m, o, r in core:
        t = str(r).split(None, 1)[1]
        if t.startswith(("push ", "pop ", "sub rsp", "add rsp", "mov rbp, rdx", "ret", "nop", "mov qword ptr [rsp + 0x10], rdx")):
            continue
        P.append((m, t, r))
    if len(P) == 2 and P[1][0] in ("call", "jmp") and P[0][1].startswith(("lea rcx, [rbp", "mov rcx, qword ptr [rbp", "lea rcx, [rdx", "mov rcx, qword ptr [rdx")):
        x = P[0][1]
        off = x[x.index("[") + 1:x.index("]")].replace(" ", "")
        off = int(off[3:], 16) if off[3:] else 0
        cal = P[1][1].split()[-1]
        m = re.match(r"^(?:call|jmp) qword ptr \[rip ([+-]) (0x[0-9a-f]+)\]$", P[1][1])
        if m:                                                 # an imported destructor
            cal = hex(P[1][2].addr + len(P[1][2].raw) + int(m.group(2), 16) * (1 if m.group(1) == "+" else -1))
        return ("obj" if P[0][0] == "lea" else "ptr"), off, cal
    if len(P) == 3 and P[2][0] in ("call", "jmp") and P[0][1].startswith("mov rcx, qword ptr [r") and P[1][1].startswith("add rcx"):
        x = P[0][1]
        off = int(x[x.index("[") + 4:x.index("]")].replace(" ", "") or "0", 16)
        return "member", off, P[2][1].split()[-1]
    if not P:
        return "empty", None, None
    return "body", None, len(P)


# ---- the frame the funclets see
def depth(va):
    """bytes between the frame base the funclets use and the place of the return address"""
    im = rcpe.image()
    rf = im.runtime_function(va)
    o = im.off(rf[2])
    _vf, _prolog, n, _fr = struct.unpack_from("<BBBB", im.b, o)
    p, i, t = o + 4, 0, 0
    while i < n:
        _co, x = struct.unpack_from("<BB", im.b, p + 2 * i)
        op, inf = x & 15, x >> 4
        i += 1
        if op == 0:
            t += 8
        elif op == 1 and inf == 0:
            t += 8 * struct.unpack_from("<H", im.b, p + 2 * i)[0]
            i += 1
        elif op == 1:
            t += struct.unpack_from("<I", im.b, p + 2 * i)[0]
            i += 2
        elif op == 2:
            t += 8 * inf + 8
        elif op in (4, 8):
            i += 1
        elif op in (5, 9):
            i += 2
    return t


_CELLS = {}
CELL = re.compile(r"\[r(?:bp|dx)(?: ([+-]) (0x[0-9a-f]+|\d+))?\]")


def cells(va):
    """frame cells the funclets of the function use: ({entry offset: read}, {entry offset: address taken})"""
    if va in _CELLS:
        return _CELLS[va]
    x = info(va)
    R, A = {}, {}
    if x is not None:
        t = depth(va)
        for act in [a for _to, a in x["states"] if a] + [h[3] for q in x["tries"] for h in q[3]]:
            rdx = True                                        # the second argument is the frame of the parent
            for r in funclet(act)[3]:
                u = str(r).split(None, 1)[1]
                m = CELL.search(u)
                if m and (m.group(0).startswith("[rbp") or rdx):
                    o = int(m.group(2) or "0", 0) * (-1 if m.group(1) == "-" else 1) - t
                    (A if u.startswith("lea ") else R)[o] = True
                if re.match(r"\w+ [re]dx,", u):
                    rdx = False
    _CELLS[va] = R, A
    return R, A


def flagcells(va):
    """{entry offset of a flag cell: states whose piece tests it}: an object returned by value (or built under a condition) is
    destroyed by the cleanup code only when its bit in the flag is set"""
    x = info(va)
    out = {}
    if x is None:
        return out
    t = depth(va)
    for k, (_to, act) in enumerate(x["states"]):
        T = [str(r).split(None, 1)[1] for r in funclet(act)[3]] if act else []
        T = [u for u in T if not u.startswith(("push ", "sub rsp", "mov rbp, rdx", "mov qword ptr [rsp + 0x10], rdx"))]
        m = re.match(r"mov eax, dword ptr (\[.*\])$", T[0]) if T and "test eax, eax" in T else None
        m = CELL.search(m.group(1)) if m else None
        if m:
            out.setdefault(int(m.group(2) or "0", 0) * (-1 if m.group(1) == "-" else 1) - t, []).append(k)
    return out


def pins(va):
    """the frame cells (entry offsets) in which the cleanup code finds the address of an object it destroys, sorted"""
    x = info(va)
    out, H = set(), homes(va) if x else {}
    for _to, act in x["states"] if x else ():
        k, off, _cal, rows = funclet(act) if act else (None, None, None, None)
        if k in ("ptr", "member"):
            out.add(off - depth(va))
        elif k == "body":
            out |= {o for o in used(rows, depth(va))[0] if o in H}
    for t in x["tries"] if x else ():
        for h in t[3]:
            out |= set(used(funclet(h[3])[3], depth(va))[0])
    return sorted(out)


def caught(va):
    """the frame cells (entry offsets) the catch pieces read"""
    x = info(va)
    return {o for t in x["tries"] for h in t[3] for o in used(funclet(h[3])[3], depth(va))[0]} if x else set()


def homes(va):
    """{home cell (entry offset): register} of the parameters the function stores there in front of its prologue"""
    import rccmp
    out, up, ax = {}, 0, set()
    for r in rccmp.game(va, 64)[:9]:
        t = str(r).split(None, 1)[1]
        m = re.match(r"^mov qword ptr \[(rsp|rax|r11) \+ (0x[0-9a-f]+|\d+)\], (rcx|rdx|r8|r9)$", t)
        if m and (m.group(1) == "rsp" or m.group(1) in ax):
            o = int(m.group(2), 0) - (up if m.group(1) == "rsp" else 0)
            if {8: "rcx", 16: "rdx", 24: "r8", 32: "r9"}.get(o) == m.group(3):
                out[o] = m.group(3)
        elif t.startswith("push "):
            up += 8
        elif t in ("mov rax, rsp", "mov r11, rsp") and not up:
            ax.add(t[4:7].strip(","))
        elif t.startswith("sub rsp") or t.startswith(("call", "j", "ret")):
            break
    return out


def taken(va):
    """home cells in use: registers saved there by the prologue, cells the pieces read or take the address of, parameters stored there"""
    import rccmp
    out, t = set(cells(va)[0]) | set(cells(va)[1]) | set(homes(va)), depth(va)
    up = 0
    for r in rccmp.game(va, 96)[:18]:
        u = str(r).split(None, 1)[1]
        m = re.match(r"^mov qword ptr \[rsp \+ (0x[0-9a-f]+|\d+)\], (?:rbx|rsi|rdi|rbp|r1[2-5])$", u)
        if m:
            out.add(int(m.group(1), 0) - up)
        elif u.startswith("push "):
            up += 8
        elif u.startswith("sub rsp"):
            up = t
        elif u.startswith(("call", "j", "ret")):
            break
    return {c for c in out if c in (8, 16, 24, 32)}


def used(rows, t):
    """frame cells the code of a piece uses: ({entry offset: read}, {entry offset: address taken})"""
    R, A, rdx = {}, {}, True                                  # the second argument is the frame of the parent
    for r in rows:
        u = str(r).split(None, 1)[1]
        m = CELL.search(u)
        if m and (m.group(0).startswith("[rbp") or rdx):
            o = int(m.group(2) or "0", 0) * (-1 if m.group(1) == "-" else 1) - t
            (A if u.startswith("lea ") else R)[o] = True
        if re.match(r"\w+ [re]dx,", u):
            rdx = False
    return R, A


def added(rows):
    """the constant a funclet adds to the pointer it loads"""
    for r in rows:
        t = str(r).split(None, 1)[1]
        if t.startswith("add rcx, "):
            return int(t[9:], 0)
    return 0


def thunk(va):
    """an adjustor thunk `sub rcx, N; jmp F`: the compiler writes it for the vtable of the second base (at N) of a class that
    overrides a virtual function both bases have (the body takes the first base's this) -> the text of such a class, or None"""
    b = rcpe.image().read(va, 12)
    if b[:3] == b"\x48\x83\xe9" and b[4] == 0xe9:
        n, at = struct.unpack("<b", b[3:4])[0], 4
    elif b[:3] == b"\x48\x81\xe9" and b[7] == 0xe9:
        n, at = struct.unpack("<i", b[3:7])[0], 7
    else:
        return None
    if n < 8 or n % 8:
        return None
    f = "FUN_%x" % (va + at + 5 + struct.unpack("<i", b[at + 1:at + 5])[0])
    return ("struct A_ { virtual void %s();%s };\nstruct B_ { virtual void %s(); };\n"
            "struct rt_fn : A_, B_ { rt_fn(); virtual void %s(); };\nrt_fn::rt_fn() { }\nvoid rt_fn::%s() { }\n" % (
                f, " char b[%d];" % (n - 8) if n > 8 else "", f, f, f))


def survey():
    F = json.load(open(ROOT / "local" / "f4check" / "function_index.json", encoding="utf-8"))["functions"]
    n, kinds, states, tries, shapes, cl = 0, collections.Counter(), collections.Counter(), 0, collections.Counter(), collections.Counter()
    rec = {}
    for f in F:
        if f["kind"] != "pdata":
            continue
        va = int(f["address"], 16)
        try:
            x = info(va)
        except (struct.error, IndexError, ValueError, TypeError):
            x = None
        if x is None:
            continue
        n += 1
        states[min(len(x["states"]), 9)] += 1
        tries += bool(x["tries"])
        ks = []
        for to, act in x["states"]:
            if not act:
                ks.append("none")
                continue
            k = funclet(act)
            ks.append(k[0])
            kinds[k[0]] += 1
        t = tuple(sorted(collections.Counter(ks).items()))
        shapes[" ".join("%s%d" % (k, min(c, 3)) for k, c in t)] += 1
        rec["0x%x" % va] = {"size": f["size"], "kinds": ks, "tries": len(x["tries"]), "ip": len(x["ip"]), "help": x["help"]}
    json.dump(rec, open(ROOT / "data" / "eh.json", "w"))
    print(n, "functions with C++ exception tables,", tries, "with a try block")
    print("states", sorted(states.items()))
    print("funclets", kinds.most_common())
    print("shapes", shapes.most_common(25))


def show(a):
    x = info(int(a, 16))
    if x is None:
        print("no C++ exception tables")
        return
    print("help slot %#x prolog %d frame register %d tries %s" % (x["help"], x["prolog"], x["frame_reg"], x["tries"]))
    for i, (to, act) in enumerate(x["states"]):
        k = funclet(act) if act else ("none", None, None, [])
        print("state %d -> %d  %x %s %s %s" % (i, to, act, k[0], "%#x" % k[1] if k[1] is not None else "", k[2]))
        if k[0] == "body":
            for r in k[3]:
                print("        ", str(r))
    print("ip", ["%x:%d" % y for y in x["ip"]])


if __name__ == "__main__":
    if sys.argv[1] == "survey":
        survey()
    else:
        for q in sys.argv[2:]:
            show(q)
