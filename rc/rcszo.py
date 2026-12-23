"""rcszo.py: the way back from SizeOpt 10143160, which runs after the optimizer and makes compares and masks narrower.

A compare of 4 or 8 bytes becomes a compare of 1 byte when both sides have at most 8 significant bits and the relation
is unsigned or an equality, or fewer than 8 and any relation (SzoResizeCmp 10142bc0; what is known to be zero:
SzoInstrHiZero 10143670, SzoLeafHiZero 10142fc0).  Only the compare changes: the mask before it stays an operation of 4 bytes,
except when the constant is a power of two other than the mask (SmdResizeWorthIt 10142330).  A mask written in 1 byte in the
source would have been 1 byte wide in the code, and so would the load it reads."""
import rcvar

AND, OR, SHR = 0x531, 0x532, 0x537


class Rules(rcvar.Rules):
    def one(self, w):
        """the only definition of a variable, or None"""
        D = self.dfn.get(w, ())
        return D[0][2] if len(D) == 1 and w not in self.pweb and D[0][2].d == w else None

    def bitsof(self, n, deep=4):
        """number of low bits that can be other than zero, as the compiler finds it"""
        full = 8 * (n.T[1] or 8)
        if n.T[0] == 5 or deep < 0:
            return full
        if n.op == "c":
            return (n.x & (1 << full) - 1).bit_length()
        if n.op == "r":
            s = self.one(n.x)
            return min(full, self.bitsof(s.e, deep - 1)) if s is not None and s.e is not None and s.e.T[0] != 5 and s.e.T[1] else full
        if n.op == "cv" and n.a[0].T[0] != 5 and n.a[0].T[1]:
            a = n.a[0]
            k = self.bitsof(a, deep)
            if n.T[1] <= a.T[1]:
                return min(full, k)
            return k if n.T[0] == 2 or k < 8 * a.T[1] else full
        if n.op == "b" and n.x == AND:
            return min(self.bitsof(n.a[0], deep), self.bitsof(n.a[1], deep))
        if n.op == "b" and n.x == OR:
            return max(self.bitsof(n.a[0], deep), self.bitsof(n.a[1], deep))
        if n.op == "b" and n.x == SHR and n.a[1].op == "c" and n.a[1].x >= 0:
            k = self.bitsof(n.a[0], deep)
            return max(0, k - n.a[1].x) if k < full or n.T[0] == 2 else full
        return full

    def szo(self):
        """compares of 1 or 2 bytes whose left side is made by an operation of 4 or 8 bytes with a clean upper part"""
        self.szos = 0
        self.unsigned2()
        if not self.on("szo"):
            return
        self.scan()
        for i in self.order:
            for s in self.B[i].S:
                for n in list(s.nodes()):
                    if n.op == "cmp" and n.T[1] in (1, 2) and n.T[0] != 5:
                        self.szocmp(n)

    def szocmp(self, n):
        from rclow import B, C
        a, c = n.a
        w, signed = n.T[1], n.T[0] == 1
        lim = 8 * w - (1 if signed else 0)

        def big(x):
            """the operand as it was before the compare was narrowed"""
            if x.op == "cv" and x.T[0] != 5 and x.a[0].T[0] != 5 and x.a[0].T[1] in (4, 8) and x.T[1] == w:
                return x.a[0]
            return None

        def made(x, deep=3):
            """is it made by an operation (and not only a value read again)?"""
            if x.op == "r":
                s = self.one(x.x)
                return s is not None and deep > 0 and s.e is not None and made(s.e, deep - 1)
            return x.op == "b" and x.x in (AND, OR, SHR)
        A = big(a)
        if A is not None and made(A) and self.bitsof(A) <= lim:
            m = A.T[1]
            if c.op == "c":
                K = c.x & (1 << 8 * w) - 1
                if K.bit_length() > lim:
                    return
                n.a = [A, C(K, m)]
            else:
                D = big(c)
                if D is None or D.T[1] != m or self.bitsof(D) > lim:
                    return
                n.a = [A, D]
            n.T, self.szos = (n.T[0], m), self.szos + 1
            return
        # the mask was narrowed as well: the constant is a power of two and not the mask, the load still has 4 bytes
        if a.op == "b" and a.x == AND and a.T[1] == 1 and w == 1 and a.a[1].op == "c" and c.op == "c" and 0 < c.x and \
                c.x & c.x - 1 == 0 and c.x != a.a[1].x & 255 and a.a[1].x & 255 < 0x80 and a.a[0].op == "cv" and \
                a.a[0].a[0].op == "m" and a.a[0].a[0].T[1] == 4 and a.a[0].a[0].T[0] != 5:
            n.a = [B(AND, a.a[0].a[0], C(a.a[1].x & 255, 4), 4, a.T[0]), C(c.x, 4)]
            n.T, self.szos = (n.T[0], 4), self.szos + 1

    # ---- arguments of 1 and 2 bytes
    def argbytes(self):
        """`movzx edx, bl` in front of a call, ebx being a clean copy of a byte: the parameter has 1 byte.  An int parameter
        gets the 4-byte register itself (`mov edx, ebx`: the extension of a value whose upper part is known to be zero is a
        move, PpZeroExtendPeep), and the extension of a 1-byte operation is done on its operands (`movzx edx, al / and edx`).
        The arguments are moved from the last to the first; a movzx in front of the constant of a LATER argument was computed
        before the moves: a conversion written in the argument"""
        self.argn = 0
        if not self.on("argb"):
            return

        def small(d, n, own=False):
            """is the upper part of the register known to be clear behind this definition, or was it made in n bytes?  A constant
            counts when its register is the next argument: one register for the constant of 4 bytes and the one of 1"""
            if d.st is None or d.st.d is not d or d.loc == "fl":
                return False
            e = d.st.e
            if own and e.op == "c":
                return True
            if e.op == "cv" and e.T[0] == 2 and e.T[1] >= 4:
                return e.a[0].T[0] != 5 and 0 < e.a[0].T[1] <= n
            return d.size <= n and e.op == "b" and e.T[1] == n
        for i in self.order:
            at = {id(s): k for k, s in enumerate(self.B[i].S)}
            for s in self.B[i].S:
                for n in s.nodes():
                    if n.op != "call":
                        continue
                    off = 0 if n.x["t"] is not None else 1
                    last = -1                                  # place of the last constant that the arguments behind this one get
                    place = {}
                    for j in reversed(range(len(n.x["ts"]))):
                        place[j] = last
                        for d in n.a[off + j].d or () if n.a[off + j].op == "r" else ():
                            if d.st is not None and d.st.d is d and d.st.e.op == "c":
                                last = max(last, at.get(id(d.st), -1))
                    for j, ty in enumerate(n.x["ts"]):
                        a = n.a[off + j]
                        if a.op == "r" and a.d and any(d.st is not None and at.get(id(d.st), 1 << 30) < place[j] for d in a.d):
                            continue
                        if a.op != "r" or not a.d or j in (n.x.get("tags") or {}) or ty[0] == 5 or not isinstance(a.x, str) or a.x[:3] == "xmm":
                            continue
                        w = set()
                        for d in a.d:
                            e = d.st.e if d.st is not None and d.st.d is d else None
                            if e is None or e.op != "cv" or e.T[0] != 2 or e.T[1] < 4 or e.a[0].op != "r" or e.a[0].T[1] not in (1, 2) or \
                                    not e.a[0].d or not all(small(q, e.a[0].T[1], any(z.op == "r" and z.x == e.a[0].x for z in n.a)) for q in e.a[0].d):
                                break
                            w.add(e.a[0].T[1])
                        else:
                            if len(w) == 1:
                                m = w.pop()
                                a.T = (a.T[0], m)
                                n.x["ts"][j] = (0, m)
                                self.argn += 1

    # ---- a result of 1 byte
    def retlow(self):
        """on some way the last write to rax in front of a return is a write to al alone (`mov al, 1`, `xor al, al`, `and al, 1`): the
        rest of the register is not part of the result.  LoReturn 1018d940 moves the value into as much of rax as the type has"""
        for b in self.fn.blocks:
            if b.end <= b.start or self.ins[b.end - 1].mn != "ret":
                continue
            todo, seen = [(b, b.end - 1)], set()
            while todo:
                q, e = todo.pop()
                k = next((k for k in range(e - 1, q.start - 1, -1) if "rax" in self.written(self.ins[k]) or self.ins[k].mn == "call"), None)
                if k is None:
                    for i in q.pred:
                        if i not in seen:
                            seen.add(i)
                            todo.append((self.B0[i], self.B0[i].end))
                    continue
                x = self.ins[k]
                if x.mn in ("mov", "xor", "and", "or", "add", "sub") and x.ops[0].k == "r" and x.ops[0].reg == "rax" and x.ops[0].w == 8 and \
                        not x.ops[0].hi:
                    return True
        return False

    # ---- a 2-byte constant stored from a register
    def unsigned2(self):
        """SmdWidenImmediate 10146a90 loads a constant of 2 bytes into 4: 65535 (`mov eax, 0xffff`) and -1 (`or eax, -1`) are the same 2
        bytes in memory, the register shows which of them the source has"""
        self.u2s = 0
        if not self.u2c or not self.on("uword"):
            return
        for i in self.order:
            for s in self.B[i].S:
                if s.kind != "store" or s.k not in self.u2c or s.d.T[1] != 2:
                    continue
                e = s.e
                while e.op == "cv" and e.a[0].op in ("cv", "c"):
                    e = e.a[0]
                if e.op == "c" and 0x8000 <= e.x & 0xffff:
                    e = e.copy()
                    e.T, e.x = (2, 2), e.x & 0xffff
                    s.e, s.d.T = e, (2, 2)
                    self.u2s += 1
