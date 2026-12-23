"""names defined twice in one scope, and attributes that hide a method, in the reader's modules"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import ast, collections, glob, sys
for p in sorted(glob.glob(in_project("rc/*.py"))):
    T = ast.parse(open(p, encoding="utf-8").read())
    for scope, body in [("module", T.body)] + [(c.name, c.body) for c in ast.walk(T) if isinstance(c, ast.ClassDef)]:
        F = [f.name for f in body if isinstance(f, (ast.FunctionDef, ast.ClassDef))]
        A = [t.id for s in body if isinstance(s, ast.Assign) for t in s.targets if isinstance(t, ast.Name)]
        d = [n for n, k in collections.Counter(F).items() if k > 1] + [n for n in set(F) & set(A)]
        if d: print(p.split("/")[-1], scope, "twice:", d)
    for c in ast.walk(T):
        if isinstance(c, ast.ClassDef):
            M = {f.name for f in c.body if isinstance(f, ast.FunctionDef)}
            S = {t.attr for f in ast.walk(c) if isinstance(f, (ast.Assign, ast.AugAssign)) for t in (f.targets if isinstance(f, ast.Assign) else [f.target])
                 for t in (t.elts if isinstance(t, ast.Tuple) else [t]) if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self"}
            if M & S: print(p.split("/")[-1], c.name, "attribute hides a method:", M & S)
