"""deadsub.py N SEED: functions with a dead `dec r` / `sub r, imm` behind the `je` of a compare chain (only disassembled, nothing lifted)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, time
import rcfn, rcdec, capstone
N, seed = int(sys.argv[1]), int(sys.argv[2]); lo, hi = 40, 900
F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
F = [f for f in F if lo <= f[1] <= hi]; random.Random(seed).shuffle(F)
import rcpe
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); md.detail = True
im = rcpe.image() if hasattr(rcpe, "image") else rcpe.load() if hasattr(rcpe, "load") else None
FL = ("je", "jne", "ja", "jb", "jae", "jbe", "jg", "jl", "jge", "jle", "js", "jns", "sete", "setne", "cmove", "cmovne", "sbb", "adc", "seta", "setb", "cmova", "cmovb", "cmovl", "cmovg", "cmovle", "cmovge", "cmovs", "cmovns")
def fam(s): return {"al": "ax", "bl": "bx", "cl": "cx", "dl": "dx", "sil": "si", "dil": "di", "bpl": "bp"}.get(s, s[:-1] if s[:1] == "r" and s[-1] in "dwb" and s[1:2].isdigit() else s.lstrip("er") if s[1:2] not in "0123456789" else s)
def live(I, k):
    r = fam(I[k].op_str.split(",")[0])
    for y in I[k + 1:k + 12]:
        if y.mnemonic in ("ret", "call"): return False
        q, w = y.regs_access(); q = {fam(md.reg_name(u)) for u in q}; w = {fam(md.reg_name(u)) for u in w}
        if r in q and not (y.mnemonic == "xor" and y.op_str.split(", ")[0] == y.op_str.split(", ")[-1]): return True
        if r in w: return False
        if y.mnemonic == "jmp": return False
    return False
C = {}; t0 = time.time(); n = 0
for a, z in F[:N]:
    I = list(md.disasm(bytes(im.read(a, z)), a)); n += 1
    for k in range(2, len(I) - 1):
        x, y, w = I[k], I[k - 1], I[k - 2]
        if x.mnemonic in ("dec", "sub") and y.mnemonic == "je" and w.mnemonic in ("dec", "sub") and x.op_str.split(",")[0] == w.op_str.split(",")[0] and \
                (x.mnemonic == "dec" or x.op_str.split(",")[1].strip()[:1].isdigit() or x.op_str.split(",")[1].strip()[:2] == "0x") and "rsp" not in x.op_str and I[k + 1].mnemonic not in FL and not live(I, k):
            C.setdefault(hex(a), []).append("%x %s %s ; %s" % (x.address, x.mnemonic, x.op_str, I[k + 1].mnemonic))
print("%.0f s" % (time.time() - t0), "functions", n, "with a dead subtraction", len(C)); 
for a, v in list(C.items())[:40]: print(a, v[:2])
json.dump(list(C), open(in_project("runs/low/flo_dead.json"), "w"))
