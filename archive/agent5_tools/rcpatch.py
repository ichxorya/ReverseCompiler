"""python rcpatch.py FILE PATCHFILE
PATCHFILE: blocks  <<<OLD\n...\n===\n...\n>>>  (old text must occur exactly once; applied in order).
Reads bytes, works on \n text, checks the result parses (ast), writes FILE.tmp with the original line endings,
os.replace, then verifies line endings and control characters."""
import sys, re, os, ast

p, q = sys.argv[1], sys.argv[2]
raw = open(p, "rb").read().decode("utf-8")
crlf = "\r\n" in raw
s = raw.replace("\r\n", "\n")
pt = open(q, encoding="utf-8").read().replace("\r\n", "\n")
n = 0
for m in re.finditer(r"<<<OLD\n(.*?)\n===\n(.*?)\n>>>", pt, re.S):
    old, new = m.group(1), m.group(2)
    c = s.count(old)
    assert c == 1, ("count", c, old[:80])
    s = s.replace(old, new, 1)
    n += 1
assert n > 0, "no blocks"
ast.parse(s)
out = s.replace("\n", "\r\n") if crlf else s
tmp = p + ".tmp"
open(tmp, "wb").write(out.encode("utf-8"))
os.replace(tmp, p)
b = open(p, "rb").read()
lf = b.count(b"\n")
cr = b.count(b"\r\n")
bad = sum(1 for ch in b if ch < 0x20 and ch not in (9, 10, 13))
assert (cr == lf) if crlf else (cr == 0), ("line endings", cr, lf)
assert bad == 0, ("control chars", bad)
ast.parse(b.decode("utf-8"))
print("ok blocks=%d crlf=%s lines=%d" % (n, crlf, lf))
