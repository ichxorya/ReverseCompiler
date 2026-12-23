"""devcalls: the callees' real signatures, from the 2019 dev build (local/game/pc_dev_2019/Fallout4.exe + Fallout4.pdb,
private, never packaged). Offline and deterministic: no model.

A tier-high open function has the same instructions in the dev build as in 1.10.163 (up to relocations). So its k-th
call / tail jmp in the dev copy goes to the same callee as its k-th call in ours, and the dev PDB names that callee
with its full type: return type, class, parameters. The lifter (c2scope lift2il64) only sees registers; this gives it
the callee's arity, float/integer positions and hidden return pointers (rc/steplift.py uses it).

  python rc/devcalls.py build        index every PDB proc: local/pdbfull/_procs.json {dev rva: signature}
  python rc/devcalls.py show ADDR    one function's calls: our callee -> dev name and signature
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from rcpath import ROOT  # noqa: E402
import pdbfull  # noqa: E402

DEV_EXE = ROOT / "local" / "game" / "pc_dev_2019" / "Fallout4.exe"
OUR_EXE = ROOT / "local" / "game" / "Fallout4_1_10_163.exe"
PROCS = pdbfull.OUT / "_procs.json"
KINDS = pdbfull.OUT / "_callkinds.json"                   # {dev rva: "rrx"}: the lifter's part, small
THIS = pdbfull.OUT / "_hasthis.json"                     # {dev rva: 0|1} for class functions: a `this` or a static member
PTRS = pdbfull.OUT / "_callptrs.json"                     # {dev rva: "pp-"}: which argument registers hold addresses
SIZES = pdbfull.OUT / "_typesizes.json"                   # {type name: bytes} of every class, struct, union and enum
BASE = 0x140000000

_P = {}
_IMG = {}


def _sig(T, typ):
    """A proc's function type -> {"ret", "cls", "params", "retsize", "retudt", "cc"} (type texts as the PDB spells
    them; retudt: the return is a class/struct, retsize its size)."""
    kind, b, o = T.rec(typ) if typ >= 0x1000 else (None, b"", 0)
    if kind == 0x1009:
        rv, cls, this_t, cc, fa, pc, al, adj = struct.unpack_from("<IIIBBHIi", b, o)
    elif kind == 0x1008:
        rv, cc, fa, pc, al = struct.unpack_from("<IBBHI", b, o)
        cls = this_t = 0
    else:
        return None
    rk = T.rec(rv)[0] if rv >= 0x1000 else None
    udt = rk in (0x1504, 0x1505, 0x1506)                     # class, struct, union (an enum returns in eax)
    full = T.full(rv) if udt else rv
    size = T.size(full) if udt else T.size(rv) if rv else 0
    vec = udt and T.decl(rv).replace("const ", "").strip() in ("__m128", "__m128d", "__m128i")
    params = T.args(al)
    if len(params) == 1 and params[0] == 0x0003:               # (void)
        params = []
    return {"ret": T.decl(rv) if rv else "void", "cls": T.decl(cls) if cls else None,
            "static": not this_t, "params": [T.decl(x) for x in params],
            "pkinds": [_kind(T, x) for x in params],
            # MSVC x64: a class comes back through a hidden pointer when the type record says so (bit 0 of the function
            # attributes, "C++ style returned UDT": a member function, or a class with a constructor, destructor, base
            # ..) or when its size is not 1, 2, 4 or 8; a vector register type comes back in xmm0
            "hidden": udt and not vec and (bool(fa & 1) or bool(this_t) or size not in (1, 2, 4, 8)),
            "retx": vec or _kind(T, rv) == "x" if rv else False, "retsize": size}


def _kind(T, ti):
    """'x' for float / double (an xmm register), 'r' for anything else; None for a by-value class over 8 bytes
    (passed by address: still 'r')."""
    t = ti
    while t >= 0x1000:
        k, b, o = T.rec(t)
        if k == 0x1001:                                       # modifier
            t = struct.unpack_from("<I", b, o)[0]
            continue
        break
    if t < 0x1000 and (t & 0xff) in (0x40, 0x41) and not t & 0xf00:   # T_REAL32, T_REAL64
        return "x"
    return "r"


def build():
    msf = pdbfull.MSF(pdbfull.PDB)
    T = pdbfull.Types(msf)
    procs = pdbfull.scan(msf, None)
    out = {}
    for rva, p in procs.items():
        try:
            s = _sig(T, p["type"]) or {}
        except Exception:                                       # noqa: BLE001
            s = {}
        s["name"] = p["name"]
        s["len"] = p["len"]
        out["%x" % rva] = s
    PROCS.write_text(json.dumps(out), encoding="utf-8")
    KINDS.write_text(json.dumps({r: _regs(s) for r, s in out.items() if "pkinds" in s}), encoding="utf-8")
    THIS.write_text(json.dumps({r: 0 if s.get("static") else 1 for r, s in out.items() if s.get("cls")}),
                    encoding="utf-8")
    PTRS.write_text(json.dumps({r: _ptrs(s) for r, s in out.items() if "params" in s and "p" in _ptrs(s)}),
                    encoding="utf-8")
    SIZES.write_text(json.dumps(sizes(T)), encoding="utf-8")
    print("procs", len(out))


def sizes(T):
    out = {}
    for i in range(T.tb, T.te):
        if T.rec(i)[0] in pdbfull.UDT:
            u = T.udt(i)
            if u and not u["prop"] & 0x80 and u["name"] and not u["name"].startswith("<"):
                out.setdefault(u["name"], u["size"])
    return out


BASIC = {"bool": 1, "char": 1, "signed char": 1, "unsigned char": 1, "short": 2, "unsigned short": 2, "wchar_t": 2, "int": 4,
         "long": 4, "unsigned int": 4, "unsigned long": 4, "unsigned": 4, "float": 4, "double": 8, "__int64": 8,
         "unsigned __int64": 8, "long long": 8, "unsigned long long": 8, "HRESULT": 4}


def bare(t):
    t = (t or "").strip()
    while True:
        q = t
        for x in ("const ", "volatile "):
            q = q[len(x):] if q.startswith(x) else q
        for x in (" const", " volatile", " __restrict", "const"):
            q = q[:-len(x)].rstrip() if q.endswith(x) and (x[0] == " " or q[-6:-5] in "*&") else q
        if q == t:
            return t
        t = q


def pointee(t):
    """bytes behind a pointer or reference of this type text: (size, is a class), or None when open (void, characters)"""
    t = bare(t)
    if not t or t[-1] not in "*&":
        return None
    t = bare(t[:-1])
    if not t or t == "void" or t.endswith(")"):
        return None
    if t[-1] in "*&":
        return 8, False
    if t in BASIC:
        return None if t in ("char", "signed char", "unsigned char", "wchar_t") else (BASIC[t], False)
    if "z" not in _P:
        _P["z"] = json.loads(SIZES.read_text(encoding="utf-8")) if SIZES.exists() else {}
    n = _P["z"].get(t)
    return (n, True) if n else None


def pointees(s, this):
    """pointee of every argument register / slot in order: this, the hidden return pointer, the parameters"""
    out = []
    if this:
        out.append(pointee((s.get("cls") or s.get("class") or "void") + " *"))
    if s.get("hidden"):
        out.append((s["retsize"], True) if s.get("retsize") else pointee((s.get("ret") or "void") + " *"))
    return out + [pointee(t) for t in s.get("params") or []]


def _regs(s):
    return "".join(([] if s.get("static") else ["r"]) + (["r"] if s.get("hidden") else []) + list(s["pkinds"]))


def _ptrs(s):
    """Per argument register: 'p' when it holds an address (this, the hidden return pointer, a pointer or reference
    parameter), '-' otherwise."""
    ps = ["p" if ("*" in t or "&" in t) else "-" for t in s["params"]]
    return "".join(([] if s.get("static") else ["p"]) + (["p"] if s.get("hidden") else []) + ps)


def ptrargs(addr):
    """{our callee address: 'p-p...'} for the calls of `addr` (stepper.pointerish: an argument the callee takes as a
    pointer holds an address)."""
    if "q" not in _P:
        _P["q"] = json.loads(PTRS.read_text(encoding="utf-8")) if PTRS.exists() else {}
    Q = _P["q"]
    return {t: Q["%x" % d] for t, d in _pairs(addr) if "%x" % d in Q}


def has_this(dev_rva):
    """True / False for a class function of the dev PDB (from its member-function type: a static member has no
    `this`; pdbfull's "static" means file-local, S_LPROC32), None when unknown."""
    if "t" not in _P:
        _P["t"] = json.loads(THIS.read_text(encoding="utf-8")) if THIS.exists() else {}
    v = _P["t"].get("%x" % (int(dev_rva, 16) if isinstance(dev_rva, str) else dev_rva))
    return None if v is None else bool(v)


def procs():
    if "p" not in _P:
        _P["p"] = json.loads(PROCS.read_text(encoding="utf-8"))
    return _P["p"]


def _image(path):
    if path not in _IMG:
        import pefile
        _IMG[path] = pefile.PE(str(path), fast_load=True)
    return _IMG[path]


def _bytes(path, rva, n):
    pe = _image(path)
    return pe.get_data(rva, n)


def _calls(path, rva, n):
    """[(offset, kind, target rva)] of the direct calls and tail jmps (a jmp out of [rva, rva+n)) in code order."""
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    out = []
    for i in md.disasm(_bytes(path, rva, n), BASE + rva):
        if i.mnemonic in ("call", "jmp") and i.op_str.startswith("0x"):
            t = int(i.op_str, 16) - BASE
            if i.mnemonic == "jmp" and rva <= t < rva + n:
                continue
            out.append((i.address - BASE - rva, i.mnemonic, t))
    return out


def _pairs(addr):
    """[(our callee address, dev callee rva)] in code order, or [] (no dev twin, or the copies differ)."""
    sk = pdbfull.get(addr) or {}
    dev = sk.get("dev_rva")
    if not dev or sk.get("tier") != "high":
        return []
    a = int(addr, 16) if isinstance(addr, str) else addr
    n = sk.get("size") or 0
    if not n:
        return []
    ours = _calls(OUR_EXE, a - BASE, n)
    theirs = _calls(DEV_EXE, int(dev, 16), n)
    if len(ours) != len(theirs) or any(x[1] != y[1] for x, y in zip(ours, theirs)):
        return []
    return [(BASE + x[2], y[2]) for x, y in zip(ours, theirs)]


def callees(addr):
    """{our callee address (int): dev signature dict} for one function with a dev twin (tier high); {} otherwise.
    Pairs the k-th direct call / tail jmp of both copies; gives up when they differ."""
    P = procs()
    out = {}
    for t, d in _pairs(addr):
        s = P.get("%x" % d)
        if s and s.get("name"):
            out[t] = s
    return out


def kinds(addr):
    """{our callee address: ['r' | 'x', ...]}: each callee's argument registers in order (this, the hidden return
    pointer, then the parameters), for the lifter's opts["callsig"]."""
    if "k" not in _P:
        _P["k"] = json.loads(KINDS.read_text(encoding="utf-8"))
    K = _P["k"]
    return {t: list(K["%x" % d]) for t, d in _pairs(addr) if "%x" % d in K}


def main():
    a = sys.argv[1:]
    if a and a[0] == "build":
        build()
    elif len(a) >= 2 and a[0] == "show":
        for t, s in sorted(callees(a[1]).items()):
            print("0x%x" % t, json.dumps(s)[:300])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
