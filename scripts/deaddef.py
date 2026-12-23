"""deaddef.py N SEED [first=first6] : register definitions of the game's code nobody reads (liveness over the whole function), by instruction and by what
follows.  The optimizer deletes dead values; one that is still there lost its reader behind it (copied endings, late flow changes).
A call counts as reading rcx rdx r8 r9 xmm0-3, a return rax xmm0 and the callee-saved registers, so only certain cases are counted"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import random
import sys

import capstone
import rcpe
import rctruth
from capstone import x86 as X

F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
F = [(int(f["address"], 16), f["size"]) for f in F if 24 <= f["size"] <= 900]
random.Random(int(sys.argv[2])).shuffle(F)
K = dict(a.split("=", 1) for a in sys.argv[3:] if "=" in a)
im = rcpe.image()
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
md.detail = True
FAM = {}
for r in ("ax", "bx", "cx", "dx"):
    for n in ("r" + r, "e" + r, r, r[0] + "l", r[0] + "h"):
        FAM[n] = "r" + r
for r in ("si", "di", "bp", "sp"):
    for n in ("r" + r, "e" + r, r, r + "l"):
        FAM[n] = "r" + r
for k in range(8, 16):
    for n in ("r%d" % k, "r%dd" % k, "r%dw" % k, "r%db" % k):
        FAM[n] = "r%d" % k
for k in range(16):
    FAM["xmm%d" % k] = "xmm%d" % k
NAME = {}


def fam(i):
    if i not in NAME:
        NAME[i] = FAM.get(md.reg_name(i))
    return NAME[i]


CALLR = {"rcx", "rdx", "r8", "r9", "xmm0", "xmm1", "xmm2", "xmm3", "rsp"}
CALLW = {"rax", "rcx", "rdx", "r8", "r9", "r10", "r11", "xmm0", "xmm1", "xmm2", "xmm3", "xmm4", "xmm5"}
RETR = {"rax", "xmm0", "rbx", "rsi", "rdi", "rbp", "rsp", "r12", "r13", "r14", "r15"} | {"xmm%d" % k for k in range(6, 16)}
ALL = set(FAM.values())
PURE = ("lea", "mov", "movzx", "movsx", "movsxd", "movaps", "movss", "movsd", "xor", "or", "add", "sub", "inc", "dec", "and", "movd", "movq", "shl", "shr", "neg", "xorps")
C, EX, nf, nd = collections.Counter(), collections.defaultdict(list), 0, 0
for va, z in F[:int(sys.argv[1])]:
    I = list(md.disasm(im.read(va, z), va))
    if not I or any(x.mnemonic == "jmp" and x.operands[0].type != X.X86_OP_IMM for x in I):
        continue
    nf += 1
    at = {x.address: k for k, x in enumerate(I)}
    U, D, S = [], [], []
    for k, x in enumerate(I):
        r, w = x.regs_access()
        r, w = {fam(q) for q in r} - {None}, {fam(q) for q in w} - {None}
        m = x.mnemonic
        nx = [k + 1] if k + 1 < len(I) else []
        if m == "call":
            r, w = r | CALLR, CALLW
        elif m.startswith("ret"):
            r, w, nx = RETR, set(), []
        elif m[0] == "j":
            t = at.get(x.operands[0].imm)
            if t is None:                                     # leaves the function
                r = r | RETR | CALLR
            nx = ([] if m == "jmp" else nx) + ([t] if t is not None else [])
        elif m in ("xor", "xorps", "pxor") and len(x.operands) == 2 and x.op_str.split(", ")[0] == x.op_str.split(", ")[1]:
            r = set()
        elif x.operands and x.operands[0].type == X.X86_OP_REG and x.operands[0].size < 4 and m not in ("setcc",):
            r = r | w                                         # a part written: the rest lives on
        if m.startswith("cmov"):
            r = r | w
        U.append(r)
        D.append(w)
        S.append(nx)
    if I[-1].mnemonic not in ("ret", "jmp", "int3") and S[-1] == []:
        U[-1] = U[-1] | ALL
    L = [set() for _ in I]
    ch = True
    while ch:
        ch = False
        for k in range(len(I) - 1, -1, -1):
            o = set().union(*[L[t] for t in S[k]]) if S[k] else set()
            n = U[k] | (o - D[k])
            if n != L[k]:
                L[k] = n
                ch = True
    hit = False
    for k, x in enumerate(I):
        if x.mnemonic not in PURE or not x.operands or x.operands[0].type != X.X86_OP_REG:
            continue
        d = fam(x.operands[0].reg)
        o = set().union(*[L[t] for t in S[k]]) if S[k] else set()
        if d and d not in o and S[k] and I[k].mnemonic not in ("add", "sub", "inc", "dec", "and", "or", "shl", "shr", "neg") and not any(D[t] & {"rflags"} for t in S[k]):
            src = x.operands[1] if len(x.operands) > 1 else None
            kind = x.mnemonic + (" imm" if src is not None and src.type == X.X86_OP_IMM else " mem" if src is not None and src.type == X.X86_OP_MEM else " reg")
            if kind == "xor reg" and x.op_str.split(", ")[0] != x.op_str.split(", ")[1]:
                continue
            j, how = k, "end"
            while S[j] and len(S[j]) == 1:                    # what comes first on the straight way
                j = S[j][0]
                if d in D[j]:
                    how = "written again"
                    break
                if I[j].mnemonic.startswith("ret"):
                    how = "return"
                    break
                if j <= k:
                    break
            C[(kind, how)] += 1
            EX[(kind, how)].append("%#x" % va)
            hit = True
    nd += hit
print("%d functions, %d (%.1f %%) with a dead definition" % (nf, nd, 100.0 * nd / nf))
ok = {}
try:
    ok = {r[0]: r[2] for r in json.load(open(in_project("runs/low/%s.json") % K.get("first", "first6")))}
except Exception:
    pass
for q, c in C.most_common(24):
    A = sorted(set(EX[q]))
    print("%5d %-14s %-14s functions %4d  in first6: exact %d, missed %d  %s" % (
        c, q[0], q[1], len(A), sum(ok.get(a) == 0 for a in A), sum(a in ok and ok[a] != 0 for a in A), [a for a in A if rctruth.has_truth(a)][:5]))
