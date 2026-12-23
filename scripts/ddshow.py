"""ddshow ADDR.. : the dead definitions of a function with the instructions around them (deaddef's liveness)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import re, sys
src = open(in_project("scripts/deaddef.py"), encoding="utf-8").read()
A = [a for a in sys.argv[1:]]
pre = src[:src.index("C, EX, nf, nd =")].replace("random.Random(int(sys.argv[2])).shuffle(F)\n", "").replace("sys.argv[3:]", "[]")
exec(compile(pre, "pre", "exec"))
size = dict(F)
body = src[src.index("for va, z in F[:int(sys.argv[1])]:"):src.index("    hit = False")]
body = body.replace("F[:int(sys.argv[1])]", "[(int(a, 16), size[int(a, 16)]) for a in A]").replace("    nf += 1\n", "")
tail = '''
    for k, x in enumerate(I):
        if x.mnemonic not in PURE or not x.operands or x.operands[0].type != X.X86_OP_REG or x.mnemonic in ("add", "sub", "inc", "dec", "and", "or", "shl", "shr", "neg"):
            continue
        d = fam(x.operands[0].reg)
        o = set().union(*[L[t] for t in S[k]]) if S[k] else set()
        if d and d not in o and S[k] and not (x.mnemonic == "xor" and x.op_str.split(", ")[0] != x.op_str.split(", ")[1]):
            print("==", hex(va), z, "|", " ; ".join(("** " if j == k else "") + I[j].mnemonic + " " + I[j].op_str.replace("dword ptr ", "d").replace("qword ptr ", "q").replace("xmmword ptr ", "x").replace("byte ptr ", "b") for j in range(max(0, k - 5), min(len(I), k + 6))))
'''
exec(compile(body + tail, "body", "exec"))
