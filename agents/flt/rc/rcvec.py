"""rcvec: which instruction the compiler makes of each _mm_* intrinsic, asked of the compiler itself.

    rcvec.py make        one small function per intrinsic of data/intrin.json is compiled; an intrinsic that becomes
                         one instruction goes into data/vecops.json:
                         mnemonic -> [{name, ret, args, order, imm}]   order: argument k is operand order[k]
    rcvec.py show MN..   entries of a mnemonic
"""
import collections
import json
import pathlib
import re
import sys

from rcpath import ROOT  # noqa: E402
import rccl          # noqa: E402

OUT = ROOT / "data" / "vecops.json"
VEC = ("__m128", "__m128d", "__m128i")
MOVES = {"movaps", "movapd", "movdqa", "movups", "movupd", "movdqu", "ret", "mov", "lea"}
FLAGS = ["/O2", "/GS-", "/MD", "/EHsc", "/GR"]
IMM = 3


def func(k, d):
    """text of the function for one intrinsic"""
    P, A = [], []
    for i, t in enumerate(d["args"]):
        if i in d["const"]:
            A.append(str(IMM))
            continue
        P.append("%s a%d" % (t, i))
        A.append("a%d" % i)
    r = "" if d["ret"] == "void" else "return "
    return "extern \"C\" __declspec(noinline) %s q%d(%s) { %s%s(%s); }\n" % (d["ret"], k, ", ".join(P), r, d["name"], ", ".join(A))


def compiled(L):
    """{number: instructions}; functions the compiler refuses are left out"""
    out, todo = {}, [L]
    while todo:
        G = todo.pop()
        if not G:
            continue
        r = rccl.compile_text("#include <intrin.h>\n#include <immintrin.h>\n" + "".join(t for _k, t in G), FLAGS)
        if r["rc"] == 0:
            for k, _t in G:
                f = r["funcs"].get("q%d" % k)
                if f:
                    out[k] = [re.sub(r"\s+", " ", x.text).strip() for x in f["ins"]]
        elif len(G) > 1:
            bad = {int(n) - 3 for n in re.findall(r"c\.cpp\((\d+)\) : (?:fatal )?error", r["out"])} & set(range(len(G)))
            if bad:
                todo.append([g for n, g in enumerate(G) if n not in bad])
            else:
                todo += [G[:len(G) // 2], G[len(G) // 2:]]
    return out


def entry(d, L):
    """how the one instruction of an intrinsic takes its arguments"""
    where = {}                                                # register -> argument number
    regs = [("rcx", "ecx", "xmm0"), ("rdx", "edx", "xmm1"), ("r8", "r8d", "xmm2"), ("r9", "r9d", "xmm3")]
    var = [i for i in range(len(d["args"])) if i not in d["const"]]
    for n, i in enumerate(i for i in range(len(d["args"])) if i not in d["const"]):
        for r in regs[n] if n < 4 else ():
            where[r] = i
    real = []
    for t in L:
        mn, _, ops = t.partition(" ")
        O = [o.strip() for o in ops.split(",")] if ops else []
        if mn in MOVES:
            if len(O) == 2:
                src = re.search(r"\[(\w+)\]", O[1])
                a = where.get(src.group(1) if src else O[1])
                if "[" in O[0]:
                    real.append((mn, O)) if a is not None and d["ret"] == "void" else None
                elif a is not None:
                    where[O[0]] = a
            continue
        real.append((mn, O))
    if len(real) != 1:
        return None
    mn, O = real[0]
    pos = []
    for o in O:
        s = re.search(r"\[(\w+)\]", o)
        pos.append(where.get(s.group(1) if s else o))
    order = [None] * len(d["args"])
    for i in var:
        if i not in pos:
            return None
        order[i] = pos.index(i)
    imm = None
    for i in d["const"]:
        order[i] = len(O) - 1
        try:
            imm = int(O[-1], 16 if O[-1].endswith("H") else 0)
        except ValueError:
            return None
        if imm != IMM:
            return None
    if len(var) == 1 and len(O) > 1 and not d["const"] or len(var) == 1 and len(O) > 2:
        order[var[0]] = 1                                     # one source: operand 0 is only written
    return mn, {"name": d["name"], "ret": d["ret"], "args": d["args"], "order": order, "imm": d["const"]}


def make():
    D = json.loads((ROOT / "data" / "intrin.json").read_text(encoding="utf-8"))
    L, by = [], {}
    for v in D.values():
        for d in v:
            if d["name"].startswith("_mm_") and any(t in VEC for t in d["args"] + [d["ret"]]) and "__m64" not in " ".join(d["args"] + [d["ret"]]):
                V = [d]
                if "int" in d["args"] and not d["const"]:     # shift by a constant
                    V.append(dict(d, const=[i for i, t in enumerate(d["args"]) if t == "int"]))
                for x in V:
                    by[len(L)] = x
                    L.append((len(L), func(len(L), x)))
    R = compiled(L)
    T, more = collections.defaultdict(list), {}
    for k, ins in R.items():
        e = entry(by[k], ins)
        if e:
            T[e[0]].append(e[1])
        else:
            more[by[k]["name"]] = ins
    OUT.write_text(json.dumps({"one": T, "more": more}, indent=0), encoding="utf-8")
    print("intrinsics %d, compiled %d, one instruction %d in %d mnemonics, more %d" % (
        len(L), len(R), sum(map(len, T.values())), len(T), len(more)))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["make"]:
        make()
    elif a[:1] == ["show"]:
        T = json.loads(OUT.read_text(encoding="utf-8"))
        for m in a[1:]:
            print(m, T["one"].get(m) or T["more"].get(m))
    else:
        print(__doc__)
