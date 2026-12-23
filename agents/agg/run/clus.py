"""clus.py FILE MAXROWS [TOP]: groups of the differences of near first texts, by single difference (each function counts once per form)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections
R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); M = int(sys.argv[2]); top = int(sys.argv[3]) if len(sys.argv) > 3 else 40
R64 = "rax rcx rdx rbx rsi rdi rbp r8 r9 r10 r11 r12 r13 r14 r15".split(); R32 = "eax ecx edx ebx esi edi ebp r8d r9d r10d r11d r12d r13d r14d r15d".split()
R16 = "ax cx dx bx si di bp r8w r9w r10w r11w r12w r13w r14w r15w".split(); R8 = "al cl dl bl sil dil bpl r8b r9b r10b r11b r12b r13b r14b r15b ah bh ch dh".split()
K = {**{r: "r64" for r in R64}, **{r: "r32" for r in R32}, **{r: "r16" for r in R16}, **{r: "r8" for r in R8}}
def norm(t):
    t = re.sub(r"^\s*[0-9a-f]+ ", "", t)
    m, _, o = t.partition(" ")
    o = re.sub(r"\[rsp[^\]]*\]", "[S]", o); o = re.sub(r"0x[0-9a-f]+|\b\d+\b", "N", o)
    o = re.sub(r"\b[a-z][a-z0-9]*\b", lambda x: K.get(x.group(0), re.sub(r"^xmm\d+$", "xmm", x.group(0))), o)
    o = o.replace("qword ptr ", "q").replace("dword ptr ", "d").replace("word ptr ", "w").replace("byte ptr ", "b")
    o = re.sub(r"\[r64[^\]]*\]", "[M]", o)
    if m.startswith("j") or m == "call": o = "N" if "[" not in o else "[M]"
    return (m + " " + o).strip()
G = collections.defaultdict(list); W = collections.defaultdict(list)
for a, size, n, err, d in R:
    if not n or n > M: continue
    ks = set()
    for tag, g, o in d:
        k = (tag, "; ".join(norm(x) for x in g), "; ".join(norm(x) for x in o)); ks.add(k)
    for k in ks: G[k].append((n, a, size))
    W[tuple(sorted(ks))].append((n, a, size))
print("functions", sum(len(v) for v in W.values()), "forms", len(G), "whole signatures", len(W))
for k, v in sorted(G.items(), key=lambda x: -len(x[1]))[:top]: print(len(v), "|", k[0][:3], "|", k[1][:90], "|", k[2][:90], "|", " ".join(a for n, a, s in sorted(v)[:3]))
print("---- whole")
for k, v in sorted(W.items(), key=lambda x: -len(x[1]))[:top]: print(len(v), "|", " ## ".join("%s: %s -> %s" % (x[0][:3], x[1][:60], x[2][:60]) for x in k)[:230], "|", " ".join(a for n, a, s in sorted(v)[:3]))
