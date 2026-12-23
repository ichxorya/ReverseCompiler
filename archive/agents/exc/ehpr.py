"""ehpr.py FILE.cpp [FLAG,FLAG] [NAME ..]: compiles a probe file; per function the code with the state changes of its table, the
states and the pieces, one line per instruction (relocations by name)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, re
import rcbatch, rccoff, rccmp
H = '''typedef signed char s1; typedef short s2; typedef int s4; typedef long long s8;
typedef unsigned char u1; typedef unsigned short u2; typedef unsigned int u4; typedef unsigned long long u8;
typedef float f4; typedef double f8; struct P_; typedef P_* P; typedef char* PC;
'''
def short(n):
    n = re.sub(r"^\?+([01_]?\w*)@", r"\1@", n); return n[:46]
def dis(o, s, size=None):
    sec = o.secs[s.sec - 1]; R = {r - s.value: (o.syms[i].name, t) for r, i, t in sec.relocs}
    d = sec.data[s.value:] if size is None else sec.data[s.value:s.value + size]; out = []
    for i in rccmp.MD.disasm(d, 0):
        r = [R[i.address + k] for k in range(i.size) if i.address + k in R]
        x = (i.mnemonic + " " + i.op_str).replace(" ptr", "")
        out.append((i.address, x + ("   <" + short(r[0][0]) + ">" if r else "")))
    return out
def show(o, name):
    s = o.by_name[name]; f = rcbatch.words; T = rcbatch.tables(o, name); ip = {}
    if T:
        z = o.by_name["$cppxdata$" + name]; sec = o.secs[z.sec - 1]
        for r, i, _t in sec.relocs:
            if r == z.value + 24:
                q = o.syms[i]; m = o.secs[q.sec - 1]; n = f(sec, z.value + 20, 1)[0]
                RR = {a: o.syms[b] for a, b, _c in m.relocs}
                for k in range(n):
                    a, st = f(m, q.value + 8 * k, 2); ip[a + RR[q.value + 8 * k].value - s.value] = st
    n = 0
    for a, x in dis(o, s):
        if x.startswith(("nop", "int3")) and a not in ip and x.startswith("nop word"): continue
        if a in ip: print("      -- state", ip[a])
        print("  %3x  %s" % (a, x)); n += 1
    if T:
        st, tr = T
        print("  states", [(to, short(p.name) if p else None) for to, p in st])
        for k, (to, p) in enumerate(st):
            if p: print("   piece %d: %s" % (k, "; ".join(x for _a, x in dis(o, p, rcbatch.extent(o, p)))))
        for k, t in enumerate(tr):
            for p in t: print("   catch of try %d: %s" % (k, "; ".join(x for _a, x in dis(o, p, rcbatch.extent(o, p)))))
if __name__ == "__main__":
    t = open(sys.argv[1], encoding="utf-8").read(); A = sys.argv[2:]; fl = ["/O2", "/GS-", "/MD", "/EHsc", "/GR"]
    if A and A[0].startswith("f="): fl = A.pop(0)[2:].split(",")
    rc, msg, obj = rcbatch.compile_file(H + t, fl)
    if obj is None: print(msg[:1500]); sys.exit(1)
    o = rccoff.Obj(obj)
    for s in sorted(o.syms.values(), key=lambda s: s.sec):
        if s.type == 32 and s.sec > 0 and not re.search(r"\?(dtor|catch)\$", s.name) and re.match(r"\?+\w*q\d", s.name) and (not A or any(a + "@" in s.name for a in A)):
            print("==", s.name); show(o, s.name)
