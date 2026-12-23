"""audit1.py: every option / alternative of the reader whose code names no compiler routine (address 10xxxxxx) in its method, comment or notes"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import re, glob, ast, collections, sys
R = in_project("")
notes = open(R + "docs/compiler/rc_passes.md", encoding="utf-8").read() + "".join(open(p, encoding="utf-8").read() for p in glob.glob(R + "agents/*/notes.md"))
NAMES = {l.split("\t")[2] for l in open(R + "local/c2decomp/functions.tsv", encoding="utf-8") if l.count("\t") > 3}
NAMES = {n for n in NAMES if re.fullmatch(r"[A-Z][a-z]+[A-Za-z]*[A-Z][A-Za-z]*", n)}
out = collections.OrderedDict()
for f in ("rclow.py", "rcvar.py", "rckeep.py", "rcloop.py", "rcobj.py", "rcscope.py", "rcdtor.py", "rcjoin.py", "rcsub.py", "rcfn.py", "rcread.py", "rcalt.py", "rcwhole.py", "rcframe.py"):
    s = open(R + "rc/" + f, encoding="utf-8").read(); L = s.split("\n")
    T = ast.parse(s); F = []
    for n in ast.walk(T):
        if isinstance(n, (ast.FunctionDef,)): F.append((n.lineno, n.end_lineno, n.name, n))
    for i, ln in enumerate(L, 1):
        for m in re.finditer(r"""opts(?:\.get\(|\[)\s*["'](\w+)["']|\bon\(["'](\w+)["']|["'](\w+)["'] (?:not )?in (?:self\.)?opts|RCOBJ_(\w+)|\bsw\(["'](\w+)["']""", ln):
            k = next(x for x in m.groups() if x)
            E = [x for x in F if x[0] <= i <= x[1]]
            e = max(E, key=lambda x: x[0]) if E else None
            txt = "\n".join(L[e[0] - 1:e[1]]) if e and e[1] - e[0] < 260 else "\n".join(L[max(0, i - 12):i + 12])
            # methods called on the line
            for c in re.findall(r"self\.(\w+)\(", ln + (L[i] if i < len(L) else "")):
                for x in F:
                    if x[2] == c: txt += "\n" + "\n".join(L[x[0] - 1:x[1]])
            r = {w for w in re.findall(r"\b[A-Z][A-Za-z]+\b", txt) if w in NAMES}
            q = out.setdefault(k, [set(), set(), ""]); q[0] |= r; q[1].add("%s:%s" % (f[:-3], e[2] if e else i))
            d = ast.get_docstring(e[3]) if e else ""
            if d and not q[2]: q[2] = d.replace("\n", " ")
no = [k for k, v in out.items() if not v[0]]
print(len(out), "options;", len(no), "without a routine")
for k in no:
    v = out[k]
    n = len(re.findall(r"`%s`" % k, notes)); near = set()
    for m in re.finditer(r"`%s`|\*\*%s\*\*" % (k, k), notes):
        seg = notes[max(0, m.start() - 500):m.end() + 500]; near |= {w for w in re.findall(r"\b[A-Z][A-Za-z]+\b", seg) if w in NAMES}
    print("%-9s %-34s notes %d %s | %s" % (k, ",".join(sorted(v[1]))[:34], n, ",".join(sorted(near))[:90], v[2][:150]))
