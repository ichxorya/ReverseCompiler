"""extbuild: the eleven open-source projects that serve as a second test set: where their sources lie, how they are compiled with the
game's compiler, and how one DLL with a debug file is linked from the objects of a project (rcext.py reads the result).

  python rc/extbuild.py objects PROJECT.. [workers=2]     sources in local/ext_src -> local/ext_build/PROJECT/*.obj
  python rc/extbuild.py link PROJECT..                    -> local/ext_build/PROJECT/link/PROJECT.dll and .pdb
"""
import collections
import concurrent.futures as cf
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

from rcpath import ROOT

EXT = ROOT / "local" / "ext_src" / "refs" / "ext_pilot"
EXT2 = ROOT / "local" / "ext_src" / "refs" / "ext_b2"
BUILD = ROOT / "local" / "ext_build"                      # ext_build/<project>/<flat source path>.obj

BUNDLED = {"glew", "nvparse", "nedmalloc", "tinyxml", "glui", "zlib", "zzip", "libpng", "png", "jpeg", "jpg",
           "freetype", "stb", "glut", "contrib", "test", "tests", "unittests", "demo", "demos", "samples", "sample",
           "examples", "tools", "android", "flashcc", "glx", "nacl", "osx", "ios", "emscripten", "winrt", "makesdna",
           # batch 2: Irrlicht's bundled codecs / archives, Newton's pthreads, Torque3D's non-Windows platforms + tests
           "jpeglib", "bzip2", "lzma", "aesgladman", "macosx", "pthreads.2", "platformmac", "platformposix",
           "platformx86unix", "unit"}


def bundled(rel):
    parts = [p.lower() for p in Path(rel).parts]
    return any(p in BUNDLED for p in parts[:-1]) or parts[-1].startswith(("tinyxml", "glew"))


def trees():
    b = EXT / "bullet" / "bullet3-2.82"
    a = EXT / "angelscript" / "sdk"
    r = next((EXT / "recast").glob("recastnavigation-*"))
    o = EXT / "ogre" / "ogre-1-9-0"
    ogre_common = [EXT / "ogre" / "cfg", o / "OgreMain" / "include", o / "OgreMain" / "include" / "WIN32"]
    ogre_common += sorted(p for p in (o / "Components").glob("*/include"))
    ogre_common += sorted(p for p in (o / "PlugIns").glob("*/include"))
    return {
        "bullet": dict(root=b, dirs=["src", "Extras/ConvexDecomposition", "Extras/GIMPACTUtils", "Extras/HACD",
                                     "Extras/Serialize"],
                       inc=[b / "src", b / "Extras/Serialize/BulletFileLoader", b / "Extras/Serialize/BulletWorldImporter",
                            b / "Extras/GIMPACTUtils", b / "Extras/ConvexDecomposition", b / "Extras/HACD"],
                       defs=["WIN32", "NDEBUG", "_CRT_SECURE_NO_WARNINGS"], units=None),
        "angelscript": dict(root=a, dirs=["angelscript/source", "add_on"],
                            inc=[a / "angelscript/include", a / "add_on"],
                            defs=["WIN32", "NDEBUG", "_CRT_SECURE_NO_WARNINGS"], units=None),
        "recast": dict(root=r, dirs=["Recast/Source", "Detour/Source", "DetourCrowd/Source", "DetourTileCache/Source",
                                     "DebugUtils/Source"],
                       inc=[r / d / "Include" for d in ("Recast", "Detour", "DetourCrowd", "DetourTileCache",
                                                       "DebugUtils")],
                       defs=["WIN32", "NDEBUG", "_CRT_SECURE_NO_WARNINGS"], units=None),
        # units: per render system its own include dirs (GL and GL3Plus share header names)
        "ogre": dict(root=o, dirs=["OgreMain/src", "Components", "PlugIns", "RenderSystems/GL",
                                   "RenderSystems/Direct3D9", "RenderSystems/Direct3D11"],
                     inc=ogre_common, defs=["WIN32", "_WINDOWS", "NDEBUG", "_CRT_SECURE_NO_WARNINGS",
                                            "OGRE_NONCLIENT_BUILD", "NOMINMAX"],
                     units=["RenderSystems/GL", "RenderSystems/Direct3D9", "RenderSystems/Direct3D11"]),
        **trees_b2(),
    }


def trees_b2():
    """Batch 2. Setup: include paths and defines; Assimp one hand-written revision.h (refs/ext_b2/assimp/cfg);
    CEGUI's three cmake templates configured with cmake's defaults (refs/ext_b2/cegui/cfg, a deviation from the
    one-header limit, reported with the result)."""
    w = ["WIN32", "_WINDOWS", "NDEBUG", "_CRT_SECURE_NO_WARNINGS", "_SCL_SECURE_NO_WARNINGS"]
    irr = EXT2 / "irrlicht" / "irrlicht-1.8.1"
    irs = irr / "source" / "Irrlicht"
    nw = EXT2 / "newton" / "newton-dynamics-newton-3.13"
    nwc = nw / "coreLibrary_300" / "source"
    bx = EXT2 / "box2d" / "box2d-2.3.1" / "Box2D"
    sq = EXT2 / "squirrel" / "SQUIRREL3"
    asp = EXT2 / "assimp" / "assimp-3.1.1"
    ce = EXT2 / "cegui" / "cegui-0-8-4" / "cegui"
    t3 = EXT2 / "torque3d" / "Torque3D-3.5.1"
    if not irr.exists():
        return {}
    return {
        "irrlicht": dict(root=irr, dirs=["source/Irrlicht"],
                         inc=[irr / "include", irs, irs / "zlib", irs / "jpeglib", irs / "libpng", irs / "bzip2",
                              irs / "lzma", irs / "aesGladman"],
                         defs=w + ["_IRR_STATIC_LIB_", "NO_IRR_COMPILE_WITH_DIRECT3D_8_",
                                   "NO_IRR_COMPILE_WITH_DIRECT3D_9_"], units=None),
        "newton": dict(root=nw, dirs=["coreLibrary_300/source/core", "coreLibrary_300/source/physics",
                                      "coreLibrary_300/source/meshUtil", "coreLibrary_300/source/newton",
                                      "packages/dMath", "packages/dContainers", "packages/dCustomJoints"],
                       inc=[nwc / "core", nwc / "physics", nwc / "meshUtil", nwc / "newton", nwc / "pthreads.2",
                            nw / "packages" / "dMath", nw / "packages" / "dContainers",
                            nw / "packages" / "dCustomJoints"],
                       defs=w + ["_WIN_64_VER", "_NEWTON_STATIC_LIB", "_CUSTOM_JOINTS_STATIC_LIB", "PTW32_STATIC_LIB"],
                       units=None),
        "box2d": dict(root=bx, dirs=["Box2D"], inc=[bx], defs=w, units=None),
        "squirrel": dict(root=sq, dirs=["squirrel", "sqstdlib"], inc=[sq / "include"], defs=w, units=None),
        "assimp": dict(root=asp, dirs=["code"],
                       inc=[EXT2 / "assimp" / "cfg", asp / "include", asp / "code", asp / "code" / "BoostWorkaround",
                            asp / "contrib" / "zlib", irs / "zlib", asp / "contrib" / "unzip",
                            asp / "contrib" / "irrXML", asp / "contrib" / "ConvertUTF", asp / "contrib" / "poly2tri",
                            asp / "contrib" / "clipper"],
                       defs=w + ["ASSIMP_BUILD_BOOST_WORKAROUND", "ASSIMP_BUILD_NO_C4D_IMPORTER"], units=None),
        "cegui": dict(root=ce, dirs=["src"], inc=[EXT2 / "cegui" / "cfg", ce / "include"],
                      defs=w + ["CEGUI_STATIC", "NOMINMAX"], units=None),
        "torque3d": dict(root=t3, dirs=["Engine/source"],
                         inc=[t3 / "Engine" / "source", t3 / "Templates" / "Full" / "source"]
                         + sorted(p for p in (t3 / "Engine" / "lib").iterdir() if p.is_dir()),
                         defs=w + ["UNICODE", "TORQUE_UNICODE", "TORQUE_SHADERGEN", "INITGUID", "PCRE_STATIC",
                                   "TORQUE_OPCODE", "ICE_NO_DLL", "BAN_OPCODE_AUTOLINK", "TORQUE_SHARED"],
                         units=None),
    }


def parse_obj(b):
    """-> [(name, size, first_file, first_line)]; first_file/line None when the line table has no entry."""
    _, nsec, _, psym, nsym, opt, _ = struct.unpack_from("<HHIIIHH", b, 0)
    secs = []
    for i in range(nsec):
        o = 20 + opt + 40 * i
        name = b[o:o + 8].rstrip(b"\0").decode("latin1")
        size, ptr, prel = struct.unpack_from("<III", b, o + 16)
        nrel = struct.unpack_from("<H", b, o + 32)[0]
        ch = struct.unpack_from("<I", b, o + 36)[0]
        secs.append((name, size, ptr, prel, nrel, ch))
    strtab = psym + 18 * nsym
    names, by = {}, collections.defaultdict(list)
    i = 0
    while i < nsym:
        o = psym + 18 * i
        raw = b[o:o + 8]
        val, sec, typ, cls, naux = struct.unpack_from("<IhHBB", b, o + 8)
        if raw[:4] == b"\0\0\0\0":
            off = struct.unpack_from("<I", raw, 4)[0]
            nm = b[strtab + off:b.index(b"\0", strtab + off)].decode("latin1")
        else:
            nm = raw.rstrip(b"\0").decode("latin1")
        names[i] = nm
        if sec > 0 and (typ & 0x30) == 0x20 and cls in (2, 3) and secs[sec - 1][5] & 0x20:
            by[sec].append((val, nm))
        i += 1 + naux
    # CodeView: string table (F3), file checksums (F4), line blocks (F2) per function symbol
    f3 = f4 = None
    lines = {}                                       # function name -> (fileid, first line)
    for si, (nm, size, ptr, prel, nrel, ch) in enumerate(secs):
        if nm != ".debug$S" or size < 4:
            continue
        rel = {}
        for k in range(nrel):
            va, sym, _ = struct.unpack_from("<IIH", b, prel + 10 * k)
            rel[va] = sym
        data = b[ptr:ptr + size]
        if struct.unpack_from("<I", data, 0)[0] != 4:
            continue
        p = 4
        while p + 8 <= len(data):
            st, ln = struct.unpack_from("<II", data, p)
            body = p + 8
            if st == 0xF3:
                f3 = data[body:body + ln]
            elif st == 0xF4:
                f4 = data[body:body + ln]
            elif st == 0xF2 and ln >= 12:
                fn = names.get(rel.get(body))
                _, _, flags, _ = struct.unpack_from("<IHHI", data, body)
                q, end, best = body + 12, body + ln, None
                while q + 12 <= end:
                    fid, nl, cb = struct.unpack_from("<III", data, q)
                    for k in range(nl):
                        off, fl = struct.unpack_from("<II", data, q + 12 + 8 * k)
                        line = fl & 0xFFFFFF
                        if line < 0xF00000 and (best is None or off < best[0]):
                            best = (off, fid, line)
                    q += max(cb, 12)
                if fn and best and fn not in lines:
                    lines[fn] = best[1:]
            p = body + ((ln + 3) & ~3)
    def fname(fid):
        if f3 is None or f4 is None or fid + 4 > len(f4):
            return None
        o = struct.unpack_from("<I", f4, fid)[0]
        return f3[o:f3.index(b"\0", o)].decode("latin1")
    out = []
    for sec, fs in by.items():
        fs.sort()
        for k, (v, nm) in enumerate(fs):
            end = fs[k + 1][0] if k + 1 < len(fs) else secs[sec - 1][1]
            fl = lines.get(nm)
            out.append((nm, end - v, fname(fl[0]) if fl else None, fl[1] if fl else None))
    return out


FLAGS = ["/O2", "/Gy", "/GS-", "/MD", "/W0", "/Z7", "/EHsc", "/GR"]


def obj_path(name, root, src):
    return BUILD / name / (src.relative_to(root).as_posix().replace("/", "__") + ".obj")


def compile_one(cl, cenv, src, inc, defs, obj):
    """Compile one file to `obj` (kept; reused while newer than the source) and parse it; None if it fails."""
    if obj.exists() and obj.stat().st_mtime > src.stat().st_mtime:
        return parse_obj(obj.read_bytes())
    obj.parent.mkdir(parents=True, exist_ok=True)
    args = [str(cl), "/nologo", "/c"] + FLAGS + [
            "/TC" if src.suffix == ".c" else "/TP", "/I", str(src.parent)]
    for d in inc:
        args += ["/I", str(d)]
    args += ["/D" + d for d in defs] + ["/Fo" + str(obj), str(src)]
    try:
        p = subprocess.run(args, env=cenv, capture_output=True, text=True, timeout=300,
                           creationflags=0x08000000 if os.name == "nt" else 0)
    except subprocess.TimeoutExpired:
        return None
    if p.returncode or not obj.exists():
        obj.unlink(missing_ok=True)
        return None
    return parse_obj(obj.read_bytes())


_SRC = {}


def span_end(path, first):
    """Line of the brace closing the first '{' at or after line `first` (1-based); None if not found."""
    if path not in _SRC:
        try:
            _SRC[path] = Path(path).read_text(encoding="latin1").split("\n")
        except OSError:
            _SRC[path] = None
    ls = _SRC[path]
    if not ls or first < 1 or first > len(ls):
        return None
    depth, seen, blk = 0, False, False
    for n in range(first - 1, min(len(ls), first - 1 + 20000)):
        s, j, q = ls[n], 0, None
        while j < len(s):
            c = s[j]
            if blk:
                if s.startswith("*/", j):
                    blk, j = False, j + 1
            elif q:
                if c == "\\":
                    j += 1
                elif c == q:
                    q = None
            elif s.startswith("//", j):
                break
            elif s.startswith("/*", j):
                blk, j = True, j + 1
            elif c in "\"'":
                q = c
            elif c == "{":
                depth, seen = depth + 1, True
            elif c == "}" and seen:
                depth -= 1
                if depth == 0:
                    return n + 1
            j += 1
    return None


def env():
    """(cl.exe, environment) of the compiler"""
    p = str(ROOT / "local" / "f4check")
    if p not in sys.path:
        sys.path.append(p)
    import msvc11
    return msvc11.environment()


UNRES = re.compile(r'unresolved external symbol (?:"[^"]*" \((\S+)\)|(\S+))')


def stub_obj(path, names):
    """A COFF object that defines every name: __imp_* as 8-byte data slots (.data), the rest as 16-byte int3 code
    stubs (.text). Each unresolved external gets its own address and its PDB public name, so distinct callees stay
    distinct (the kit has no CRT / Windows import libraries)."""
    imp = sorted(n for n in names if n.startswith("__imp_"))
    code = sorted(n for n in names if not n.startswith("__imp_"))
    text, data = b"\xcc" * (16 * len(code)), b"\0" * (8 * len(imp))
    hdr_end = 20 + 40 * 2
    syms, strtab = [], bytearray(b"\0\0\0\0")
    for sec, lst, step, typ in ((1, code, 16, 0x20), (2, imp, 8, 0)):
        for i, n in enumerate(lst):
            nb = n.encode("latin-1")
            if len(nb) <= 8:
                field = nb.ljust(8, b"\0")
            else:
                field = struct.pack("<II", 0, len(strtab))
                strtab += nb + b"\0"
            syms.append(field + struct.pack("<IhHBB", i * step, sec, typ, 2, 0))
    struct.pack_into("<I", strtab, 0, len(strtab))
    p_text = hdr_end
    p_data = p_text + len(text)
    p_sym = p_data + len(data)
    out = struct.pack("<HHIIIHH", 0x8664, 2, 0, p_sym, len(syms), 0, 0)
    out += struct.pack("<8sIIIIIIHHI", b".text", 0, 0, len(text), p_text if text else 0, 0, 0, 0, 0, 0x60500020)
    out += struct.pack("<8sIIIIIIHHI", b".data", 0, 0, len(data), p_data if data else 0, 0, 0, 0, 0, 0xC0500040)
    path.write_bytes(out + text + data + b"".join(syms) + bytes(strtab))


def link(name, cl, cenv):
    objs = sorted((BUILD / name).glob("*.obj"))
    out = BUILD / name / "link"
    out.mkdir(exist_ok=True)
    dll, pdb = out / (name + ".dll"), out / (name + ".pdb")
    rsp = out / "objs.rsp"
    stub = out / "stubs.obj"
    lk = Path(cl).parent / "link.exe"
    base = [str(lk), "/nologo", "/DLL", "/NOENTRY", "/DEBUG", "/INCREMENTAL:NO", "/OPT:NOREF", "/OPT:NOICF",
            "/NODEFAULTLIB", "/FORCE:MULTIPLE", "/FORCE:UNRESOLVED", "/MACHINE:X64", "/OUT:" + str(dll),
            "/PDB:" + str(pdb), "@" + str(rsp)]
    unres = set()
    for attempt in range(2):                     # pass 1 lists the unresolved externals, pass 2 links their stubs
        lst = objs + ([stub] if unres else [])
        rsp.write_text("\n".join('"%s"' % o for o in lst), encoding="utf-8")
        p = subprocess.run(base, env=cenv, capture_output=True, text=True, timeout=1800,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        found = {a or b for a, b in UNRES.findall(p.stdout)}
        if attempt == 0:
            unres = found
            if not unres:
                break
            stub_obj(stub, unres)
        left = found
    if not dll.exists():
        raise RuntimeError("link failed: " + p.stdout[-2000:])
    return dll, pdb, len(objs), (len(unres), len(left) if unres else 0), unres


def unqual(pname):
    """Name to look for at the declarator: last scope component without template arguments."""
    s = re.sub(r"<[^<>]*>", "", re.sub(r"<[^<>]*>", "", re.sub(r"<[^<>]*>", "", pname)))
    last = s.split("::")[-1].strip()
    if last.startswith("operator"):
        return "operator"
    return last


def decl_start(ls, first, pname):
    base = unqual(pname)
    if not base or not re.match(r"~?[A-Za-z_]\w*$", base):
        return None
    pat = re.compile(r"(?<![\w.>])" + re.escape(base) + r"\s*\(" if base != "operator" else r"\boperator\b")
    for n in range(first, max(0, first - 200), -1):  # long parameter / initialiser lists: up to 200 lines
        st = ls[n - 1].strip()
        if n < first and (st.endswith(";") or st in ("}", "};")):
            return None                                  # a statement or the previous definition: not a declarator
        if pat.search(ls[n - 1]):
            d = n
            while d > 1 and d > n - 3:
                prev = ls[d - 2].strip()
                if not prev or prev.endswith((";", "}", "{", "*/")) or prev.startswith(("#", "//", "/*", "*")):
                    break
                d -= 1
            return d
    return None


BLANK = re.compile(r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S)


def opening(ls, a):
    """(line of the first '{' at or after line a, whether a ';' outside parentheses comes before it)."""
    d, semi = 0, False
    for n in range(a, min(len(ls), a + 200) + 1):
        for c in BLANK.sub("", ls[n - 1]):
            if c == "{":
                return n, semi
            if c == "(":
                d += 1
            elif c == ")":
                d = max(0, d - 1)
            elif c == ";" and d == 0:
                semi = True
    return None, semi


def units(name, t):
    """[(source file, include folders)] of a project"""
    root, out = t["root"], []
    for d in t["dirs"]:
        for p in sorted((root / d).rglob("*")):
            if p.suffix in (".c", ".cpp") and not bundled(p.relative_to(root)):
                inc = list(t["inc"])
                for u in t["units"] or ():
                    if p.relative_to(root).as_posix().startswith(u + "/"):
                        inc += sorted(x for x in (root / u).rglob("*") if x.is_dir() and x.name.lower() == "include"
                                      and not bundled(x.relative_to(root) / "x"))
                        inc += [root / u / "include", root / u / "src"]
                out.append((p, inc))
    return out


def main(a):
    if len(a) < 2 or a[0] not in ("objects", "link"):
        print(__doc__); return 1
    w = next((int(x[8:]) for x in a if x.startswith("workers=")), 2); cl, cenv = env()
    for name in [x for x in a[1:] if "=" not in x]:
        t = trees()[name]
        if a[0] == "link":
            print(name, link(name, cl, cenv)[:4]); continue
        U = units(name, t)
        with cf.ThreadPoolExecutor(w) as ex:
            R = list(ex.map(lambda u: compile_one(cl, cenv, u[0], u[1], t["defs"], obj_path(name, t["root"], u[0])), U))
        print(name, "files", len(U), "compiled", sum(r is not None for r in R), "functions", sum(len(r) for r in R if r))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
