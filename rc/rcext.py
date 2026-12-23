"""rcext: other projects compiled with the same compiler as a test set of the reader (their sources are known).

Eleven open-source projects (extbuild.py compiled them and linked one DLL + PDB each): cl
17.00.61030 x64, /O2 /Gy /GS- /MD /W0 /Z7 /EHsc /GR.  use(project) puts the project in the place of the game: the image,
the function sizes, the debug records and prototypes, the symbol names, the exception handlers, the variadic list and the
flags all come from the project then, in every module of the reader.  The reader itself is unchanged.

    use(project, rec=True)      switch (None = back to the game); worker processes started afterwards switch by themselves
                                (environment RCEXT = project, RCEXT_REC = 1 | 0, read when rcpe is imported)
                                rec=False: no debug record for any function, the state 83 % of the game's functions are in
    functions(project)          [(address, size, name)] sorted by address; kind= "own" (a file of the project), "lib"
                                (STL / CRT headers), "gen" (written by the compiler); default all three, no funclets
    source(project, address)    (file, first line, last line, text) of the definition, or None
    truth(project, address)     (truths: many functions, one compile per file) the compile of the function's own source file: {"name", "flags", "text", "first", "opt", "rows"}
                                first / opt = instruction lists (rcil0) at the entry and the return of GlobalOptimize
    decorated(address)          decorated name in the current project

    rcext.py build [PROJECT ..]    index (local/ext_db/<project>.db); done by itself at the first use
    rcext.py list PROJECT [LO HI]  functions
    rcext.py show PROJECT ADDR     source and the game-side listing
    rcext.py truth PROJECT ADDR [first|opt]   statements of the first list / the optimized list

How the switch is made (one place per data source; `rcpe.EXT` is the project or None):
  image            rcpe.image(): the DLL moved to 0x140000000 (base relocations applied), so that every address
                   computation with the game's base holds
  handlers         rcpe.cxx_handlers(): the public __CxxFrameHandler3
  sizes            rcdec._kit_size: length in the debug information (function_index.json of the game)
  records          rc/pdbfull.get / _static_member, rc/devcalls.procs / callees / sizes: replaced while a project is in use
  symbols          rccmp.kit_symbols: the public symbols (f4decomp_symbols.json of the game)
  imports          rclow.iat: the slots of the undefined __imp_ symbols (the DLLs have no import directory)
  variadic         rcdec.variadic: the scan of rcsig over the project (variadic.json of the game)
  flags            rcbench.flag_sets_of
  true source      rcprint.truth_cap: truth()
Undefined functions: the link wrote 16 bytes `int3` for each.  C and std names become `jmp [slot]`, what the game has for
its imports; other C++ names get the argument registers of their decorated type (the game has a body to read there)."""
import collections
import json
import os
import re
import sqlite3
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
from rcpath import ROOT  # noqa: E402
for _p in (ROOT / "rc", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import rcpe  # noqa: E402

BUILD = ROOT / "local" / "ext_build"
DB = ROOT / "local" / "ext_db"
BASE = 0x140000000
PROJECTS = ["bullet", "angelscript", "recast", "ogre", "irrlicht", "newton", "box2d", "squirrel", "assimp", "cegui", "torque3d"]
FLAGS = ["/O2", "/Gy", "/GS-", "/MD", "/EHsc", "/GR"]          # what the objects were built with (/W0 /Z7 change no code)
VERSION = 6
_SEP = b"\x01"                                              # stands for the path separators in the line tables


class _Lines:
    """pdbfull.scan keeps base file names only: with the separators replaced it keeps the whole path"""
    def __enter__(self):
        import pdbfull
        self.m, self.old = pdbfull, pdbfull._names
        pdbfull._names = lambda msf: self.old(msf).replace(b"\\", _SEP).replace(b"/", _SEP)

    def __exit__(self, *a):
        self.m._names = self.old


def _publics(msf):
    import pdbfull
    dbi = msf.stream(3)
    secs = pdbfull._sections(msf, dbi, None)
    s = msf.stream(struct.unpack_from("<H", dbi, 20)[0])
    out, o = collections.defaultdict(list), 0
    while o + 4 <= len(s):
        ln, kind = struct.unpack_from("<HH", s, o)
        if kind == 0x110e:
            _, off, seg = struct.unpack_from("<IIH", s, o + 4)
            nm, _ = pdbfull._cstr(s, o + 14)
            if 0 < seg <= len(secs):
                out[secs[seg - 1] + off].append(nm)
        o += 2 + ln
    return out


def undecorate(m, flags=0):
    import ctypes
    b = ctypes.create_string_buffer(8192)
    n = ctypes.windll.dbghelp.UnDecorateSymbolName(m.encode("latin-1"), b, 8192, flags)
    return b.value.decode("latin-1") if n else m


def _split(s):
    """top-level commas"""
    out, d, k = [], 0, 0
    for i, c in enumerate(s):
        if c in "<(":
            d += 1
        elif c in ">)":
            d -= 1
        elif c == "," and not d:
            out.append(s[k:i].strip())
            k = i + 1
    return out + [s[k:].strip()]


def prototype(m):
    """{"params", "return", "class"} of an undefined C++ function from its decorated name, None for data and C names"""
    if not m.startswith("?"):
        return None
    t = undecorate(m).replace(" __ptr64", "").replace("__ptr64", "")
    if "__cdecl" not in t or m.startswith(("??_7", "??_R", "??_8")):
        return None
    head, _, rest = t.partition("__cdecl")
    rest = rest.strip()
    d, k = 0, None
    for i in range(len(rest) - 1, -1, -1):                    # the parameter list is the last bracket pair
        if rest[i] == ")":
            d += 1
        elif rest[i] == "(":
            d -= 1
            if not d:
                k = i
                break
    if k is None:
        return None
    name, ps = rest[:k].strip(), rest[k + 1:rest.rindex(")")].strip()
    acc = re.match(r"(?:(?:\[thunk\]:|public:|private:|protected:)\s*)*(static\s+|virtual\s+)?(.*)$", head.strip())
    ret = re.sub(r"\b(class|struct|union|enum) ", "", acc.group(2)).strip()
    member = bool(re.match(r"(public|private|protected):", head.strip().replace("[thunk]:", "")))
    x = {"name": name, "params": [] if ps in ("void", "") else [re.sub(r"\b(class|struct|union|enum) ", "", p) for p in _split(ps)],
         "static": bool(member and "static " in (acc.group(1) or "")), "cls": name.rsplit("::", 1)[0] if member else None}
    if x["params"] and x["params"][-1] == "...":
        x["params"][-1] = "void"                            # what the debug record says for `...`
    if ret or not member:
        x["ret"] = ret or "void"
    else:                                                    # constructor (returns this) / destructor
        x["ret"] = "void *" if "~" not in name and not m.startswith("??1") else "void"
    return x


# ---------------------------------------------------------------------------------------------------- the index
def here(path):
    """a source path as the debug file names it -> the same file in this project (the projects were compiled in another folder)"""
    m = re.search(r"[\\/](refs[\\/](?:ext_pilot|ext_b2)|kit[\\/]vs2012)[\\/]", path, re.I)
    if not m:
        return path
    k = m.group(1).lower().replace("\\", "/")
    return str(ROOT / "local" / ("vs2012" if k.startswith("kit") else "ext_src/" + k) / path[m.end():])


def _kind(p, path, root):
    n = p["name"]
    if re.search(r"'::(`\d+'::)?(dtor|catch|filt|fin)\$\d+", n):
        return "funclet"
    if "`dynamic " in n or "`vector deleting destructor'" in n or "`scalar deleting destructor'" in n or not path or \
            "`vcall'" in n or "`vbase" in n or "`default constructor closure'" in n:
        return "gen"
    return "own" if path.lower().startswith(root) else "lib"


def _image(project):
    """the project's DLL as if it had been linked at the game's base, undefined functions written as import jumps"""
    im = rcpe.Image(BUILD / project / "link" / (project + ".dll"))
    b, d = bytearray(im.b), BASE - im.base
    e = struct.unpack_from("<I", b, 0x3c)[0]
    rva, size = struct.unpack_from("<II", b, e + 24 + 112 + 5 * 8)
    o = im.off(rva) if rva else 0
    end = o + size if rva else 0
    while o < end:
        page, blk = struct.unpack_from("<II", b, o)
        if blk < 8:
            break
        for i in range((blk - 8) // 2):
            x = struct.unpack_from("<H", b, o + 8 + 2 * i)[0]
            if x >> 12 == 10:
                q = im.off(page + (x & 0xfff))
                struct.pack_into("<Q", b, q, (struct.unpack_from("<Q", b, q)[0] + d) & 0xffffffffffffffff)
        o += blk
    struct.pack_into("<Q", b, e + 24 + 24, BASE)
    im.b, im.base = b, BASE
    return im


def build(project, log=True):
    """index of a project: functions with sizes, names, files, debug records, prototypes; public symbols"""
    import devcalls
    import pdbfull
    d = BUILD / project / "link" / project
    msf = pdbfull.MSF(str(d) + ".pdb")
    with _Lines():
        procs = pdbfull.scan(msf)
    T = pdbfull.Types(msf)
    T.referenced = lambda *a, **k: None                      # no layouts: the reader does not read them
    pub = _publics(msf)
    im = _image(project)
    root = str(Path(__import__("extbuild").trees()[project]["root"]).resolve()).lower().replace("/", "\\")
    DB.mkdir(parents=True, exist_ok=True)
    tmp = DB / (project + ".tmp")
    tmp.unlink(missing_ok=True)
    c = sqlite3.connect(tmp)
    c.execute("create table fn(addr integer primary key, size, name, deco, kind, file, line, obj, sk, sig)")
    c.execute("create table kv(k primary key, v)")
    for rva, p in sorted(procs.items()):
        rows = p.get("lines") or []
        path = here(rows[0][1].replace("\x01", "\\")) if rows else ""
        line = rows[0][2] if rows else 0
        for r in rows:
            r[1] = r[1].rsplit("\x01", 1)[-1]
        sk = pdbfull.skeleton(T, p)
        sk["tier"], sk["dev_rva"] = "high", "0x%x" % rva
        try:
            sig = devcalls._sig(T, p["type"]) or {}
        except Exception:                                    # noqa: BLE001
            sig = {}
        sig["name"], sig["len"] = p["name"], p["len"]
        c.execute("insert into fn values(?,?,?,?,?,?,?,?,?,?)", (BASE + rva, p["len"], p["name"], (pub.get(rva) or [None])[0],
                  _kind(p, path, root), path, line, p["obj"], zlib.compress(json.dumps(sk).encode()), json.dumps(sig)))
    text = next(s for s in im.secs if s[0].startswith(".text"))
    syms, imports, stubs = {}, [], {}
    for rva, names in pub.items():
        for n in names:
            syms[n] = BASE + rva
            if n.startswith("__imp_"):
                imports.append(BASE + rva)
        if text[1] <= rva < text[1] + text[2] and rva not in procs and bytes(im.read(BASE + rva, 16)) == b"\xcc" * 16:
            stubs[BASE + rva] = names[0]
    kv = {"version": VERSION, "symbols": syms, "imports": sorted(imports), "stubs": stubs, "types": devcalls.sizes(T)}
    for k, v in kv.items():
        c.execute("insert into kv values(?,?)", (k, json.dumps(v)))
    c.commit()
    c.close()
    os.replace(tmp, DB / (project + ".db"))
    if log:
        print(project, len(procs), "procs", len(syms), "symbols", len(stubs), "undefined functions", len(imports), "undefined imports",
              file=sys.stderr, flush=True)


class Project:
    def __init__(self, name, rec=True):
        self.name, self.rec, self.flags = name, rec, list(FLAGS)
        p = DB / (name + ".db")
        if not p.exists() or p.stat().st_mtime < (BUILD / name / "link" / (name + ".pdb")).stat().st_mtime:
            build(name)
        self.c = sqlite3.connect("file:%s?mode=ro" % p.as_posix(), uri=True, check_same_thread=False)
        if self.kv("version") != VERSION:
            self.c.close()
            build(name)
            self.c = sqlite3.connect("file:%s?mode=ro" % p.as_posix(), uri=True, check_same_thread=False)
        self.sizes = dict(self.c.execute("select addr, size from fn"))
        self.symbols = self.kv("symbols")
        self.imports = self.kv("imports")
        self.iat = (self.imports[0], self.imports[-1] + 8) if self.imports else (0, 0)
        self.stubs = {int(a): n for a, n in self.kv("stubs").items()}
        self.protos, T = {}, self.kv("types")
        for a, n in self.stubs.items():
            if "@std@@" not in n and not n.startswith(("??2@", "??3@", "??_U@", "??_V@", "??_L@", "??_M@")):
                q = prototype(n)
                if q:
                    z = T.get(q["ret"])                     # a class by value comes back through a hidden pointer
                    q["hidden"] = z is not None and (q["cls"] is not None or z not in (1, 2, 4, 8))
                    self.protos[a] = q
        self._im = self._var = None
        self._sk = {}

    def kv(self, k):
        r = self.c.execute("select v from kv where k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else None

    # ---- what the switched places ask for
    def image(self):
        if self._im is None:
            im = _image(self.name)
            for a in self.stubs:
                if a not in self.protos:
                    o = im.off(a - BASE)
                    im.b[o:o + 6] = b"\xff\x25\0\0\0\0"        # jmp qword ptr [slot]: an import jump
            im.b = bytes(im.b)
            self._im = im
        return self._im

    @property
    def handlers(self):
        return {self.symbols[n] - BASE for n in ("__CxxFrameHandler3", "__GSHandlerCheck_EH") if n in self.symbols}

    def size(self, addr):
        return self.sizes.get(int(addr, 16) if isinstance(addr, str) else addr)

    def get(self, addr):
        """debug record in the form of rc/pdbfull.get"""
        try:
            a = addr if isinstance(addr, int) else int(str(addr), 16)
        except ValueError:
            return None
        if not self.rec:
            return None
        if a in self.protos:
            q = self.protos[a]
            return {"name": q["name"], "params": q["params"], "return": q["ret"], "class": q["cls"], "locals": [], "static": q["static"],
                    "nothis": q["static"], "hidden": q["hidden"]}
        if a not in self._sk:
            r = self.c.execute("select sk from fn where addr=?", (a,)).fetchone()
            if len(self._sk) > 4096:
                self._sk.clear()
            self._sk[a] = json.loads(zlib.decompress(r[0])) if r else None
        return self._sk[a]

    def sig(self, a):
        r = self.c.execute("select sig from fn where addr=?", (a,)).fetchone()
        return json.loads(r[0]) if r else None

    def static_member(self, sk):
        if "nothis" in sk:
            return sk["nothis"]
        d = sk.get("dev_rva")
        s = self.sig(BASE + int(d, 16)) if d else None
        return bool(s and s.get("cls") and s.get("static"))

    def callees(self, addr):
        """{callee address: signature} of the direct calls and tail jumps (rc/devcalls.callees)"""
        import rccmp
        out = {}
        if not self.rec:
            return out
        a = int(addr, 16) if isinstance(addr, str) else addr
        for g in rccmp.game(a, self.sizes[a]):
            if g.kind == "ext" and g.target is not None and g.target not in out:
                s = self.sig(g.target)
                if s and s.get("name"):
                    out[g.target] = s
        return out

    def variadic(self):
        if self._var is None:
            import rcsig
            self._var = rcsig.variadic()
            for a, q in self.protos.items():
                if q["params"][-1:] == ["void"]:
                    self._var[a] = len(q["params"]) - 1 + (q["cls"] is not None and not q["static"])
        return self._var


class _Procs:
    """rc/devcalls.procs() of the project: {rva text: signature}"""
    def __init__(self, P):
        self.P = P

    def get(self, k, d=None):
        return (self.P.sig(BASE + int(k, 16)) if self.P.rec else None) or d


_OLD = {}


def use(project, rec=None):
    """put the project in the place of the game (None: the game again) -> the Project"""
    import devcalls
    import pdbfull
    if rec is None:
        rec = os.environ.get("RCEXT_REC", "1") != "0"
    if not _OLD:
        _OLD.update(get=pdbfull.get, sm=pdbfull._static_member, procs=devcalls.procs, callees=devcalls.callees)
    for m, names in (("rcpe", ("_PE", "_CXX")), ("rcdec", ("_VARIADIC",)), ("rclow", ("_IAT",)), ("rccmp", ("_KIT",))):
        for n in names:                                       # what was kept from the image in use before
            if m in sys.modules:
                setattr(sys.modules[m], n, None)
    for m, names in (("rclow", ("_TLS", "FITS")), ("rceh", ("_ROWS", "_CELLS")), ("rcsig", ("_LIVE",)), ("rcbatch", ("_G",)),
                     ("rcdec", ("_KIT_SIZE",)), ("rcobj", ("WHY",))):
        for n in names:
            if m in sys.modules and hasattr(sys.modules[m], n):
                getattr(sys.modules[m], n).clear()
    devcalls._P.pop("z", None)
    if project is None:
        rcpe.EXT = None
        os.environ.pop("RCEXT", None)
        pdbfull.get, pdbfull._static_member, devcalls.procs, devcalls.callees = (_OLD[k] for k in ("get", "sm", "procs", "callees"))
        return None
    P = rcpe.EXT = Project(project, rec)
    os.environ["RCEXT"], os.environ["RCEXT_REC"] = project, "1" if rec else "0"
    pdbfull.get, pdbfull._static_member = P.get, P.static_member
    devcalls.procs, devcalls.callees = (lambda p=_Procs(P): p), P.callees
    devcalls._P["z"] = P.kv("types")
    return P


def current(project=None):
    if project is not None and (rcpe.EXT is None or rcpe.EXT.name != project):
        use(project)
    return rcpe.EXT


def seed_live(L):
    """argument registers of undefined C++ functions, in the form rcsig.live_in keeps them (the game has a body there)"""
    import rcfn
    import rcsig
    for a, q in rcpe.EXT.protos.items():
        ks = [k for k, _t in rcsig.from_pdb({"params": [p for p in q["params"] if p != "void"], "hidden": q["hidden"]}, q["cls"] is not None and not q["static"])]
        L[a] = ({(rcfn.ARG_G if k == "r" else rcfn.ARG_X)[i] for i, k in enumerate(ks[:4])}, max(0, len(ks) - 4), True)


# ---------------------------------------------------------------------------------------------------- the test set
def functions(project, kinds=("own", "lib", "gen")):
    P = current(project)
    return [(a, n, nm) for a, n, nm, k in P.c.execute("select addr, size, name, kind from fn order by addr") if k in kinds]


def info(a):
    a = int(a, 16) if isinstance(a, str) else a
    r = rcpe.EXT.c.execute("select addr, size, name, deco, kind, file, line, obj from fn where addr=?", (a,)).fetchone()
    return dict(zip(("addr", "size", "name", "deco", "kind", "file", "line", "obj"), r)) if r else None


def source(project, address):
    """(file, first line, last line, text) of the definition, from the line table; None when the compiler wrote the function
    itself or the file is not here"""
    current(project)
    x = info(address)
    if not x or not x["file"] or x["kind"] in ("gen", "funclet"):
        return None
    import extbuild as EP
    f = Path(here(x["file"]))
    if not f.exists():
        return None
    end = EP.span_end(str(f), x["line"])
    ls = EP._SRC.get(str(f))
    if end is None or not ls:
        return None
    d = EP.decl_start(ls, x["line"], x["name"])
    if d is None:
        return None
    br, semi = EP.opening(ls, d)
    if br is None or br < x["line"] and br != d or semi:
        return None
    return str(f), d, end, "\n".join(s.rstrip("\r") for s in ls[d - 1:end])


def unit(project, address):
    """(source file, command-line flags) of the object the linker took the function from"""
    current(project)
    import extbuild as EP
    x = info(address)
    t = EP.trees()[project]
    root, want = t["root"], re.split(r"[\\/]", x["obj"])[-1].lower()
    src = next((p for d in t["dirs"] for p in sorted((root / d).rglob("*")) if p.suffix in (".c", ".cpp") and
                EP.obj_path(project, root, p).name.lower() == want), None)
    if src is None:
        return None
    inc = [src.parent] + list(t["inc"])
    for u in t["units"] or ():
        if src.relative_to(root).as_posix().startswith(u + "/"):
            inc += sorted(p for p in (root / u).rglob("*") if p.is_dir() and p.name.lower() == "include" and
                          not EP.bundled(p.relative_to(root) / "x")) + [root / u / "include", root / u / "src"]
    return src, FLAGS + ["/TC" if src.suffix == ".c" else "/TP"] + ["/I" + str(p) for p in inc] + ["/D" + d for d in t["defs"]]


_ANON = re.compile(r"\?A0x[0-9a-f]{8}")


def decorated(project, address):
    """decorated name: the public symbol, for a static function the symbol of the object file with its first line and size"""
    current(project)
    x = info(address)
    if x["deco"]:
        return x["deco"]
    import extbuild as EP
    o = Path(x["obj"])
    if not o.exists():
        o = BUILD / project / re.split(r"[\\/]", x["obj"])[-1]
    c = [n for n, size, _f, line in EP.parse_obj(o.read_bytes()) if line == x["line"] and abs(size - x["size"]) < 16]
    w = re.sub(r"<.*", "", x["name"]).split("::")[-1]
    return next((n for n in c if w in n), c[0] if c else None)


def truths(project, addresses, points=("GlobalOptimize:enter", "GlobalOptimize:leave"), check=True, timeout=900):
    """truth() of many functions, every source file compiled once -> {address: record}"""
    import rcil0
    P = current(project)
    out, files = {}, collections.defaultdict(list)
    for a in addresses:
        a = int(a, 16) if isinstance(a, str) else a
        out[a] = {"name": decorated(project, a), "flags": None, "text": None, "first": None, "opt": None, "rows": None, "err": ""}
        files[info(a)["obj"]].append(a)
    for A in files.values():
        u = unit(project, A[0])
        A = [a for a in A if out[a]["name"]]
        if u is None or not A:
            for a in A:
                out[a]["err"] = "no source file"
            continue
        src, flags = u
        text = '#include "%s"\n' % src.as_posix()
        plain = {_ANON.sub("?A0x", out[a]["name"]): a for a in A}  # the hash of an unnamed namespace depends on the main file
        r = rcil0.capture(text, flags, point=tuple(points), timeout=timeout, only=lambda n: _ANON.sub("?A0x", n) in plain)
        for a in A:
            out[a].update(flags=flags, text=text, src=str(src), err=r["out"][-600:] if r["rc"] else "")
        for (n, pt), F in r["funcs"].items():
            a = plain[_ANON.sub("?A0x", n)]
            out[a]["name"] = n
            out[a][("first", "opt")[points.index(pt)]] = F
        if check and not r["rc"]:
            for a, k in _rows(P, {a: out[a]["name"] for a in A}, src, flags).items():
                out[a]["rows"] = k
    for x in out.values():
        if not x["name"]:
            x["err"] = "no decorated name"
    return out


def truth(project, address, **kw):
    """compile the function's source file as the project does and take the function's instruction lists on the way
    -> {"name", "flags", "text", "src", "first", "opt", "rows", "err"}; text = the file handed to the compiler (one #include);
    rows = differing rows of that compile against the project's image (0: the lists belong to the bytes the reader reads)"""
    a = int(address, 16) if isinstance(address, str) else address
    return truths(project, [a], **kw)[a]


def _rows(P, names, src, flags):
    import rcbatch
    import rccmp
    import rccoff
    rc, msg, obj = rcbatch.compile_file('#include "%s"\n' % src.as_posix(), flags)
    o = rccoff.Obj(obj) if obj is not None else None
    out = {}
    for a, name in names.items():
        O = rcbatch.code(o, name, a) if o else None
        if O is None:
            out[a] = None
            continue
        r = rccmp.compare(rccmp.game(a, P.sizes[a]), O, o)
        bad = 0
        for tag, gs, os_ in r["diff"]:
            S = [q[3].name for x in os_ for q in x.relocs if q[3] is not None]
            if tag == "target" and any(n not in P.symbols for n in S):
                continue                                      # a static object: no public symbol to compare its address with
            bad += max(len(gs), len(os_))
        out[a] = bad
    return out


def truth_cap(addr):
    """rcprint.truth_cap for the current project (list at GlobalOptimize:enter; `ins` = the compiled instructions)"""
    import rcprint
    t = truth(rcpe.EXT.name, addr, points=("GlobalOptimize:enter",), check=False)
    if not t["first"]:
        return None
    fl = t["flags"] + ["/w"]
    ins, err = rcprint.instrs(t["text"], fl, t["name"])
    return {"addr": addr, "flags": fl, "name": t["name"], "F": t["first"], "ins": ins, "text": t["text"], "err": err if ins is None else ""}


def main(argv):
    if argv[:1] == ["build"]:
        for p in argv[1:] or PROJECTS:
            build(p)
        return
    cmd, project = argv[0], argv[1]
    P = use(project)
    if cmd == "list":
        lo, hi = (int(x) for x in argv[2:4]) if len(argv) > 3 else (0, 1 << 30)
        for a, n, nm in functions(project):
            if lo <= n < hi:
                print("0x%x %5d %-8s %s" % (a, n, info(a)["kind"], nm))
        return
    a = int(argv[2], 16)
    if cmd == "show":
        import rccmp
        print(info(a))
        s = source(project, a)
        print("%s %d-%d\n%s" % s if s else "no source text")
        for g in rccmp.game(a, P.sizes[a]):
            print(g)
    elif cmd == "truth":
        import rcil0
        t = truth(project, a)
        print(t["name"], "rows", t["rows"], t["err"])
        F = t[argv[3] if len(argv) > 3 else "first"]
        if F:
            print("\n".join(rcil0.Stmts(F).text()))


if __name__ == "__main__":
    import rcext                                            # one module object for the switch
    rcext.main(sys.argv[1:])
elif os.environ.get("RCEXT") and rcpe.EXT is None:          # a worker process of a program that uses a project
    use(os.environ["RCEXT"])
