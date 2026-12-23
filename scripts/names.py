"""names [DIR]: names that a file uses but never defines or imports (rc, scripts, agents; after every merge). Files that run other text with exec are left out.
Known false alarm: `w` in rclow.py (a function of the lifter is called `top`)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import ast, builtins, glob, symtable, sys
B = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__builtins__"}


def walk(t, out):
    for s in t.get_symbols():
        if s.is_referenced() and (s.is_global() or t.get_type() == "module") and not (t.get_type() == "module" and (s.is_assigned() or s.is_imported())): out.add(s.get_name())
    for c in t.get_children(): walk(c, out)


D = sys.argv[1:] or ["rc", "scripts", "agents/*/rc", "agents/*/run"]; n = 0
for p in sorted(p for d in D for p in glob.glob(in_project(d) + "/*.py")):
    s = open(p, encoding="utf-8").read(); n += 1
    if "exec(" in s: continue
    t = symtable.symtable(s, p, "exec"); used = set(); walk(t, used)
    have = {x.get_name() for x in t.get_symbols() if x.is_assigned() or x.is_imported() or x.is_namespace()}
    for x in ast.walk(ast.parse(s)):
        if isinstance(x, ast.Global): have |= set(x.names)
        if isinstance(x, ast.ImportFrom) and any(a.name == "*" for a in x.names): have.add("*")
    bad = sorted(used - have - B)
    if bad and "*" not in have: print(p.replace("\\", "/").split("ReverseCompiler/")[-1], bad[:12])
print(n, "files")
