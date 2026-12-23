"""rccopy: a working copy of the reader for one agent or one experiment, so that several can change it at the same time.

    rccopy.py make NAME      rc -> agents/NAME/rc and the measuring scripts (scripts) -> agents/NAME/run;
                             every module of the copy imports the copy (rcpath finds the project from there), all data stays shared
    rccopy.py diff NAME      what the copy changed against the tools it was made from (unified diff, written to
                             agents/NAME/patch.diff too)
    rccopy.py apply NAME     merge these changes into rc (three-way; with conflicts nothing is written, the merged files
                             with their markers lie in agents/NAME/merge)
    rccopy.py take NAME      the resolved files of that folder become the tools

Heavy runs (anything that lifts or compiles more than about 100 functions) of all copies take turns: `import heavy; heavy.turn()`
waits until no other heavy run is going on (lock file agents/heavy.lock, freed when the process ends)."""
import difflib
import re
import shutil
import subprocess
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
SRC = ROOT / "rc"
AG = ROOT / "agents"


def make(name):
    d = AG / name
    if d.exists():
        sys.exit("%s exists already" % d)
    for sub in ("rc", "base", "run"):
        (d / sub).mkdir(parents=True)
    n = 0
    for p in sorted(SRC.glob("*.py")):
        b = p.read_bytes()
        (d / "rc" / p.name).write_bytes(b)
        (d / "base" / p.name).write_bytes(b)
        n += 1
    for p in sorted((ROOT / "scripts").glob("*")):
        if p.is_file():
            (d / "run" / p.name).write_bytes(p.read_bytes())
    print("%s: %d modules, scripts in %s" % (d, n, d / "run"))


def changes(name):
    """[(module, old bytes of the copy, new bytes)]"""
    d = AG / name
    out = []
    for p in sorted((d / "rc").glob("*.py")):
        q = d / "base" / p.name
        a, b = q.read_bytes() if q.exists() else b"", p.read_bytes()
        if a != b:
            out.append((p.name, a, b))
    return out


def diff(name):
    T = []
    for m, a, b in changes(name):
        A, B = (x.decode("utf-8").replace("\r\n", "\n").splitlines(True) for x in (a, b))
        T += list(difflib.unified_diff(A, B, "rc/" + m, "rc/" + m, n=3))
    (AG / name / "patch.diff").write_text("".join(T), encoding="utf-8", newline="\n")
    print("".join(T))


def apply(name):
    """three-way merge (git merge-file) of the copy's changes into the present tools: base = the tools the copy was made from.
    Conflicts: nothing is written, the merged files with their markers lie in agents/NAME/merge; resolve them there, then `take`"""
    M = AG / name / "merge"
    shutil.rmtree(M, ignore_errors=True)
    M.mkdir()
    bad = 0
    for m, a, b in changes(name):
        p = SRC / m
        if not a:
            (M / m).write_bytes(b)
            continue
        ours = p.read_bytes()
        crlf = b"\r\n" in ours
        F = []
        for tag, x in (("ours", ours), ("base", a), ("theirs", b)):
            f = M / (m + "." + tag)
            f.write_bytes(x.replace(b"\r\n", b"\n"))
            F.append(str(f))
        r = subprocess.run(["git", "merge-file", "-p", "--diff3", "-L", "tools", "-L", "base", "-L", name] + F, capture_output=True)
        (M / m).write_bytes(r.stdout.replace(b"\n", b"\r\n") if crlf else r.stdout)
        for f in F:
            Path(f).unlink()
        n = r.stdout.count(b"\n<<<<<<< ")
        if n:
            print("%s: %d conflicts, see %s" % (m, n, (M / m).as_posix()))
        bad += n
    if not bad:
        take(name)


def take(name):
    """the files in agents/NAME/merge become the tools (no conflict marker may be left)"""
    M = AG / name / "merge"
    L = sorted(M.glob("*.py"))
    for p in L:
        b = p.read_bytes()
        if re.search(rb"^(<<<<<<<|=======|>>>>>>>|\|\|\|\|\|\|\|)", b, re.M):
            sys.exit("%s still holds conflict markers" % p.name)
        compile(b, str(p), "exec")
    for p in L:
        q = SRC / p.name
        if q.exists():
            shutil.copy(q, AG / name / ("before_" + p.name))
        q.write_bytes(p.read_bytes())
        print("written", p.name)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("make", "diff", "apply", "take"):
        sys.exit(__doc__)
    {"make": make, "diff": diff, "apply": apply, "take": take}[sys.argv[1]](sys.argv[2])
