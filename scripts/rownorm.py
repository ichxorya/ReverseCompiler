"""rownorm: the shape of one instruction row: registers by size, numbers as N, stack places as [S], memory as [M] (clus, classlist, missclass)"""
import re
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
