"""rcintrin: which number c2 gives each compiler intrinsic (tuple opcode 0x553, number at +0x48).

Every prototype of the compiler's own headers is compiled as one call; the number is read from the first instruction list
(IL0).  Result: data/intrin.json  {number: {"name", "ret", "args": [types], "const": [argument positions]}}

  rcintrin.py build | show [SUBSTR]
"""
import sys, re, json, collections
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rccl, rcil0

INCD = ROOT / "local" / "vs2012" / "Program Files" / "Microsoft Visual Studio 11.0" / "VC" / "include"
OUT = ROOT / "data" / "intrin.json"
HEAD = "#include <intrin.h>\n#include <math.h>\n#include <string.h>\n#include <stdlib.h>\n#include <wchar.h>\n"
EXTRA = [("double", "fabs", ["double"]), ("double", "sqrt", ["double"]), ("double", "sin", ["double"]),
         ("double", "cos", ["double"]), ("double", "tan", ["double"]), ("double", "atan", ["double"]),
         ("double", "atan2", ["double", "double"]), ("double", "exp", ["double"]), ("double", "log", ["double"]),
         ("double", "log10", ["double"]), ("double", "fmod", ["double", "double"]), ("double", "pow", ["double", "double"]),
         ("double", "floor", ["double"]), ("double", "ceil", ["double"]), ("double", "acos", ["double"]),
         ("double", "asin", ["double"]),
         ("float", "sqrtf", ["float"]), ("float", "sinf", ["float"]), ("float", "cosf", ["float"]),
         ("float", "tanf", ["float"]), ("float", "atanf", ["float"]), ("float", "atan2f", ["float", "float"]),
         ("float", "expf", ["float"]), ("float", "logf", ["float"]), ("float", "log10f", ["float"]),
         ("float", "fmodf", ["float", "float"]), ("float", "powf", ["float", "float"]), ("float", "floorf", ["float"]),
         ("float", "ceilf", ["float"]), ("float", "acosf", ["float"]), ("float", "asinf", ["float"]),
         ("void*", "memcpy", ["void*", "const void*", "size_t"]), ("void*", "memset", ["void*", "int", "size_t"]),
         ("int", "memcmp", ["const void*", "const void*", "size_t"]), ("size_t", "strlen", ["const char*"]),
         ("int", "strcmp", ["const char*", "const char*"]), ("char*", "strcpy", ["char*", "const char*"]),
         ("char*", "strcat", ["char*", "const char*"]), ("size_t", "wcslen", ["const wchar_t*"]),
         ("int", "wcscmp", ["const wchar_t*", "const wchar_t*"]), ("wchar_t*", "wcscpy", ["wchar_t*", "const wchar_t*"]),
         ("int", "abs", ["int"]), ("long", "labs", ["long"]), ("__int64", "_abs64", ["__int64"]),
         ("unsigned int", "_rotl", ["unsigned int", "int"]), ("unsigned int", "_rotr", ["unsigned int", "int"]),
         ("unsigned __int64", "_rotl64", ["unsigned __int64", "int"]), ("unsigned __int64", "_rotr64", ["unsigned __int64", "int"]),
         ("unsigned short", "_byteswap_ushort", ["unsigned short"]), ("unsigned long", "_byteswap_ulong", ["unsigned long"]),
         ("unsigned __int64", "_byteswap_uint64", ["unsigned __int64"]), ("void*", "_alloca", ["size_t"])]


def protos():
    seen, out = set(), []
    for r, n, a in EXTRA:
        seen.add(n)
        out.append((r, n, a))
    for h in ("xmmintrin.h", "emmintrin.h", "pmmintrin.h", "tmmintrin.h", "smmintrin.h", "nmmintrin.h", "intrin.h"):
        t = (INCD / h).read_text(encoding="latin-1")
        t = re.sub(r"/\*.*?\*/", " ", t, flags=re.S)
        t = re.sub(r"//[^\n]*", "", t)
        t = re.sub(r"\n\s*#[^\n]*", "\n", t)
        t = re.sub(r"__MACHINE\w*\(", "(", t)
        for m in re.finditer(r"\(?\s*(?:extern\s+)?((?:unsigned |signed |const )?[\w]+(?:\s*\*)?(?: __int64| int| long| char| short)?(?:\s*\*)?)\s+(?:__cdecl\s+|__fastcall\s+)?(_\w+)\s*\(([^(){};]*)\)\s*\)?\s*;?", t):
            r, n, a = m.group(1).strip(), m.group(2), m.group(3)
            if n in seen or r in ("return", "typedef", "else", "define"):
                continue
            args = []
            ok = True
            for x in ([] if a.strip() in ("", "void") else a.split(",")):
                x = re.sub(r"\s+", " ", x.strip())
                x = re.sub(r"\b_(In|Out|Inout)\w*_\b", "", x).strip()
                if x == "...":
                    ok = False
                    break
                y = re.match(r"^(.*?[\*\s])_?[A-Za-z_]\w*$", x)
                base = (y.group(1) if y else x).strip()
                if base in ("unsigned", "const", "volatile", "signed", "") or base.endswith((" volatile", " const")):
                    base = x
                args.append(base)
            if ok:
                seen.add(n)
                out.append((r, n, args))
    return out


def unit(ps, const):
    L = [HEAD]
    for i, (r, n, a) in enumerate(ps):
        c = const.get(n, set())
        pars = ", ".join("%s p%d" % (t, k) for k, t in enumerate(a) if k not in c)
        call = "%s(%s)" % (n, ", ".join("p%d" % k if k not in c else "3" for k in range(len(a))))
        L.append("%s f%d_(%s) { %s%s; }" % (r, i, pars, "" if r == "void" else "return ", call))
    return "\n".join(L) + "\n"


def build():
    ps = protos()
    print("prototypes", len(ps))
    const, table, bad = {}, {}, 0
    first = HEAD.count("\n") + 1
    for b in range(0, len(ps), 60):
        part = ps[b:b + 60]
        for _try in range(12):
            r = rccl.compile_text(unit(part, const), ["/O2", "/GS-", "/MD", "/EHsc", "/w"])
            if not r["rc"]:
                break
            lines = {int(m) for m in re.findall(r"c\.cpp\((\d+)\)\s*:\s*(?:fatal )?error", r["out"] or "")}
            drop = []
            for ln in lines:
                k = ln - first - 1
                if 0 <= k < len(part):
                    n, a = part[k][1], part[k][2]
                    ints = {j for j, t in enumerate(a) if re.sub(r"const ", "", t) in ("int", "unsigned int", "unsigned", "unsigned char", "char")}
                    if n not in const and ints:
                        const[n] = {max(ints)}
                    elif n in const and const[n] != ints:
                        const[n] = ints
                    else:
                        drop.append(k)
            if not lines:
                print("batch", b, (r["out"] or "")[-300:])
                part = []
                break
            for k in sorted(drop, reverse=True):
                bad += 1
                del part[k]
        if not part:
            continue
        c = rcil0.capture(unit(part, const), ["/O2", "/GS-", "/MD", "/EHsc", "/w"])
        for nm, F in c["funcs"].items():
            m = re.match(r"\?f(\d+)_@", nm)
            if not m:
                continue
            q = part[int(m.group(1))]
            ids = [x["intr"] for x in F["rows"] if x["fl"] & 1 and x["op"] == 0x553]
            if len(ids) == 1:
                table.setdefault(str(ids[0]), []).append({"name": q[1], "ret": q[0], "args": q[2], "const": sorted(const.get(q[1], ()))})
    OUT.write_text(json.dumps(table, indent=0), encoding="utf-8")
    print("numbers", len(table), "names", sum(len(v) for v in table.values()), "dropped", bad)


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        build()
    elif sys.argv[1:2] == ["show"]:
        for k, v in json.loads(OUT.read_text(encoding="utf-8")).items():
            t = ", ".join("%s %s(%s)%s" % (x["ret"], x["name"], ", ".join(x["args"]), " const %s" % x["const"] if x["const"] else "") for x in v)
            if len(sys.argv) < 3 or sys.argv[2] in t:
                print("%x" % int(k), t)
    else:
        print(__doc__)
