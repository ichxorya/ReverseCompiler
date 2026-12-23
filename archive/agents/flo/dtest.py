"""dtest.py N SEED: functions where a register is tested for 0 a second time although it was tested before and not written in between, nothing jumps
in between (only disassembled): the tests Lift.vain works on.  List to runs/low/flo_dtest.json"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, time
import capstone, rcpe
N, seed = int(sys.argv[1]), int(sys.argv[2]); lo, hi = 24, 900
F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
F = [f for f in F if lo <= f[1] <= hi]; random.Random(seed).shuffle(F)
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); md.detail = True
im = rcpe.image(); t0 = time.time(); C = {}
def fam(s): return {"al": "ax", "bl": "bx", "cl": "cx", "dl": "dx", "sil": "si", "dil": "di", "bpl": "bp"}.get(s, s[:-1] if s[:1] == "r" and s[-1] in "dwb" and s[1:2].isdigit() else s.lstrip("er") if s[1:2] not in "0123456789" else s)
for a, z in F[:N]:
    I = list(md.disasm(bytes(im.read(a, z)), a)); T = {int(x.op_str, 16) for x in I if x.mnemonic[0] == "j" and x.op_str[:2] == "0x"}
    known = {}; calls = 0
    for k, x in enumerate(I[:-1]):
        if x.address in T: known = {}
        p = x.op_str.split(", ")
        if x.mnemonic == "test" and p[0] == p[-1] and I[k + 1].mnemonic in ("je", "jne"):
            if p[0] in known: C.setdefault(hex(a), []).append("%x %s lock/call between: %s" % (x.address, x.op_str, calls > known[p[0]]))
            known[p[0]] = calls
        if x.mnemonic == "call" or "lock" in x.mnemonic: calls += 1
        w = {fam(md.reg_name(u)) for u in x.regs_access()[1]} | ({"ax", "cx", "dx", "r8", "r9", "r10", "r11"} if x.mnemonic == "call" else set())
        for r in list(known):
            if fam(r) in w: del known[r]
        if x.mnemonic in ("jmp", "ret"): known = {}
n1 = sum(any("True" in y for y in v) for v in C.values())
print("%.0f s" % (time.time() - t0), "functions", min(N, len(F)), "with a second test", len(C), "of these with a lock or call in between", n1)
json.dump([a for a, v in C.items() if any("True" in y for y in v)], open(in_project("runs/low/flo_dtest.json"), "w"))
json.dump([a for a, v in C.items() if not any("True" in y for y in v)], open(in_project("runs/low/flo_dtest0.json"), "w"))
