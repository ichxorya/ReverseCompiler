"""leftsub.py N SEED: functions where `mov r, [A]; cmp r, [B]; je / jne` loads the left operand and r is not used again (only disassembled)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, time
import capstone, rcpe
from capstone.x86 import X86_OP_MEM, X86_OP_REG
N, seed = int(sys.argv[1]), int(sys.argv[2]); lo, hi = 24, 900
F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
F = [f for f in F if lo <= f[1] <= hi]; random.Random(seed).shuffle(F)
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); md.detail = True
im = rcpe.image(); t0 = time.time(); C = {"left": {}, "right": {}}
def fam(r): 
    s = md.reg_name(r); return {"al": "ax", "ah": "ax", "bl": "bx", "bh": "bx", "cl": "cx", "ch": "cx", "dl": "dx", "dh": "dx", "sil": "si", "dil": "di", "bpl": "bp"}.get(s, s.lstrip("er") if s[-1] != "d" and s[-1] != "w" and s[-1] != "b" or s[0] != "r" else s[1:-1]) if s else None
for a, z in F[:N]:
    I = list(md.disasm(bytes(im.read(a, z)), a))
    for k in range(1, len(I) - 1):
        x = I[k]
        if x.mnemonic != "cmp" or I[k + 1].mnemonic not in ("je", "jne"): continue
        p, q = x.operands
        left = p.type == X86_OP_REG and q.type == X86_OP_MEM; right = p.type == X86_OP_MEM and q.type == X86_OP_REG
        if not (left or right): continue
        r = fam((p if left else q).reg)
        j = next((j for j in range(k - 1, max(-1, k - 5), -1) if I[j].mnemonic in ("mov", "movzx", "movsxd", "movsx") and I[j].operands[0].type == X86_OP_REG and fam(I[j].operands[0].reg) == r), None)
        if j is None or I[j].operands[1].type != X86_OP_MEM or any(y.mnemonic[0] == "j" or y.mnemonic == "call" for y in I[j:k]) or I[j].operands[1].size != p.size: continue
        # the register is written again before it is read (on the way straight down), in the next 6 instructions
        dead = None
        for y in I[k + 2:k + 9]:
            if y.mnemonic in ("ret", "jmp", "call"): dead = y.mnemonic != "jmp" and r != "ax"; break
            rd = {fam(u) for u in y.regs_access()[0]}; wr = {fam(u) for u in y.regs_access()[1]}
            if r in rd and not (y.mnemonic == "xor" and y.op_str.split(", ")[0] == y.op_str.split(", ")[-1]): dead = False; break
            if r in wr: dead = True; break
        if dead: C["left" if left else "right"].setdefault(hex(a), []).append("%x %s | %s" % (x.address, I[j].op_str, x.op_str))
print("%.0f s" % (time.time() - t0), "functions", min(N, len(F)), {k: len(v) for k, v in C.items()})
for a, v in list(C["left"].items())[:25]: print(a, v[:2])
json.dump(list(C["left"]), open(in_project("runs/low/flo_left.json"), "w"))
