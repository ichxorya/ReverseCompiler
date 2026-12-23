"""skel.py ADDR..: flow skeletons of the compiler's own list text (T) and the lifted text (L)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, os, re
R = {}
for t in ("r4", "r6cd"):
    for l in open(in_project("runs/low/%s.jsonl") % t):
        r = json.loads(l); R[r["addr"]] = r
def skel(t):
    t = t[t.index("rt_fn("):]
    out, run, ind = [], 0, 0
    for ln in t.split("\n")[2:]:
        ln = ln.strip()
        ln = re.sub(r"^\{ ([\w ;]+;)+$", "{", ln)
        if re.match(r"^(if|\}|do|while|for|goto|return|L\d+|break|switch|case|default|continue|\{)", ln):
            if run: out.append("%dS" % run); run = 0
            if ln.startswith("}"): ind -= 1
            m = re.match(r"^(\} )?(if|while|switch) \((.*)\)( \{| goto.*|;| break;)?$", ln)
            q = ln
            if m: q = "%s%s (%s)%s" % (m.group(1) or "", m.group(2), re.sub(r"\((s8|u8|P|s4|u4|s1|u1)\)|i64|ui64", "", m.group(3))[:34], m.group(4) or "")
            elif ln.startswith("return"): q = re.sub(r"\((s8|u8|P|s4|u4|s1|u1)\)", "", ln)[:22]
            out.append("." * max(0, ind) + q[:60])
            if ln.endswith("{"): ind += 1
        elif ln and not re.match(r"^[\w ]+\*?[ \w]*(\[\d+\])?;$", ln): run += 1
    if run: out.append("%dS" % run)
    return out
opt = dict(x.split("=") for x in sys.argv[1:] if "=" in x)
for a in [x for x in sys.argv[1:] if x.startswith("0x")]:
    j = json.load(open(in_project("runs/fix/GlobalOptimize_leave/%s.json") % a))
    r = R[a]
    if "now" in sys.argv:
        import rclow
        r = dict(r, text=rclow.text(a, opt))
    A, B = skel(j["text"]), skel(r["text"])
    print("==", a, r["s"], "rows", r["rows"], r["how"], "T form", j.get("form"))
    for i in range(max(len(A), len(B))):
        print("  %-58s | %s" % (A[i] if i < len(A) else "", B[i] if i < len(B) else ""))
