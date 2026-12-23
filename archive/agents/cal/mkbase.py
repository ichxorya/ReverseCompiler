"""mkbase.py: base/ -> basex/ with the hard-coded path of the copy changed to its own folder.  The modules in base/ put .../cal/rc in front of sys.path, so a run
with base/ on the path takes every module but the first from rc/ without a word.  onebase.py, oneof.py and firstof2.py want basex/ and check where each module came from"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import os, glob
C = in_project("agents/cal/")
os.makedirs(C + "basex", exist_ok=True)
for f in glob.glob(C + "base/*"):
    if os.path.isfile(f):
        open(C + "basex/" + os.path.basename(f), "wb").write(open(f, "rb").read().replace(b"agents/cal/rc", b"agents/cal/basex"))
print(len(os.listdir(C + "basex")), "files")
