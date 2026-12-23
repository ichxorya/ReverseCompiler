import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import re, sys
n = b = z = 0
for l in open(sys.argv[1], encoding="utf-8"):
    m = re.match(r"(0x\w+) (\d+) B rows (\d+) \| (\d+) alternatives, (\d+) texts, (\d+) do not compile \| (.*)", l)
    if m:
        n += 1
        L = [int(x) for x in re.findall(r"(?:^|; )(\d+):", m.group(7))]
        if L and min(L) < int(m.group(3)): b += 1; print(l.strip()[:200])
        z += int(m.group(6))
print(n, "functions, fewer rows in", b, "texts that do not compile", z)
