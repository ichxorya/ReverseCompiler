"""clus2 OUT TOP [MINROWS MAXROWS]: misses grouped by the normalized differing rows (addresses, numbers, registers' names kept by class)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, re, collections, sys
D = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); TOP = int(sys.argv[2])
lo, hi = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (1, 9999)
G, gx = collections.Counter(), collections.defaultdict(list)
R = "rax|rbx|rcx|rdx|rsi|rdi|rbp|r8|r9|r10|r11|r12|r13|r14|r15"
def nm(t):
    t = re.sub(r"^[0-9a-f]{6,9} ", "", t)
    t = re.sub(r"\[rip( \+ 0x[0-9a-f]+)?\]", "[G]", t); t = re.sub(r"0x[0-9a-f]+|\b\d+\b", "N", t)
    t = re.sub(r"\b(e(ax|bx|cx|dx|si|di|bp)|r\d+d)\b", "D", t); t = re.sub(r"\b(%s)\b" % R, "Q", t)
    t = re.sub(r"\b([abcd]l|[sd]il|bpl|r\d+b)\b", "B", t); t = re.sub(r"\bxmm\d+\b", "X", t); t = re.sub(r"\b([abcd]x|[sd]i|bp|r\d+w)\b", "W", t)
    return t.replace("qword ptr ", "q").replace("dword ptr ", "d").replace("byte ptr ", "b").replace("word ptr ", "w").replace(" + N", "+")
for a, z, r, err, d in D:
    if r is None or r == 0: continue
    if r > 99999: k = "NO CODE " + re.sub(r"0x[0-9a-f]+|\d+", "N", err or "?")[:140]
    elif not lo <= r <= hi: continue
    else: k = " / ".join("%s => %s" % ("; ".join(nm(x) for x in o[:4]), "; ".join(nm(x) for x in g[:4])) for t, g, o in d[:3])[:250]
    G[k] += 1; gx[k].append((z, a, r))
print(sum(G.values()), "misses", len(G), "forms")
for k, n in G.most_common(TOP): print(n, k, "|", " ".join("%s(%d):%d" % (a, z, r) for z, a, r in sorted(gx[k])[:4]))
