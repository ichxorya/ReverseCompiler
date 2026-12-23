"""doccheck: files and folders that the documents name but that do not exist (examples and old names remain: rcagg.py and rcpoint.py lie in agents/)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import glob, os, re
os.chdir(in_project(""))
D = ["README.md", "CLAUDE.md", "AGENTS.md", "data/README.md", "local/README.md", "agents/README.md", "agents/BRIEF.md"] + glob.glob("docs/*.md") + glob.glob("docs/compiler/*.md") + glob.glob("docs/compiler/*/*.md") + ["docs/history/README.md"]
bad = {}
for p in D:
    s = open(p, encoding="utf-8").read()
    for m in re.finditer(r"(?<![\w/.\\])((?:rc|scripts|docs|data|local|runs|agents|archive|\.claude)/[\w./*<>{}-]*[\w*>}/])", s):
        q = m.group(1).rstrip(".,")
        if re.search(r"[<>{}*]|NAME|ADDR|OUT|FILE|TAG|PROJECT", q): continue
        if not os.path.exists(q): bad.setdefault(q, []).append(p.replace("\\", "/"))
    for m in re.finditer(r"`(rc\w+|dop2|heavy|first|pdbfull|c2read|c2asm|devcalls|extbuild)\.py`", s):
        q = m.group(1) + ".py"
        if not (os.path.exists("rc/" + q) or os.path.exists("scripts/" + q)): bad.setdefault(q, []).append(p.replace("\\", "/"))
for q, L in sorted(bad.items()): print("%-52s %s" % (q, sorted(set(L))[:4]))
print(len(D), "documents")
