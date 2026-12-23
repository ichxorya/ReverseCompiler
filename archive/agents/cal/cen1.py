"""cen1.py [FILE]: census of call / argument / arm causes in the rows of the missed first texts"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import json, re, sys, collections
R = json.load(open(sys.argv[1] if len(sys.argv) > 1 else in_project("runs/low/first5.json")))
M = [r for r in R if r[2] not in (0, None)]
print(len(R), "functions", sum(1 for r in R if r[2] == 0), "exact", len(M), "missed with rows")
def ln(L):
    return [re.sub(r"^[0-9a-f]+\s+", "", x) for x in L]
C = collections.defaultdict(list)
SMALL = r"(?:[abcd]l|sil|dil|bpl|r\d+b)"
for a, size, rows, err, D in M:
    G = [x for t, g, o in D for x in ln(g)]
    O = [x for t, g, o in D for x in ln(o)]
    # F4: a constant goes through a register into a store in the game, ours stores the immediate
    regs = {}
    n = 0
    for x in G:
        m = re.match(r"mov\s+(\w+), (?:0x)?[0-9a-f]+$", x) or re.match(r"xor\s+(\w+), \1$", x)
        if m:
            regs[m.group(1)] = 1
        m = re.match(r"mov\s+(?:byte|word|dword|qword) ptr \[.*\], (\w+)$", x)
        if m and m.group(1) in regs:
            n += 1
    if n and any(re.match(r"mov\s+(?:byte|word|dword|qword) ptr \[.*\], (?:0x)?[0-9a-f]+$", x) for x in O):
        C["const through a register into a store"].append((a, size, rows))
    # F5: two stores to one outgoing cell in the game
    s = collections.Counter(m.group(1) for x in G for m in [re.match(r"mov\s+(?:byte|word|dword|qword) ptr (\[rsp \+ 0x(?:20|28|30|38|40)\]), ", x)] if m)
    if any(v > 1 for v in s.values()) and any(re.match(r"(cmov|set)", x) for x in O):
        C["cell stored on two ways, ours cmov/set"].append((a, size, rows))
    if any(re.match(r"cmov", x) for x in O) and not any(re.match(r"cmov", x) for x in G):
        C["ours cmov, game not"].append((a, size, rows))
    if any(re.match(r"cmov", x) for x in G) and not any(re.match(r"cmov", x) for x in O):
        C["game cmov, ours not"].append((a, size, rows))
    if any(re.match(r"set", x) for x in O) and not any(re.match(r"set", x) for x in G):
        C["ours setcc, game not"].append((a, size, rows))
    if any(re.match(r"set", x) for x in G) and not any(re.match(r"set", x) for x in O):
        C["game setcc, ours not"].append((a, size, rows))
    ng, no = sum(x.startswith("call") for x in G), sum(x.startswith("call") for x in O)
    if ng > no:
        C["game has more calls"].append((a, size, rows))
    if ng < no:
        C["ours has more calls"].append((a, size, rows))
    jg, jo = [x for x in G if x.startswith("jmp")], [x for x in O if x.startswith("jmp")]
    if len(jg) > len(jo): C["game more jmp"].append((a, size, rows))
    if len(jg) < len(jo): C["ours more jmp"].append((a, size, rows))
    if any(re.match(r"lea\s+\w+, \[\w+ \+ 0x[0-9a-f]+\]", x) for x in G) and not any(re.match(r"lea", x) for x in O):
        C["game lea, ours not"].append((a, size, rows))
    if any(re.match(r"lea\s+\w+, \[\w+ \+ 0x[0-9a-f]+\]", x) for x in O) and not any(re.match(r"lea", x) for x in G):
        C["ours lea, game not"].append((a, size, rows))
for k, L in sorted(C.items(), key=lambda q: -len(q[1])):
    L.sort(key=lambda q: q[2])
    print("%4d  %5.2f %%  %-42s %s" % (len(L), 100 * len(L) / len(R), k, " ".join("%s/%d" % (a, r) for a, s, r in L[:9])))

if len(sys.argv) > 2:
    json.dump({k: [q[0] for q in L] for k, L in C.items()}, open(in_project("runs/low/") + sys.argv[2], "w"))
