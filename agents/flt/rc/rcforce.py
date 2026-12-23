"""rcforce: the real compiler with single decisions turned round, to find out which decision the game's code needs.

A copy of the back end gets a stub in front of every yes / no routine (local/c2decomp, about a thousand: PpSsaCanSwapSrcs,
NColIsLousyCoverage, GoptCanCopyValue ..).  The stub counts the calls inside the function being compiled and can, for one
call, turn the answer round or leave the routine out.  Many copies of one text go into one compiler run, each with another
decision turned round, so one trial costs little more than one small compile.  Nothing is modelled: what comes out is the
code the compiler makes when it decides otherwise at that place.

    record(text, flags)  -> [(routine, call number, answer)] of rt_fn in the order they were made
    sweep(text, flags, va, size)  -> [(rows, routine, call number, mode)] for every decision, rows against the game's code

    rcforce.py record FILE.cpp|TAG ADDR        the decisions, by routine
    rcforce.py sweep TAG ADDR.. [cap=N] [procs=2]      which single turns bring the text closer to the game
    rcforce.py args TAG ADDR ROUTINE N         what the routine looked at in that call

Modes: 0 = run it, answer turned round; 1 = not run, answer 0; 2 = not run, answer 1.
"""
import collections
import ctypes
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import c2asm  # noqa: E402
import rcbatch  # noqa: E402
import rccl  # noqa: E402
import rccmp  # noqa: E402
import rccoff  # noqa: E402

FN = ROOT / "local" / "c2decomp" / "fn"
OUT = ROOT / "local" / "patched" / "force"
MAXF, SLOTS, LOGMAX = 400, 8, 1 << 20
START = "ReadFunction"


# ---- which routines
def predicates():
    """[(va, name, 1 when the answer is a byte)] of the routines whose decompiled text returns 0 and 1"""
    p = OUT / "predicates.json"
    if p.exists():
        return [tuple(x) for x in json.loads(p.read_text())]
    out = []
    for f in sorted(os.listdir(FN)):
        m = re.match(r"([0-9a-f]{8})_(.+)\.c$", f)
        if not m or m.group(2).startswith("FUN_"):
            continue
        t = (FN / f).read_text(encoding="utf-8", errors="replace")
        h = re.search(r"^(\w[\w ]*?)\s*\*?\s*(?:\n)?\s*(__\w+)\s*\n?\s*([\w:<>,\*~ ]+?)\s*\(", t, re.M)
        ty = h.group(1).split()[-1] if h and h.group(1) else ""
        if ty not in ("int", "bool", "uchar", "undefined1", "uint", "byte"):
            continue
        k = collections.Counter()
        for r in re.findall(r"\breturn\b\s*([^;]*);", t):
            r = r.strip().strip("()")
            k["0" if r in ("0", "false", "'\\0'") else "1" if r in ("1", "true", "'\\x01'") else "v"] += 1
        if k["0"] and k["1"] or k["v"] and (k["0"] or k["1"]):
            out.append((int(m.group(1), 16), m.group(2), int(ty in ("bool", "uchar", "undefined1", "byte"))))
    OUT.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out))
    return out


def relocs(b, base):
    """(directory rva, size, raw offset, set of addresses with an absolute address)"""
    e = struct.unpack_from("<I", b, 0x3c)[0]
    rva, sz = struct.unpack_from("<II", b, e + 24 + 96 + 5 * 8)
    o = rccl._va2off(b, base + rva)
    at, p = set(), o
    while p < o + sz:
        page, n = struct.unpack_from("<II", b, p)
        if not n:
            break
        for i in range((n - 8) // 2):
            w = struct.unpack_from("<H", b, p + 8 + 2 * i)[0]
            if w >> 12 == 3:
                at.add(base + page + (w & 0xfff))
        p += n
    return rva, sz, o, at


def heads(P, at):
    """[(va, name, byte, length of the moved head, bytes of stack arguments)] of the routines that can be hooked"""
    md = c2asm.Cs(c2asm.CS_ARCH_X86, c2asm.CS_MODE_32)
    rows, _n = c2asm.names()
    size = {int(r[0], 16): int(r[1]) for r in rows if r[0][:1] == "1"}
    out = []
    for va, name, byte in P:
        n = size.get(va, 0)
        code = c2asm.read(va, n)
        I = list(md.disasm(code, va))
        k, bad = 0, n < 8
        for x in I:
            if k >= 5:
                break
            if x.mnemonic[0] == "j" or x.mnemonic in ("call", "ret") or x.mnemonic.startswith("loop"):
                bad = True
            k += x.size
        if bad or k < 5 or any(va + j in at for j in range(-3, 5)):    # an address under the jump itself
            continue
        if any(x.mnemonic[0] == "j" and re.match(r"0x[0-9a-f]+$", x.op_str) and va < int(x.op_str, 16) < va + k for x in I):
            continue
        r = {int(x.op_str, 16) if x.op_str else 0 for x in I if x.mnemonic == "ret"}
        out.append((va, name, byte, k, r.pop() if len(r) == 1 else -1))
    return out


# ---- the patched back end
class Asm:
    def __init__(self, va):
        self.va, self.b, self.lab, self.fix, self.abs = va, bytearray(), {}, [], []

    def __call__(self, h, *d):
        """bytes in hex, then dwords"""
        self.b += bytes.fromhex(h) + b"".join(struct.pack("<I", x & 0xffffffff) for x in d)

    def label(self, n):
        self.lab[n] = len(self.b)

    def j(self, op, n):
        """near jump / call to a label (op in hex, 4-byte distance)"""
        self.b += bytes.fromhex(op)
        self.fix.append((len(self.b), n))
        self.b += b"\0\0\0\0"

    def a(self, h, addr):
        """instruction with an absolute address at its end"""
        self.b += bytes.fromhex(h)
        self.abs.append(self.va + len(self.b))
        self.b += struct.pack("<I", addr)

    def done(self):
        for o, n in self.fix:
            struct.pack_into("<i", self.b, o, self.lab[n] - o - 4)
        return bytes(self.b)


def patched(slot):
    """(directory, layout) of the patched copy for one worker"""
    d = OUT / ("bin%d" % slot)
    lay = OUT / ("bin%d.json" % slot)
    if d.exists() and lay.exists():
        return d, json.loads(lay.read_text())
    sdir, _env = rccl.stock()
    if d.exists():
        shutil.rmtree(d)
    d.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(sdir, d)
    b = bytearray((d / "c2.dll").read_bytes())
    e = struct.unpack_from("<I", b, 0x3c)[0]
    nsec = struct.unpack_from("<H", b, e + 6)[0]
    opt = struct.unpack_from("<H", b, e + 20)[0]
    base = struct.unpack_from("<I", b, e + 24 + 28)[0]
    salign, falign = struct.unpack_from("<II", b, e + 24 + 32)
    hdr = struct.unpack_from("<I", b, e + 24 + 60)[0]
    st = e + 24 + opt
    if st + (nsec + 1) * 40 > hdr:
        raise SystemExit("no room for another section header")
    end = max(struct.unpack_from("<II", b, st + i * 40 + 8)[1] + max(struct.unpack_from("<I", b, st + i * 40 + 8)[0],
                                                                     struct.unpack_from("<I", b, st + i * 40 + 16)[0])
              for i in range(nsec))
    rva = (end + salign - 1) // salign * salign
    _r, rsz, roff, at = relocs(b, base)
    H = heads(predicates(), at)
    R = len(H)
    names = {n: v for v, n in c2asm.names()[1].items()}
    CNT = 0x840
    BT, ARGB = CNT + 4 * R, CNT + 8 * R
    TAB = CNT + 12 * R
    CODE = TAB + MAXF * SLOTS * 8
    B = base + rva
    A = Asm(B + CODE)
    a = A
    a.label("common")
    a("9c60fc8b742428"); a.a("bf", B)
    a("64a1240000003b4714"); a.j("0f85", "out")           # only the thread that compiles
    a("ff4f1c"); a.j("0f84", "boom")                      # far more calls than the text ever makes: endless loop
    a("8b84b7", CNT); a("ff84b7", CNT)
    a("837f0c00"); a.j("0f85", "record")
    a("8b17c1e2068d9417", TAB)
    a("b9", SLOTS); a("8d6e01")
    a.label("loop")
    a("392a"); a.j("0f85", "next")
    a("8b5a0489de81e6", 0x3fffffff); a("39c6"); a.j("0f84", "hit")
    a.label("next")
    a("83c20849"); a.j("0f85", "loop")
    a.label("out")
    a("619dc20400")
    a.label("record")
    a("bb", 3 << 30); a.j("e9", "mode")
    a.label("hit")
    a("8d75ff")
    a.label("mode")
    a("c1eb1e83fb01"); a.j("0f84", "skip0"); a("83fb02"); a.j("0f84", "skip1")
    a("8b47048b4c242c894cc740c1e31009f3895cc744ff4704")
    a("8d8f"); a.fix.append((len(a.b), "retoff")); a("", 0)
    a("894c242c"); a.j("e9", "out")
    a.label("skip1")
    a("bb", 1); a.j("e9", "sk")
    a.label("skip0")
    a("31db")
    a.label("sk")
    a("895c241c8b8cb7", ARGB); a("8b54242c8d440c2c8910894708619d"); a.a("8b25", B + 8); a("c3")
    a.label("ret")
    a("509c60fc"); a.a("bf", B)
    a("ff4f048b47048b4cc740894c24248b5cc7440fb7f3c1eb108b44241c83bcb7", BT); a("00"); a.j("0f84", "wide")
    a("0fb6c0")
    a.label("wide")
    a("31c983fb03"); a.j("0f84", "rec")
    a("85c00f94c1894c241c"); a.j("e9", "o2")
    a.label("rec")
    a("85c00f95c1c1e11009f18b47103d", LOGMAX); a.j("0f83", "o2")
    a("898c87"); a.fix.append((len(a.b), "log")); a("", 0)
    a("ff4710")
    a.label("o2")
    a("619dc3")
    a.label("boom")
    a("0f0b")
    a.label("handler")                                    # the worker's outermost handler: give the function up
    a("8b442404f7400406000000"); a.j("0f85", "search")
    a("57"); a.a("bf", B)
    a("648b0d240000003b4f14"); a.j("0f85", "search1")
    a("837f1800"); a.j("0f84", "search1")
    a("8b4c24108b47248981c40000008b47288981b40000008b472c8981a40000008b47308981a00000008b473489819c000000")
    a("8d87"); a.fix.append((len(a.b), "recoff")); a("", 0)
    a("8981b800000033c05fc3")
    a.label("search1")
    a("5f")
    a.label("search")
    a("33c040c3")
    a.label("recover")                                    # ReadFunction returns 0: no code for this function
    a("57"); a.a("bf", B)
    a("8b473864a300000000c7471800000000c7470400000000ff473c5f33c0fcc3")
    a.label("fstart")
    a("9c60fc"); a.a("bf", B)
    a("ff07c74710", 0); a("c74704", 0); a("64a124000000894714")
    a("8b4720"); a("89471c")                              # calls left
    a("8d442428894724896f28895f2c897730"); a("8b0424894734")
    a("64a100000000894738")
    a("8d8f"); a.fix.append((len(a.b), "handoff")); a("", 0)
    a("894804c7471801000000")
    a("8dbf", CNT); a("b9", R); a("31c0f3ab619dc3")
    def head(va, k):
        """the moved instructions with their addresses, then back into the routine"""
        a.abs.extend(a.va + len(a.b) + j for j in range(k) if va + j in at)
        a.b += c2asm.read(va, k)
        a("e9", va + k - (B + CODE + len(a.b) + 5))
    jumps = []
    for i, (va, _n, _b, k, _s) in enumerate(H):
        jumps.append((va, k, B + CODE + len(a.b)))
        a("68", i); a.j("e8", "common")
        head(va, k)
    sva = names[START]
    code = c2asm.read(sva, 32)
    k = 0
    for x in c2asm.Cs(c2asm.CS_ARCH_X86, c2asm.CS_MODE_32).disasm(code, sva):
        if k >= 5:
            break
        k += x.size
    if any(sva + j in at for j in range(-3, 5)):
        raise SystemExit("the start routine cannot be hooked")
    jumps.append((sva, k, B + CODE + len(a.b)))
    a.j("e8", "fstart")
    head(sva, k)
    raw = CODE + len(a.b)
    LOG = (raw + 0xfff) // 0x1000 * 0x1000
    OFF = {"retoff": "ret", "handoff": "handler", "recoff": "recover"}
    fix, a.fix = [f for f in a.fix if f[1] in OFF or f[1] == "log"], [f for f in a.fix if f[1] not in OFF and f[1] != "log"]
    body = bytearray(a.done())
    for o, n in fix:
        struct.pack_into("<I", body, o, CODE + a.lab[OFF[n]] if n in OFF else LOG)
    sec = bytearray(CODE) + body
    for i, (_va, _n, byte, _k, s) in enumerate(H):
        struct.pack_into("<I", sec, BT + 4 * i, byte)
        struct.pack_into("<I", sec, ARGB + 4 * i, max(s, 0))
    # relocation directory: the old one with the new places behind it, in a section of its own
    old = bytes(b[roff:roff + rsz])
    new = b""
    pages = collections.defaultdict(list)
    for x in a.abs:
        pages[(x - base) & ~0xfff].append((x - base) & 0xfff)
    for pg in sorted(pages):
        w = [0x3000 | o for o in sorted(pages[pg])]
        if len(w) & 1:
            w.append(0)
        new += struct.pack("<II", pg, 8 + 2 * len(w)) + b"".join(struct.pack("<H", x) for x in w)
    rrva = rva + (LOG + 4 * LOGMAX + salign - 1) // salign * salign
    # an old relocation inside a moved head changes only filler bytes behind the jump
    o = rccl._va2off(b, 0x100f2d30)                       # FinalizeWorkerThreadCount: always one worker
    assert b[o:o + 2] == b"\x74\x38"
    b[o] = 0xeb
    o = rccl._va2off(b, names["fatal_helper"])            # an internal error of the compiler: an exception instead
    b[o:o + 2] = b"\x0f\x0b"
    struct.pack_into("<II", b, e + 24 + 96 + 10 * 8, 0, 0)     # no load configuration: any handler is allowed
    for va, k, to in jumps:
        o = rccl._va2off(b, va)
        b[o:o + k] = b"\xe9" + struct.pack("<i", to - va - 5) + b"\xcc" * (k - 5)
    while len(b) % falign:
        b.append(0)
    raw1 = len(b)
    b += sec
    while len(b) % falign:
        b.append(0)
    raw2 = len(b)
    b += old + new
    while len(b) % falign:
        b.append(0)
    struct.pack_into("<8sIIIIIIHHI", b, st + nsec * 40, b".frc", LOG + 4 * LOGMAX, rva, raw2 - raw1, raw1, 0, 0, 0, 0,
                     0xe0000060)
    if st + (nsec + 2) * 40 > hdr:
        raise SystemExit("no room for the relocation section header")
    struct.pack_into("<8sIIIIIIHHI", b, st + (nsec + 1) * 40, b".frl", len(old + new), rrva, len(b) - raw2, raw2, 0, 0, 0, 0,
                     0x42000040)
    struct.pack_into("<H", b, e + 6, nsec + 2)
    struct.pack_into("<II", b, e + 24 + 96 + 5 * 8, rrva, len(old + new))
    struct.pack_into("<I", b, e + 24 + 56, rrva + (len(old + new) + salign - 1) // salign * salign)      # SizeOfImage
    (d / "c2.dll").write_bytes(bytes(b))
    L = {"names": [h[1] for h in H], "args": [h[4] for h in H], "va": [h[0] for h in H], "tab": raw1 + TAB, "rec": raw1 + 0xc,
         "B": B, "cnt": CNT, "log": LOG, "R": R}
    lay.write_text(json.dumps(L))
    return d, L


# ---- runs
def inside(pid, L):
    """number of the function a running compiler is at"""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x410, False, pid)
    if not h:
        return None
    try:
        M = (ctypes.c_void_p * 200)()
        got = ctypes.c_uint32()
        if not k.K32EnumProcessModulesEx(ctypes.c_void_p(h), M, ctypes.sizeof(M), ctypes.byref(got), 3):
            return None
        for m in M[:got.value // ctypes.sizeof(ctypes.c_void_p)]:
            nm = ctypes.create_unicode_buffer(300)
            k.K32GetModuleBaseNameW(ctypes.c_void_p(h), ctypes.c_void_p(m), nm, 300)
            if nm.value.lower() == "c2.dll":
                v, n = ctypes.c_uint32(), ctypes.c_size_t()
                if k.ReadProcessMemory(ctypes.c_void_p(h), ctypes.c_void_p(L["B"] - 0x10000000 + m), ctypes.byref(v), 4, ctypes.byref(n)):
                    return v.value
        return None
    finally:
        k.CloseHandle(ctypes.c_void_p(h))


def compile_in(d, text, flags, timeout=30, L=None):
    _s, env = rccl.stock()
    env = dict(env)
    env["PATH"] = str(d) + os.pathsep + env.get("PATH", "")
    with tempfile.TemporaryDirectory(prefix="rcforce-", ignore_cleanup_errors=True) as t:
        t = Path(t)
        (t / "c.cpp").write_text(text, encoding="utf-8", newline="\n")
        args = [str(d / "cl.exe"), "/nologo", "/c", "/w"] + [f for f in flags if f != "/w"] + \
               ["/I" + str(i) for i in rccl.INC] + ["/Fo" + str(t / "c.obj"), str(t / "c.cpp")]
        p = subprocess.Popen(args, env=env, cwd=str(t), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT)
        try:
            out = p.communicate(timeout=timeout)[0]
        except subprocess.TimeoutExpired:
            f = inside(p.pid, L) if L else None
            p.kill()
            p.communicate()
            return "timeout", f
        o = t / "c.obj"
        return out.decode("utf-8", "replace"), o.read_bytes() if o.exists() and not p.returncode else None


def copies(text, n):
    h, b = rcbatch.parts(text)
    head = []
    for ln in h:
        if ln not in head:
            head.append(ln)
    b = rcbatch._EXT.sub(lambda m: "extern " if ";" in b[m.end():].split("\n", 1)[0] else "", b)
    return "\n".join(head) + "\n" + "".join("namespace N%d_ {\n%s\n}\n" % (i, b) for i in range(n))


def free(d):
    """end compilers of this copy that a killed run has left behind (only programs in this directory)"""
    cmd = "Get-CimInstance Win32_Process -Filter \"name='cl.exe'\" | Where-Object { $_.ExecutablePath -like '%s*' } | " \
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force; $_.ProcessId }" % str(d).replace("/", "\\")
    subprocess.run(["powershell", "-NoProfile", "-Command", cmd], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    time.sleep(0.5)


def write(d, L, table, rec=0, left=0x7fffffff):
    """table: {number of the function in the run: [(routine index, call number, mode)]}"""
    t = bytearray(MAXF * SLOTS * 8)
    for f, X in table.items():
        for i, (r, n, m) in enumerate(X[:SLOTS]):
            struct.pack_into("<II", t, (f * SLOTS + i) * 8, r + 1, n | m << 30)
    try:
        f = open(d / "c2.dll", "r+b")
    except PermissionError:
        free(d)
        f = open(d / "c2.dll", "r+b")
    with f:
        f.seek(L["rec"])
        f.write(struct.pack("<I", rec))
        f.seek(L["rec"] + 0x14)
        f.write(struct.pack("<I", left))
        f.seek(L["tab"])
        f.write(t)


def record(text, flags, n=1, slot=0, log=True):
    """({number: function name}, {number: [(routine index, answer)]}) of a run with n copies of the text"""
    import rctrace
    d, L = patched(slot)
    write(d, L, {}, int(log))
    t = rctrace.Tracer()
    keep = rccl.bin_dir
    _s, env = rccl.stock()
    env = dict(env)
    env["PATH"] = str(d) + os.pathsep + env.get("PATH", "")
    names, logs = {}, {}
    st = {"n": 0}

    def grab(t):
        if not st["n"] or not log:
            return
        B = L["B"] + t.delta
        k = t.u32(B + 0x10)
        m = t.mem(B + L["log"], 4 * k) if k else b""
        logs[st["n"]] = [(x & 0xffff, x >> 16 & 1) for x in struct.unpack("<%dI" % k, m)]

    def enter(t, c):
        grab(t)
        st["n"] += 1
        names[st["n"]] = t.cstr(t.u32(c.ecx + 4), 400)
    t.on(START, enter=enter)
    t.on("DoMultithreadedCompilation", leave=lambda t, c, s: grab(t))
    rccl.bin_dir = lambda patch=None, extra=None: (d, env)
    try:
        r = t.run(copies(text, n) if n else text, list(flags), want_obj=True)
    finally:
        rccl.bin_dir = keep
        write(d, L, {}, 0)
    return names, logs, L, r


def copy_of(name):
    m = re.search(r"@N(\d+)_@@", name if isinstance(name, str) else name.decode("latin-1"))
    return int(m.group(1)) if m and "rt_fn" in str(name).split("@", 1)[0] else None


def trials(text, flags, va, size, T, slot=0, left=0x7fffffff, per=60, secs=None, stat=None):
    """rows of the text against the game's code for every trial (a list of (routine index, call number, mode));
    None = the compiler gave the function up"""
    d, L = patched(slot)
    G = rcbatch.game(va, size)
    out = [None] * len(T)
    st = stat if stat is not None else {}
    todo = [list(range(i, min(i + per, len(T)))) for i in range(0, len(T), per)]
    order = {}
    while todo:
        X = todo.pop()
        n = len(X)
        src = copies(text, n)
        if n not in order:                                # number of the copy compiled as the k-th function
            nm, _log, _L, _r = record(text, flags, n, slot, False)
            order[n] = {copy_of(v): k for k, v in nm.items() if copy_of(v) is not None}
        if secs is None:                                  # time without any turned decision
            write(d, L, {}, 0)
            t0 = time.time()
            compile_in(d, src, flags, 60)
            secs = 2 + 6 * (time.time() - t0)
            st["base_s"] = round(time.time() - t0, 2)
        write(d, L, {order[n][i]: T[x] for i, x in enumerate(X)}, 0, left)
        t0 = time.time()
        msg, obj = compile_in(d, src, flags, secs, L)
        st["runs"] = st.get("runs", 0) + 1
        st["sec"] = st.get("sec", 0) + time.time() - t0
        if msg == "timeout":
            st["loops"] = st.get("loops", 0) + 1
            at = [i for i in range(n) if order[n][i] == obj]
            if at:                                        # that one never ends; the others once more
                X = X[:at[0]] + X[at[0] + 1:]
                if X:
                    todo.append(X)
                continue
            obj = None
        if obj is None:
            st["bad"] = st.get("bad", 0) + 1
            if n > 1:
                todo += [X[:n // 2], X[n // 2:]]
            continue
        O = rccoff.Obj(obj)
        nm = {copy_of(s.name): s.name for s in O.syms.values() if s.sec > 0 and copy_of(s.name or "") is not None
              and "$" not in s.name}
        for i, x in enumerate(X):
            if i in nm:
                try:
                    out[x] = rccmp.compare(G, rcbatch.code(O, nm[i], va), O)["rows"]
                except Exception as e:                    # code that cannot be decoded
                    st["code"] = str(e)
    return out


def sweep(text, flags, va, size, cap=6, slot=0, stat=None, only=None):
    """[(rows, routine, call number, answer, mode)] with fewer rows than the text itself, best first; and the base"""
    names, log, L, r = record(text, flags, 1, slot)
    k = next(k for k, v in names.items() if copy_of(v) == 0)
    seen, D = collections.Counter(), collections.defaultdict(list)
    for x, ans in log[k]:
        seen[x] += 1
        D[x].append((seen[x], ans))
    T = [()]
    for x, V in D.items():
        if only and L["names"][x] not in only:
            continue
        if len(V) > cap:                                  # both answers, spread over the function
            A = [[v for v in V if v[1] == a] for a in (0, 1)]
            V = []
            for i, a in enumerate(A):
                m = max(cap // 2, cap - len(A[1 - i]))
                V += a if len(a) <= m else [a[j * (len(a) - 1) // max(m - 1, 1)] for j in range(m)]
        T += [((x, n, 0),) for n, _a in V]
    res = trials(text, flags, va, size, T, slot, 20 * len(log[k]) + 10000, stat=stat)
    ans = {(x, n): a for x, V in D.items() for n, a in V}
    base = res[0]
    out = [(q, L["names"][t[0][0]], t[0][1], ans[t[0][0], t[0][1]], t[0][2]) for t, q in zip(T[1:], res[1:])
           if q is not None and base is not None and q < base]
    if stat is not None:
        stat.update(base=base, decisions=len(log[k]), trials=len(T) - 1, crash=sum(q is None for q in res[1:]),
                    same=sum(q == base for q in res[1:]))
    return sorted(out), base


def stored(tags, addr):
    """the best stored text of the reader: (text, flags, size)"""
    best = None
    for t in tags.split(","):
        p = ROOT / "runs" / "low" / (t + ".jsonl")
        if not p.exists():
            p = ROOT / "runs" / (t + ".jsonl")
        for l in open(p, encoding="utf-8"):
            if addr not in l:
                continue
            r = json.loads(l)
            n = r.get("rows", r.get("best_rows"))
            if r["addr"] == addr and r.get("text") and n is not None and (best is None or n < best[0]):
                f = r.get("flags")
                best = (n, r["text"], f.split() if isinstance(f, str) else f, r.get("size"))
    return best


def one(a):
    addr, tags, cap, slot = a
    b = stored(tags, addr)
    if not b:
        return {"addr": addr, "err": "no text"}
    import rcread
    import rctruth
    size = b[3] or rctruth.size_of(addr)
    flags = list(b[2] or rcread.L0_flags(addr)[0])
    st = {}
    t0 = time.time()
    try:
        out, base = sweep(b[1], flags, int(addr, 16), size, cap, slot, st)
    except Exception as e:
        import traceback
        return {"addr": addr, "err": repr(e) + traceback.format_exc()[-500:]}
    return dict(st, addr=addr, size=size, stored=b[0], out=out, wall=round(time.time() - t0, 1))


def main(argv):
    if argv[0] == "build":
        d, L = patched(int(argv[1]) if len(argv) > 1 else 0)
        print("hooked", L["R"], "of", len(predicates()), "routines in", d)
        return 0
    if argv[0] == "record":
        text = Path(argv[1]).read_text(encoding="utf-8")
        t0 = time.time()
        names, log, L, r = record(text, ["/O2", "/GS-", "/MD", "/EHsc", "/GR"], int(argv[2]) if len(argv) > 2 else 1)
        print("rc", r["rc"], r["out"][-200:], "%.1f s" % (time.time() - t0))
        for k in sorted(log):
            c = collections.Counter(L["names"][x] for x, _a in log[k])
            print("function", k, names[k], "decisions", len(log[k]), "routines", len(c), c.most_common(12))
        return 0
    if argv[0] == "sweep":
        kv = dict(x.split("=", 1) for x in argv if "=" in x)
        A = [x for x in argv[2:] if "=" not in x]
        out = kv.get("out")
        f = open(OUT / (out + ".jsonl"), "a", encoding="utf-8") if out else None
        n = int(kv.get("procs", 1))
        W = [(a, argv[1], int(kv.get("cap", 6)), i % n) for i, a in enumerate(A)]
        if n == 1:
            it = map(one, W)
        else:
            from concurrent.futures import ProcessPoolExecutor
            it = (r for ex in [[ProcessPoolExecutor(1) for _ in range(n)]] for r in
                  (f2.result() for f2 in [ex[w[3]].submit(one, w) for w in W]))
        for r in it:
            if f:
                f.write(json.dumps(r) + "\n")
                f.flush()
            if r.get("err"):
                print(r["addr"], r["err"][:600], flush=True)
                continue
            print(r["addr"], r["size"], "stored", r["stored"], "base", r["base"], "decisions", r["decisions"], "trials",
                  r["trials"], "crash", r["crash"], "same", r["same"], "runs", r.get("runs"), "bad", r.get("bad", 0), "loops",
                  r.get("loops", 0),
                  "wall", r["wall"], flush=True)
            for x in r["out"][:int(kv.get("n", 8))]:
                print("    rows %d  %s call %d said %d" % tuple(x[:4]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
