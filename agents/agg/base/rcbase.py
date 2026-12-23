"""rcbase: small helpers shared by the reader's tools.

  target_name(addr, src)   name of the function a source text defines for this address
  fnsize(addr)             size of the function in the checker's index
  true_source(addr)        a known source of the function, or None
  flags_for(addr)          compiler flags of a function: stored (data/flags.json), else measured with its known source, else read from its code
  code_lines(lines)        indices of the statement lines inside function bodies"""
import json
import os
import re

import rcpath

A_FLAGS = rcpath.in_project("data/flags.json")
_FLAGS = {}
_FNSIZE = {}


def A(addr):
    return "0x%x" % int(str(addr), 16)


def base_name(n):
    s, depth, out = n, 0, []
    for ch in s:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif depth == 0:
            out.append(ch)
    parts = "".join(out).split("::")
    return parts[-1].strip()


def fnsize(a):
    if not _FNSIZE:
        with open(rcpath.in_project("local/f4check/function_index.json"), encoding="utf-8") as fh:
            _FNSIZE.update((f["address"].lower(), f["size"]) for f in json.load(fh)["functions"])
    return _FNSIZE.get(A(a))


def _guess_name(addr, src):
    """FUN_<addr> when the source defines it, else the last component of the last column-0 definition (an answer
    that names the target by its real name; as permuter._target_name; review 2026-12-02 section 4)."""
    f = "FUN_%s" % A(addr)[2:]
    if re.search(r"\b%s\s*\(" % f, src):
        return f
    ms = [m for m in re.finditer(r"(?m)^[^\s#/}][^;\n]*?\b([A-Za-z_][\w:~]*)\s*\([^;{]*\)\s*(?:const\s*)?\n?\{", src)
          if not re.match(r"\s*(struct|class|union|namespace|enum|extern|typedef|template)\b", m.group(0))]
    return ms[-1].group(1).split("::")[-1] if ms else f


def target_name(addr, src):
    """FUN_<addr> when the source defines it, else the PDB name's last component when the source defines that (a
    template definition `name<...>(...)` too, which c2hint's pattern misses), else c2hint's guess."""
    f = "FUN_%s" % A(addr)[2:]
    if re.search(r"\b%s\s*\(" % f, src):
        return f
    import pdbfull
    n = base_name((pdbfull.get(A(addr)) or {}).get("name") or "")
    if n == "operator()" or (n or "").startswith("operator"):
        # a call operator (a lambda the draft writes as a named class): its decorated prefix ??R<Class>@@, which
        # listing_proc / func_match find as a substring (2026-12-18: 0x141c83d00 "no listing for operator()")
        m = re.search(r"\b(\w+)::operator\s*\(\s*\)\s*\(", src)
        if m and n == "operator()":
            return "??R%s@@" % m.group(1)
    if n and re.search(r"(?m)^[^;\n]*\b%s\s*(<[^;{()]*>)?\s*\([^;]*$" % re.escape(n), src):
        return n
    return _guess_name(int(A(addr), 16), src)


def true_source(addr):
    import rctruth
    t = [s for k, s in rctruth.truths(addr) if k.startswith("ours:")]
    return t[0] if t else None


def flags_for(addr):
    """the flags under which the known source gives the game's bytes. A first question about a function compiles its source under every flag set
    its code allows (rcbench.guess_sets) and stores the answer; without a known source, or when no set fits, the first allowed set (not stored)."""
    if not _FLAGS and os.path.exists(A_FLAGS):
        with open(A_FLAGS, encoding="utf-8") as fh:
            _FLAGS.update(json.load(fh))
    if addr in _FLAGS:
        return list(_FLAGS[addr])
    import rcbench
    import rccmp
    import rctruth
    G = rccmp.game(int(addr, 16), rctruth.size_of(addr))
    sets = rcbench.guess_sets(addr, G)
    src = true_source(addr)
    for fl in sets if src else ():
        if any(f.startswith("/compiler:") for f in fl):
            continue
        try:
            r = rctruth.build(addr, src, list(fl), G)
        except Exception:                                  # noqa: BLE001  (a source this comparer cannot read)
            continue
        if r.get("ok") and r.get("rows") == 0:
            _FLAGS[addr] = list(fl)
            tmp = "%s.%d" % (A_FLAGS, os.getpid())
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(_FLAGS, fh, indent=0)
            os.replace(tmp, A_FLAGS)
            break
    return list(_FLAGS.get(addr) or sets[0])


def code_lines(L):
    """Indices of statement lines inside function bodies (not struct / class / enum / namespace / initialiser
    blocks): a dead local may be inserted before each of them."""
    out, stack = [], []
    prev = ""
    for i, l in enumerate(L):
        s = l.strip()
        code = bool(stack) and stack[-1]
        if code and s.endswith(";") and l[:1] in (" ", "\t") and not re.match(
                r"(return|case|default|break|continue|goto|else|public|private|protected)\b", s) \
                and prev.endswith((";", "{", "}")) and not s.startswith(("}", "{", "#")):
            out.append(i)
        for ch in s:
            if ch == "{":
                head = (s[:s.index("{")].strip() or prev)
                if code:
                    kind = not re.search(r"=\s*$", head)
                else:
                    kind = bool(re.search(r"\)\s*(const)?\s*(throw\(\))?\s*$", head)) and not re.match(
                        r"(struct|class|union|enum|namespace)\b", head)
                stack.append(kind)
            elif ch == "}" and stack:
                stack.pop()
        if s:
            prev = s
    return out
