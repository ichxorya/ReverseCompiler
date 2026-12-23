"""funforms.py: the cleanup / catch pieces that are functions of the index, grouped by their instruction form (operands blanked)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections
import rcfn, rceh, rcpe
P = json.load(open(in_project("data/ehparent.json")))
F = json.load(open(in_project("local/f4check/function_index.json"), encoding="utf-8"))["functions"]
A = {(int(f["address"], 16) if isinstance(f["address"], str) else f["address"]): f for f in F}
C = collections.Counter(); E = {}; par = collections.Counter(); PF = collections.defaultdict(set)
for a, (p, kind, k, n) in P.items():
    v = int(a, 16)
    if v not in A: continue
    T = []
    import rccmp
    im = rceh.rcpe.image()
    for i in rccmp.MD.disasm(im.read(v, A[v]["size"]), v):
        x = i.mnemonic + " " + i.op_str
        x = re.sub(r"\[rbp ?[+-] ?0x[0-9a-f]+\]", "[F]", x); x = re.sub(r"\[rip ?[+-] ?0x[0-9a-f]+\]", "[G]", x)
        x = re.sub(r"\[r[a-z0-9]+ ?\+ ?0x[0-9a-f]+\]", "[r+N]", x); x = re.sub(r"0x1[0-9a-f]{8}", "T", x); x = re.sub(r"0x[0-9a-f]{3,}|\b\d{3,}\b", "N", x)
        x = x.replace(" ptr", "").replace("qword ", "q").replace("dword ", "d")
        T.append(x)
    s = "; ".join(T)
    s = s.replace("push rbp; sub rsp, 0x20; mov rbp, rdx; ", "<< ").replace("add rsp, 0x20; pop rbp; ret ", ">>").replace("add rsp, 0x20; pop rbp; ret", ">>")
    key = kind, s if len(T) < 16 else "long %d" % (len(T) // 10 * 10)
    C[key] += 1; E.setdefault(key, []).append((a, p, k)); PF[key].add(p)
print(sum(C.values()), "pieces,", len(C), "forms")
for k, n in C.most_common(int(sys.argv[1]) if len(sys.argv) > 1 else 24): print("%4d %3d parents %-7s %s   %s" % (n, len(PF[k]), k[0], k[1][:230], E[k][0]))
