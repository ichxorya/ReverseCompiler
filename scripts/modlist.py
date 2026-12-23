"""modlist.py: writes docs/MODULES.md, one line per module and script, from the first sentence of each file"""
import ast, glob, os, re
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GROUPS = [
    ("The reader", "rcread rclow rcsem rcflow rcfn rcvar rckeep rcloop rcmem rcsub rcszo rcvec rcun rcil2c rcprint rcalt rcsched rctype rcways rccall rcwhole rcbatch"),
    ("Functions with exception tables", "rceh rcobj rcscope rcdtor rcjoin"),
    ("Game, compiler and comparison", "rcpath rcbase rcpe rccl rccmp rccoff rcintrin rcsig rctruth rcext extbuild cppprobe pdbfull devcalls"),
    ("Looking into the real compiler", "c2read c2asm rctrace rcil rcil0 rcforce rcfire rcprov rcfork rcfix rcncol rcstack rcwrap rcreg rcord rcframe rcfold rcfact rcsymids rcalloc rcpool rcchain rclw_scan"),
    ("Tests and working copies", "rcbench rcopen rccopy"),
    ("Older reader v14f and its analysis tools (still imported by the tests, not developed further)", "rcdec rcemit rcsearch rcpairs rccat rcdefects rcstage rcwhy rcblock rcnum rcplace rcflip rcconst"),
]


def first(p):
    d = ast.get_docstring(ast.parse(open(p, encoding="utf-8").read())) or ""
    s = " ".join(d.split("\n\n")[0].split()); k = os.path.basename(p)[:-3]
    s = re.sub(r"^%s(\.py)?\s*[:-]\s*" % re.escape(k), "", s); m = re.match(r"(.{40,260}?[.;])(\s|$)", s)
    return (m.group(1) if m else s[:260]).replace("|", "\\|")


T = ["# Modules and scripts", "", "Made by `python scripts/modlist.py` from the first sentence of each file. The full description is at the top of the file itself.", ""]
have = {os.path.basename(p)[:-3]: p for p in glob.glob(ROOT + "/rc/*.py")}
for g, ks in GROUPS:
    T += ["## " + g, "", "| Module | Purpose |", "|---|---|"] + ["| `%s` | %s |" % (k, first(have.pop(k))) for k in ks.split() if k in have] + [""]
if have: T += ["## Others", "", "| Module | Purpose |", "|---|---|"] + ["| `%s` | %s |" % (k, first(p)) for k, p in sorted(have.items())] + [""]
T += ["## scripts/", "", "Measuring and looking. They run from any folder: `python scripts/NAME.py ..`; results go to `runs/low/`.", "", "| Script | Use |", "|---|---|"]
T += ["| `%s` | %s |" % (os.path.basename(p)[:-3], first(p)) for p in sorted(glob.glob(ROOT + "/scripts/*.py"))]
open(ROOT + "/docs/MODULES.md", "w", encoding="utf-8", newline="\n").write("\n".join(T) + "\n")
print("docs/MODULES.md: %d lines" % len(T))
