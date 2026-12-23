# c2.dll 17.00.61030 (x86-hosted, amd64 target): verified pass order and back-end decisions

Everything here was read from the decompiled functions in `local/c2decomp/fn` (reader: `python rc/c2read.py NAME
[--calls]`) and, where marked [M], measured on the real compiler with one pass switched off (`rc/rccl.py`,
a byte patch of a copy of c2.dll; nothing is modelled). No third-party tool was used.

Sections 33, 38 to 42 and 50 to 54 came from agents that each had an area. A script they call `run/X.py` is `scripts/X.py` or `archive/agents/NAME/X.py`; their probe files
(`probe/`, `probes/`, `p/`, `pr/`) are in `archive/agents/NAME/probes/`, those of flt and agg in `agents/flt/run/p/` and `agents/agg/probe/`.

## 1. Per-function pass order (driver functions, in call order)

`dop2` 100fb730 -> `DoMultithreadedCompilation` -> per function: `ReadFunction` (reader + optimizer),
`WorkerThreadMain` -> `ProcessFunction` 10095cf0 (code generation), `EmitFunction` 10093810 (the rest).

1. `ReadFunction`: `dop2_GetInitialTuples`, `dop2_InitialOptsAndSetup` 100961b0, `dop2_PreLowerGlobalOpts` 1004ef00
   (calls `GlobalOptimize` 1009c270: the machine-independent optimizer).
2. `ProcessFunction` -> `dop2_Codegen` 100971a0: `MscConvertVolatileOps`, `InlCollectInfo`, `FgReturnValueMerge`,
   `VECT_CgTranslateToMachineDependent`, `MscTrackParameterAndFunctionUsage`, `MscSetDeadParamMap`,
   `MscPreLowerPeeps`, `FgInsertPragmas`, **`Lower`**, `MscVolatileCleanup`, **`LoProcessFormalParams`**.
3. `EmitFunction`:
   - `dop2_PostLowerPreRegAllocGlobalOpts` 10081d70: **`Peeps`**, `FgBuildFlowGraph`, `FgLoopRecog`,
     `MscRemoveAcyclicScopeEntryKills`.
   - `dop2_GlobalRegAlloc` 1016a620: (`FgEarlyTailDup`), **`Globregs`**, **`NColor`** (`_UseNewColor` set; `Color`
     is the old allocator, `LinScanRegAlloc` only without optimization).
   - `dop2_CodegenUpdate` 10092120: `StkSetStackAlignment`, `MdmSetFramePointerRegs`, `MdmInitParamShadowUsage`,
     **`StackPack::StkStackAlloc`**, `MdmCalculateFrameInfo`, **`MdmInsertEntryExit`** (prologue / epilogue).
   - `dop2_PostCodegenFlowOpts` 10091c10: `FgSimpleBranchPredict`, `FgDoLateFlowOpts(f,0)`.
   - `dop2_CodegenFinish` 10091c90: **`LoFinalLower`** 100b00b0 (final peepholes: xor reg,reg; add/sub -> inc/dec;
     lea -> mov; and 0 -> xor; sign-bit tests; test -> bt; call+ret -> jmp), `FgThreadDFOAndFreeDeadCode`,
     **`LateGlobalOptimize`** 1007bac0 (`LgoTrackZero`, `SsaOptimize`, `LgoOptimizeBackward`, `SsaPeeps`,
     `LgoDeadCode`), `MdmEarlyExits`, `MdmAvoidRetypeFaults`.
   - `dop2_FinalFlowOpts` 100486d0: `FgDoLateFlowOpts(f,2)`, `FgCodeMotion`*, `MdmOptimizeProlog`,
     `FgCoalesceLabels`*, `FgRemoveAllDeadCodeAfterBranchOrReturn`. (*) skipped when `func+0xe4 & 0x4a00000`.
   - `dop2_PreEncode` 10092050: `MscClean`, **`Schedule`** 100bf7e0 (gate below), `LoFinalRunAtEnd`.
   - `dop2_EncodeAndRelated` 1011b150: EH region work, `FgLowerSwitches`, `MdmEnsureNotIllegalEnd`, **`EncEmitFunc`**.

So the instruction scheduler is the last pass that reorders code; register allocation is before it; the late SSA
optimizer and the final peepholes run on register-allocated machine code.

## 2. The scheduler

- Gate (`dop2_PreEncode`): `Schedule` runs only when optimizing, and `(func+0xe4 & 0x4000000) == 0`, and the module
  flag `0x4000000` is clear, and **`(func+0xe4 & 0xa00000) == 0`**: a function with exception-handling state is
  never scheduled. [M] The 0x141d24ad0 draft compiled with /EHsc: identical output with `Schedule` switched off;
  without EH: 727 of 1,477 instructions change position. In the game image the test is: no C++ EH handler in the
  function's unwind record (`rc/rcpe.py has_cxx_eh`). Open list 2026-12-21: 134 functions (923 KB) scheduled,
  81 (8 KB) with C++ EH not scheduled.
- Unit: a schedule block (`SchBlockTail` 10188910): tuples up to and including a BRANCH (kind 0x11), SWITCH (0x13)
  or LABEL (0x1a), before an EXIT (0x18) or a PRAGMA with opcode 0x597, cut after 0x50 tuples, and at serializing
  opcodes (`SchmdTupEndsSchBlock`: cli, lock-prefixed forms, fxsave, hlt, lfence, mfence, pause, prefetch, rdtsc,
  sfence, ud2, ...). Calls do not end a block (they are control points of the dependency graph). A block is scheduled
  when it has at least 2 instruction tuples (`SchNeedSchedule`).
- Per block: `DagBuildGraph` 5.8 KB (dependencies with latencies), `SchComputeStaticPriority` 100e65c0 (height =
  longest latency path to the block end; priority = weighted sum by a shift table at TLS+0x1140c of: critical-path
  flag, height, successor count, two more flags), `SchSchedGraph` 100e5440 (cycle loop).
- Selection (`SchSelectInstrs` 100e5600): the ready list is kept sorted by priority (node+0x30) descending, **ties
  by the original position (node+0x3a) ascending** (`SchAddToReadyList` 100e5ea0). Per cycle up to W instructions
  (W = TLS+0x11c3c from the machine table) are taken in list order, each needing a free functional unit
  (callback TLS+0x11c44 = `SchmdGetK8FuncUnit` for every target but Atom) and its earliest start time (node+0x34)
  reached. Successors get earliest = max(old, edge latency + unit delay + cycle). Dynamic priority
  (`SchmdComputeDynamicPriority` 100e5be0) adds one heuristic bit for a pair of ready instructions of the same
  decoder class. So the emitted order carries the original order only through ties.
- Machine model: `SchmdInitialize` 10191ec0: index 1 (Atom tables, `OpSchedInfoAtom`, `SchAtomGetFuncUnit`) when
  module flag byte 0x398 & 0x40, else index 0 (`OpSchedInfoK8`, `SchmdGetK8FuncUnit`). [M] /favor:AMD64 and
  /favor:INTEL64 give the blend order on the test function; /favor:ATOM differs.
- **Line numbers are rewritten after scheduling** (`Schedule`, the loop after `SchSchedGraph`): within a block and
  the same inline frame, a tuple whose line is lower than its predecessor's takes the predecessor's line (the first
  tuple takes the next non-zero line when lower than the tuple before the block; hidden lines 0xfeefee excepted).
  So in scheduled blocks the line table is a running maximum: an instruction's PDB line is an upper bound of its
  source line, and a source line can own no instruction at all. [M] listing of a 2-statement block: lines 4 and 5
  announced together, every instruction under 5.

## 3. Tuple kinds (byte at tuple+0xc, from the `Tuple::Make*` constructors)

Leaves: 1 REG, 2 SYM, 3 DATAADDR, 4 CODEADDR / LABELREF, 5 EA, 6 INDIR, 7 INTCONST, 8 FLOATCONST, 0xa REGSET,
0xb SYMSET. Instructions: 0xc INSTR, 0xe CALL, 0xf RETURN, 0x10 QUESTION, 0x11 BRANCH, 0x12 INTRINSIC, 0x13 SWITCH,
0x14 EXCEPT, 0x15 TUPLIST, 0x16 PRAGMA, 0x17 ENTRY, 0x18 EXIT, 0x19 BLOCK, 0x1a LABEL, 0x1b SPLIT, 0x1d CASELIST,
0x1f DOLOOP. Tuple fields used above: +4 next, +8 opcode, +0xc kind, +0xd bit0 = instruction, +0x18 previous,
+0x20 line (ushort, relative to the function's base line).

## 4. Pass switches on the real compiler (`rc/rccl.py`)

| key | patch | effect |
|---|---|---|
| nosched | `Schedule` 100bf7e0: first byte -> C3 | emitted order = order after register allocation and late opts |
| nolgo | `LateGlobalOptimize` 1007bac0 -> `ret 8` | no late SSA optimizer |
| nopeeps | `Peeps` 100805c0 -> `ret` | no post-lowering peepholes |
| nocodemotion | `FgCodeMotion` 10048d90 -> `ret` | |
| nolabels | `FgCoalesceLabels` 100b2c30 -> `ret` | |
| noprolog | `MdmOptimizeProlog` 100487a0 -> `ret` | |
| nofoldcheap | `NColFoldTooCheap` 10066040 -> `ret` | register allocator without its cheap-fold step |
| nosubsume | `NColSubsumption` 1009ab40 -> `ret` | register allocator without subsumption (copy merging) |

[M] Footprint of each pass on one function (the 0x141d24ad0 draft built without EH, 1,870 instructions; rows that
change when the pass is switched off): Schedule 984 (same instructions, other order), NColSubsumption 1,740 (+167
instructions), Peeps 510 (+41), NColFoldTooCheap 340, LateGlobalOptimize 151 (-28), MdmOptimizeProlog 24,
FgCodeMotion 0, FgCoalesceLabels 0. Every switched build compiles and links its listing normally.

## 5. Debug records the game PDB has per function (checked on 0x141d24ad0, raw record kinds)

S_GPROC32, S_FRAMEPROC, S_UDT, S_REGREL32 (parameters' home slots and stack-resident locals), S_END. No S_REGISTER,
no S_LOCAL / S_DEFRANGE, no S_BLOCK32, no inline sites for that function: register variables leave no record.

## 6. Register allocation (NColor 10066390), read 2026-12-21

Call order: `NColBlockInfo`, `NColCanon`, `NColMdPerFuncInit`, `NColInitializeSyms`, `NColDoLiveness`,
`NColBuildInfo`, `NColSubsumption`, `NColFoldTooCheap`, `NColBuildSpillAvoid`, **`NColPrioritizeCandidates`**, then
`NColProcessCandidate` for each lifetime in that order, `NColPostspill`, `NColInsertPhysregSpills`,
`NColRewriteCandidate` for each, `NColSinkStores`, `NColAdjustTransferSpills`, `NColRemovePlaceholders`,
`NColDetectDuplicateSpills`.

**Processing order** (`NColPrioritizeCandidates` 10184d70, `NColSortAndOrderLists` 10185200, comparator
`NColColPriorityCompare` 1018e350): every lifetime goes into one of six classes, the classes are processed in this
order, inside a class by priority descending, ties by lifetime index ascending (the address of the 0x5c-byte record:
creation order):
 0. float / vector (type class outside 1..4), lifetime inside one block
 1. float / vector, lifetime over several blocks
 2. integer, one block
 3. integer, several blocks
 4. integer, one block, whose only definition uses constants only (`NColUsesOnlyConsts`)
 5. integer, several blocks, constant definition
**Priority** (lifetime+0x48): one block: `K - length` in tuple numbers (the shorter lifetime first). Several blocks:
sum over the blocks of its ranges of `(C - cost[b]) * appearances_in_b * 8` for a block with appearances and
`-cost[b]` for a block without, each shifted left by `2 * loop depth of b` when loop information exists. `C` =
TLS+0xf698 value + 4, `cost[b]` = TLS+0xf69c[b]. `NColMdAdjustPriority` 10185150: in a function with loops the
class-3 lifetime whose priority exceeds 16 x the highest class-2 priority is moved to the front of class 2.
**Register order** for an 8-byte integer lifetime (`NColMdGetPrefRegOrder` 1009e500, tables 10002704 / 1000553c,
register ids 1 rax 2 rcx 3 rdx 4 rbx 5 rsp 6 rbp 7 rsi 8 rdi 9..16 r8..r15):
 1. rax, rcx, rdx, and any of rbx, rdi, rsi, rbp whose per-function state flag 0x10 is set (already in use)
 2. r8, r9, r10, r11
 3. rbx, rdi, rsi, rbp not yet in use (in that order: rdi before rsi)
 4. r14, r15, r12, r13 (in that order)
 5. last: the registers on the symbol's list at sym+0x44 (set by `NColMdAddToPreferences` 10069010 for a symbol that
    is the base or the index of an address in opcodes 0x114 / 0x13b: three preset lists, base-only, index-only,
    both; an encoding penalty list, not a wish list)
Float / vector lifetimes take fixed tables (`NColMdGetRegOrder` 1009e410): xmm0..xmm15 in order for every size.
A window of at most 15 tuples around the end of a lifetime that has a partner (lifetime+0x38) is registered as a
register preference range (`NColAddRegPrefRange` 101850c0): the "parameter / copy window".
`NColDeterminePhysregAvail` 10069570 is read (choice, below; what it says backwards: section 33). Not read yet: `NColProcessCandidate`,
`NColBestCoverage` (splitting), `RegAttrib` bit 0 and the state flag 0x10 (taken as callee-saved and
already-used from the table shapes; to be confirmed by measurement).

### 6.1 The probes, explained by the allocator's own records (rc/rcncol.py, 2026-12-22)
The four probes of 2026-12-21 looked unexplained only because I had guessed the instruction order. Read out of the
running compiler (own tracer, rc/rctrace.py), probe 1 `ext(a); return a->a + b->b + c->c;` is, at NColor entry:
`c <- r8; b <- rdx; a <- rcx` (parameters are copied in REVERSE order), `rcx <- a; call; t <- [b+4]; t += [c+8];
t += [a]; eax <- t` (GlobalOptimize reassociated the sum to b, c, a: see section 7). Processing order and choices:
| # | lifetime | range | priority | offered first | taken |
|---|---|---|---|---|---|
| 0 | t (sum) | 11..15 | 15 | rax (partner) | eax |
| 1 | b | 6..11 | 14 | rdx (partner, not free over the call) | rbx |
| 2 | c | 5..12 | 12 | r8 | rdi |
| 3 | a | 7..14 | 12 | rcx | rsi |
All as section 6 says: one-block priority = (tuple count 19) - (end - start); tie c / a by lifetime index; first
callee-saved in order rbx, rdi, rsi. Loop probe (runs/probes/p5.cpp) likewise: the class-3 lifetime moved to the
front is `idx` (796 > 16 x 36), then first (36), t153 (36), walk (796), total (619), count (252); t153 skips rax
because rax lies in `total`'s preference window before the return, and takes ecx.

Exact rules confirmed or corrected by reading + trace:
- **Lifetime index** (the tie-break) = order of FIRST APPEARANCE in the tuple list at NColor entry, destinations of a
  tuple before its sources (`NColInitializeSyms` 1017a350: one counter for operands without a preset register, a
  second counter for preset ones). Declaration order plays no part in the allocator itself.
- **Tuple numbers** count every tuple of the list, labels / block / pragma markers included (`NColDoLiveness`).
- `NColMdAdjustPriority`: threshold = 16 x the highest class-2 priority (at least 16); the class-3 lifetime with the
  strictly highest priority above it moves to the front of class 2; the list is walked in reverse creation order,
  so of two equal maxima the LATER-created one moves. Not done when the function flag func+0xe4 & 0x80 is set.
- Not optimising for speed (thread data +0xdcf4 == 0): no classes, no priorities: lifetimes are processed by index
  DESCENDING (`NColPrioritizeCandidates` first branch). To be checked: which switches / pragmas clear +0xdcf4.
- Preference window of a lifetime with a partner register: 15 tuples from the copy at the start of a range, or 15
  tuples before the copy at its end (lifetime+0x54 = the copy's tuple number). These are tuple NUMBERS: labels, markers and the two
  placeholder tuples (op 0x577) a struct copy leaves behind count.
- **Choice** (`NColProcessCandidateRegion` 10068680, `NColDeterminePhysregAvail` 10069570):
  1. offered first: the registers found by `NColIdentifyExtraPhysAvail` (first region of a lifetime only), then
     the partner list of `NColDeterminePhysregUseable`; a register of the symbol's penalty set (sym+0x44) is
     tried only in a second walk. The first one free over every range of the region is taken.
  2. then the fixed order of section 6. A register is "free" if its availability regions cover all ranges; at a
     range start that coincides with the register being released by the same tuple, and at a range end that
     coincides with the register being defined by the same tuple, sharing is allowed unless the lifetime is
     itself a source (start) / a destination (end) of that tuple.
  3. a free register that lies in ANOTHER lifetime's preference window overlapping this region's first range is
     set aside (taken only if nothing else is free).
  4. a callee-saved register (RegAttrib bit 0) ends the walk at once; a caller-saved one is taken at once only if
     it has been free for at least 1 tuple (3 for non-integer classes) before the region starts, otherwise it is
     remembered (longest gap wins) and the walk goes on; the remembered one beats a callee-saved one.
  5. nothing free over the whole region: `NColBestCoverage` (partial cover, the rest becomes a new region), or
     folding / memory replacement / `NColTryToImproveAllocation` / `NColMakePhysregAvail` (not read yet).

## 7. Pass boundaries seen from inside (rc/rcil.py, 2026-12-22)
`rcil.py FILE.cpp` prints the function's tuple list at GlobalOptimize enter / leave, Lower enter / leave, Peeps
leave, NColor enter / leave, Schedule enter / leave, EncEmitFunc enter. Tuple and operand layout: the module
docstring (read from Tuple::CmpLeafs, CmpMemRefFields, FindSrcSym, FindDstSym). Probe 1:
- as read from the front end: `arg <- a; call ext; t65 <- a+0; t66 <- b+4; t67 <- [t65] + [t66]; t68 <- c+8;
  t69 <- t67 + [t68]; return t69`: source order, one tuple per operator.
- after GlobalOptimize: `t70 <- [b+4]; t72 <- t70 + [c+8]; t69 <- t72 + [a]`: the sum was reassociated and its
  operands SORTED (b, c, a). The sort key is the next thing to read (GlobalOptimize's reassociation).
- Lower folds address temps into memory operands and makes two-address forms; Peeps removes the copies;
  LoProcessFormalParams adds `c <- r8; b <- rdx; a <- rcx` (reverse order) before NColor.
- variable names survive to the allocator (symbol +4 -> front-end record -> +4 name, e.g. `walk$1`).

## 8. Operand order of sums and products (GlobalOptimize, `Factoring` / `FactCanonSort` 100ac2c0), read 2026-12-22

Read from the decompile, then confirmed on the running compiler (scratch hooks on `FactCanonSort` enter / leave,
probes runs/probes/f1.cpp, f2.cpp). Source operand order of an associative-commutative chain is ERASED: the
optimizer keeps one node per chain (`a + b + c + 5` = one node, opcode 0x52c add, 0x52e mul; the same code handles
0x531 0x532 0x533 0x53f 0x540) and sorts its operand list.

- **Sort**: a merge sort of the operand list by a 32-bit key stored at operand+0x18, DESCENDING, stable (equal keys
  keep source order). Nested chains are sorted first (recursion), then the node's own key is computed.
- **Key of a leaf**
  - variable (operand kinds 1, 2) whose symbol has no definition tree: `0x10000 | h`, `h = hash(symbol number)`;
    for symbol numbers below 2048 `h = number * 32`, above it wraps:
    `h = (((x << 5) >> 16) ^ ((x & 0x7ff) << 5)) & 0xffff` with `x = (number >> 16) ^ (number & 0xffff)`.
  - temp whose symbol points at its definition tree (sym+0x18): the key of that tree if the tree's byte +0x24 is 2,
    else 0 (seen: the result temp of a call has key 0 and sorts LAST).
  - integer / float constant (kinds 7, 8): the hash of its value only (bit 16 clear): constants sort after every
    variable. Small integers hash to themselves.
  - memory operand (kinds 5, 6) with a plain base symbol and displacement 0: `0x10000 | ((opcode - 0x4f6) +
    fold16(displacement) + 256 * hash(base))`, e.g. `[a]` with a = symbol 3: 0x16008.
  - memory operand whose address is an expression (`[b + 4]`): the key of the address node `b + 4` (below).
- **Key of a node** (an expression operand): `rank << 24 | count << 16 | hash16`. `count` = 1 + sum of the operands'
  counts (leaf count 0... as stored in byte +0x1a), `rank` starts with the first operand's rank and per further
  operand r: `rank < r -> r + 1`, `rank == r -> rank + 1`; +7 for node kind 0xe, +5 for kind 0x12.
  `hash16 = (opcode - 0x4f6) + sum(key16(operand i) << (i mod 8))` over the operands in SORTED order.
  Example `b + 4` (b = symbol 2): 0x40 + (4 << 1) + 0x36 = 0x7e -> key 0x0102007e; `c + 8` (c = 1): 0x01020066.
- So inside one chain: deeper sub-expressions first, then (same rank / count) by hash; among plain variables the
  HIGHER symbol number first; `[p + d]` operands by `32 * number(p) + 2 * d`; `[p]` (offset 0) after all displaced
  ones; constants last. Lowering emits the chain left to right (`t = op1; t += op2; ...`), so the instruction order
  of a chain in the game's code IS this sorted order.
- Probe 1 `a->a + b->b + c->c` (a = 3, b = 2, c = 1): keys 0x0102007e (`[b+4]`), 0x01020066 (`[c+8]`), 0x16008
  (`[a]`) -> order b, c, a: exactly the code the compiler emits. `w + z + y + x` and `x + y + z + w` give the same
  node (x 0x10080, y 0x10060, z 0x10040, w 0x10020).

**Symbol numbers** (sym+0x20; per function, measured with a hook at GlobalOptimize entry):
- parameters in REVERSE order: the last parameter is 1.
- then the function's own locals in order of FIRST REFERENCE in the body, not of declaration: `int c, b, a; a = ..;
  b = ..; c = ..;` numbers a, b, c exactly like `int a = ..; int b = ..; int c = ..;`. A declaration without an
  initializer does not take a number; nested scopes do not matter.
- then the symbols of inlined callees, appended per expansion in the callee's own order (its parameters reversed,
  then its locals): caller q 1, p 2, a 3, b 4, c 5, inlinee (t, s, m) -> 6, 7, 8.
- compiler temps start at 64 in small functions (t64, t65, ...). What happens above 63 user symbols: not measured.

**Inverse.** A chain in the game's code with operands in the order A, B says key(A) >= key(B). For plain locals:
A was first referenced AFTER B (or is an inlinee's symbol and B the caller's). For fields `p->x + q->y`:
`32 * n(p) + 2 * x >= 32 * n(q) + 2 * y`. Swapping the operands in the source text can never change such an
order; only the order of first references (declarations WITH initializers, statement order, which callee is
inlined first) can. Not read yet: the two-operand canonicalisation outside chains (`GoptCanonicalize` 10110030,
`OptTdCanonTree` 1004c1f0) and compare operand order.

### 8.1 Commutative opcodes and the commutative peephole (read 2026-12-22)

- `Tuple::IsOpcodeCommutative` 100a2a90: exactly 0x52c, 0x52e, 0x531..0x533, 0x53f, 0x540: the same set
  `FactCanonSort` sorts. Every other operator (0x52d subtract, 0x53d compare, 0x552 select, ...) keeps its operands
  in source order and only gets a key.
- Dead locals take numbers too: `int d0 = 0, d1 = 0, d2 = 0;` as the first statement shifts every later local by 3
  (probe f4.cpp: a 2 -> 5, b 3 -> 6) and leaves the code unchanged. In a large function the temps and the
  inlinees' symbols follow the function's own locals, so K such pads shift all of them by K.
- `PpCommutativePeep` 10199810 (Peeps, on lowered tuples; called for a commutative two-operand tuple T whose two
  sources are different register symbols S1, S2). Let P be the tuple before T. If P is a copy (or has opcode
  0x155 / 0x15a) that defines S1 from X, and X is NOT a register leaf (a memory operand) or
  `PpIsStoreDstSameAsSrc2(T)` holds, and (S1 is used once, or T also writes S1), then the two are rewritten:
  `S1 = X; S1 = S1 op S2`  ->  `S1 = S2; S1 = S1 op X`. So a commutative op whose FIRST operand was just loaded
  from memory is turned into register copy + op with the memory operand; which operand ends up as the memory
  operand of `add / and / andps ...` is this rule on top of the chain order of section 8.
- Key model check (rc/rcchain.py check): on probe f1.cpp all 80 operand keys, 40 of 40 node keys and 28 of
  28 chain orders recomputed by the model equal the compiler's. Rank rule as implemented: first operand's rank;
  a later operand with a higher rank r gives r + 1, an equal one gives rank + 1 (not yet seen: the r + 1 case).

### 6.2 (old) probe table
 (real compiler, /O2, `int f(S* a, S* b, S* c)` with a call, 2026-12-21)
| source | callee-saved registers |
|---|---|
| `ext(a); return a->a + b->b + c->c;` | b rbx, c rdi, a rsi |
| `ext(a); return a->a + b->b + b->c + c->c + c->d + c->a;` | b rbx, a rdi, c rsi |
| `ext(c); return c->a + b->b + b->c + a->c + a->d + a->a;` | b rbx, a rdi, c rsi |
| locals `x = a->n; y = x->n; z = y->n; ext(a); return x->a + y->b + z->c;` | z rbx, y rdi, x rsi |
The middle parameter takes rbx in all three, whatever the use counts: the class / priority order of section 6 alone
does not give this. `NColProcessCandidate`, `NColDeterminePhysregAvail` and the split of a parameter that is also
the call argument are the next functions to read before any register rule is used as an inverse.

### 8.2 The two operand sorts and which one decides (read from disassembly, measured 2026-12-22)
- Expression optimizer: `OptLeftWeightTree` (100abf60) walks a tree bottom-up. For the commutative operations (0x52c, 0x52e, 0x531, 0x532, 0x533, 0x53f, 0x540 and commutative intrinsics) it sorts the operand list with the generic merge sort (1016ede0, comparator `OptCmpHashVal` 100aabb0), descending by key, and stores the sorted head into the node at 100ac148 (node in edi, head in eax). Each operand's key was stored by the parent's loop (100ac000) before the sort; the node's own key is computed after the sort from the operand keys in list order.
- Factoring: `FactCanonSort` (100ac2c0) carries its own bottom-up merge sort; single exit at 100ac61f (node in ebx, head in eax), then the node key at +0x18. Operand lists are singly linked through +4.
- Known-answer measurement (MovieImpl::Advance without its 1,025 unused locals, 69 rows): the six lists the model predicts, forced in the expression optimizer's sort alone -> 0 rows; forced in the factoring sort alone -> 69 rows. The emitted operand order is the order left by the LAST expression-optimizer sort of that structure.
- A forced order holds only when the keys stay with the positions; otherwise the node's hash changes and the parent list turns on its own.
- Inverse: rc/rcflip.py (oracle) + rc/rcplace.py (unused-local placements; 96,256 settings = 1,737 distinct outcomes for Advance; 69 -> 0 rows in 81 s).

## 9. Frame slots of locals (`StackPack`), read 2026-12-22, confirmed live with rc/rcstack.py
Runs in `EmitFunction` after Peeps / Globregs / NColor and before the late flow passes, final lowering and the
scheduler. Entry `StackPack::StkStackAlloc(func)`:
- `NeedFreshStack()` (thread data +0xdcdc non-zero: unoptimized code or a GS-buffer mode) -> `StkBuildFreshStack`:
  no packing, automatics allocated one by one.
- otherwise `StackPacking(func)`: `Init`, `CollectStackElements`, `EnumerateStackElements`, `ColoringStackLocals`
  (`ComputeLocalLiveness` + `ComputeLiveOnDef`; skipped when this+0x14 is set), `ColorStackElements`.

**Element list** (`CollectStackElements`, `FindStackElementInTuple`, `AddStackElement`): parameters first (operands
of the first kind-0x17 tuple); then every block in list order, every instruction tuple (flag bit 0; group tuples
kind 0x15 / opcode 0x555 through their sub-list; opcode 0x577 skipped), source operands before destination
operands: every symbol operand (kinds 2/3) of class 3 (temp), 4 (automatic) or 5 (parameter) and every memory
operand (kinds 5/6) whose base symbol is of those classes counts ONE reference of that symbol. The list
(this+0x1c, linked through sym+0x34 / +0x38) is kept sorted by SIZE ascending. A new element goes behind all
elements of its size with count 1. Each further reference adds 1 and moves the element in front of the elements of
the same size whose count is STRICTLY smaller. So inside one size: count descending, ties in the order in which
the counts were reached. `EnumerateStackElements` numbers the list (sym+0x40).

**Colours** (`ColorStackElements`):
1. each parameter gets its own colour with its fixed home offset;
2. the other elements in list order: an element flagged sym+10 & 4 interferes with everything; an element may join
   a parameter's home slot (only when func+0x9c is set and thread data +0x116b8 is clear; size and alignment must
   fit; no interference); else `colorElemental`: walk the local colours from the LAST created backwards and join
   the first one with `size <= 2 * colour size`, packing on and no lifetime overlap (colour count += element
   count; colour size grows to the element's size); else a new colour at the end (size, alignment by type, count);
3. the total adds every colour's size ROUNDED UP TO 16 (a colour that grows adds round16(new size) - its old size).
   Total <= 0x80 and no GS-buffer mode: NO sort. Otherwise `QSortColors(first local colour, last, 1)`;
4. space is handed out in the resulting colour order by `allotemp(size, align)`: sequential from the lowest
   offset, the size rounded up to the alignment, the offset aligned; every member of a colour gets the colour's
   offset. The whole local area is then a multiple of 16 bytes.

**The sort** (`QSortColors(lo, hi, dir)`): the compiler's own quicksort, NOT stable: pivot = the middle element,
swapped to `lo`; an element goes to the left part when (same GS level and pivot density < its density) or (GS
levels differ and the direction rule says so); pivot swapped into place; left part by recursion, right part by
loop. **density = count * 1000 / size (integer division), sorted descending.**

Consequences for the inverse:
- the frame order of locals (above 128 bytes of locals) is decided by reference density, not by declaration order;
- equal densities are ordered by the quicksort's mechanics on the pre-sort array, whose order is the colour
  creation order = element list order (size ascending, count descending, order in which counts were reached);
- the counts are the operand references in the instruction stream AT FRAME TIME (references removed later by the
  late flow passes still count; references folded away before do not);
- a requirement "local A below local B" read off the game's displacements is therefore a requirement on counts
  and on first-reach order, which source edits change (one more / one fewer reference, another statement order).
Not read yet: `ComputeLocalLiveness`, `ComputeLiveOnDef`, `align_base`, `StkAllocateTemp`,
`MdmCalculateFrameInfo` (locals-area offset -> rbp / rsp displacement), `EhFuncletStackAlloc`.
Measured on 0x140c63ac0's draft: 43 elements, 42 colours, 6 parameter slots, sorted range [6, 41]; model = compiler
for the list order and the colour order after the sort.

### 9.1 The layout inverted: which cells of the frame are one object (`rc/rcframe.py`, 2026-12-23)
The bytes show cells (offset, width, references, address taken); the source needs objects. The layout rule cuts the
choice down: without a sort the sizes rise with the offset, with a sort the densities fall; an object ends where the
next one begins (less that one's alignment), so a hole belongs to the object below it.
- `lay(objects)` is the forward rule; it reproduces the compiler's offsets for 67 of 67 functions without shared
  cells. The reference counts read from the final code equal the compiler's counts in 70 of 101 functions, elsewhere
  they differ by one or two (later passes add or remove references). So inside one size the count order only weighs;
  sizes and clear density differences decide.
- `fit(area, cells)` lists every partition the rule allows (dynamic programming over the cells; per object a size and
  the smallest alignment that puts it where it is), cheapest first. The cost is how often, on the true sources of 70
  functions, a cell begins an object of its own: a cell whose address is taken in 88 of 120 cases; a cell that is only
  read or only written in 4 of 258; a cell that is read and written in 3 of 43 behind an object with an address, in 23
  of 25 behind a plain variable.
- What stays open after that: a big object whose inner parts have their address taken (0x14068f1b0), the end of an
  object whose tail nobody touches, and which of two equal neighbours are one array.

### 6.3 Priority formula of the allocator (`NColPrioritizeCandidates`, `NColBuildInfo`), read 2026-12-22, confirmed exact

Confirmed with `rc/rcncol.py` (`prio_model`): 217 of 217 lifetimes on two versions of one 3.9 KB function.

- **Pressure of a block** (per-thread array, one int per block): the number of distinct candidate lifetimes that are
  live anywhere in the block (live at the block end, plus every one that becomes live while the block is walked
  backwards). **C** = the highest pressure of any block + 4.
- **One-block lifetime** (first and last appearance in the same block): priority = K - (end - start), K = the number
  of tuples of the function (second argument of the prioritiser).
- **Multi-block lifetime:** walk every range of the lifetime, and inside a range every block from the block of the
  range start to the block of the range end. A block with n appearances of the lifetime adds
  `(C - pressure) * n * 8`; a block without appearance subtracts `pressure`. When the function has loops, each term
  is shifted left by twice the loop depth of the block. The appearance list is consumed in order across the ranges.
- **Class:** float / vector one-block 0, multi-block 1; integer one-block 2, multi-block 3; an integer lifetime whose
  only definition is a constant 4 (one block) / 5. Lifetimes are taken class by class, inside a class by priority
  descending, ties by lifetime index ascending. A target hook (`NColMdAdjustPriority`) runs afterwards.

What moves a priority, read off the formula (the inverse):
- one more block with an appearance: + (C - pressure) * 8 << 2*depth (768 at depth 1 with C 48, pressure 24);
- an appearance inside a loop is worth 4x per loop level; a spanned loop block without appearance costs 4x too;
- every block the lifetime merely crosses costs its pressure, so starting a lifetime later / ending it earlier
  raises the priority;
- blocks merged AFTER allocation (late tail merge) count separately at allocation time.

## 10. A stored value carried past a loop (SSA partial availability), measured 2026-12-22, partly read

Shape in machine code: a field is stored (say 0) before a loop, a callee may change it inside the loop, the field is
read after the loop. The compiler can keep the stored value in a register for the path that skips the loop and
reload only on the path through the loop (the zero-trip jump lands after the reload).

Measured on small probes (`runs/probes/pre`, flags `/O2 /GF /MD /GS- /fp:fast /GR`):
- it happens only when NO call lies between the store and the loop in IL order (plain stores then loop; calls made
  as constructor arguments before all the stores; calls made by earlier member initialisers before the store);
- any call after the store (virtual or not, result stored into the object or not), the loop inside an inlined
  template helper, the field in a base class, an inner scope: all give one plain reload at the join;
- an explicit local assigned after a guarded do-while always gives the skipped reload.

Read so far: `SsaPotentialPRE`, `SsaPartiallyAvailable`, `SsaGoptPartial` (they clear the SSA definition links of
uses that are only partially available so a later pass rebuilds them), and the call kill `SsaOptKillWithCall` (a
call walks the set of symbols it may write and marks each one's reaching value as killed). Not read: where the
copy to the register is created and the condition that decides between "forward" and "reload at the join".

## 11. Late saves of callee-saved registers ("shrink wrapping", `MscShrinkWrap`), read 2026-12-22, recorded live with rc/rcwrap.py

Where it runs: frame layout (`MdmCalculateFrameInfo`) calls it, after `NColor`, before the late flow optimisations
(tail merging comes AFTER it, so two copies of a tail that end up as one in the final code are still two blocks here).

Gate (`MdmCanShrinkWrap`): optimise for speed and a handful of function flags are clear. CORRECTED 2026-12-23: loops are NOT
needed (copy exi, probes c1..c4; our compiles of 0x1412bc9c0 and 0x1400ebb00).

Steps (per function, repeated until nothing changes; 13 rounds on CreatePath):
1. Candidates = callee-saved registers the allocator marked used (general and xmm6..xmm15).
2. Flow graph, dominators, loop graph and post-dominators are rebuilt.
3. Needs (`MscSWGatherLiveness`): a block needs a register when one of its instructions names it. The need is then
   copied to the block's immediate dominator, and on up the dominator chain, for as long as the USING block
   post-dominates that ancestor. It stops at the first ancestor the using block does not post-dominate. Blocks of
   one loop share their needs.
4. Region of a register = blocks that come after some needing block AND before some needing block
   (`MscSWReachOut` over predecessors, `MscSWReachIn` over successors, both iterated to a fixed point, then ANDed).
5. Save points (`MscSWSaveRestoreLoc`): a region block none of whose predecessors is in the region gets the save at
   its top; otherwise the save goes on the edges coming from predecessors outside the region. Restores mirror this
   on successors.
6. Several save points for one register are replaced by ONE (`MscExpandSaveLoc`): the nearest block that dominates
   all of them and does not yet carry the register. Step 3 is NOT repeated for the new block, so this block is
   where the save stays.
7. A register whose save points cannot all reach the exit falls back to the prologue
   (`MscSaveLocationsDontReachExit`).

Inverse use (from the game's bytes): the block that holds `movaps [rsp+N], xmmK` / `mov [rsp+N], rK` is either
(a) the highest dominator D of a using block U with U post-dominating D (one using block, or one that
post-dominates the others' common entry), or (b) the nearest common dominator of several using blocks none of
which post-dominates it. Case (b) with two copies of the same tail = the source repeated the expression in two
arms (an early `return f(x)` inside a helper is the usual cause); case (a) = one copy at the join.

Measured on CombatBehaviorMaintainOptimalRange::CreatePath (0x14118cd50): draft has the abs-mask register xmm14 named
in two arm blocks (B32, B35) -> save at their common dominator B28. The game saves it one level higher, at B23, next
to xmm12 / xmm13 (whose using block B28 post-dominates B23). That is case (a): ONE using block at the join.

Not read: `MscExpandRestoreLoc`, `MscSWPrepRestoreAirlocks`, `MscSWRestoreAtEndOfBlock`, the unwind records.

## 12. Register or memory operand for a constant ("fold" decision of the allocator), read 2026-12-22, recorded live with rc/rcfold.py

Constants and globals that `Globregs` turned into register candidates (`name$1`) get a load placed directly before a
use in every block where the value is not already available. The allocator then decides per candidate, and once more
per callee-saved register.

Per candidate (`NColProcessCandidate` -> `NColProcessCandidateRegion`), only when optimising for speed:
- More than one load (definition) -> the candidate is never folded (measured: `NColCanRecalc` answers 0); it keeps
  its register. Net benefit is recorded as "cannot fold".
- One load: every use is asked whether it could take the constant as a memory operand instead
  (`NColMdNoFoldBenefit`; 1 for an `andps reg, const`). If every use can:
  benefit = sum over uses of (use benefit << 2 x loop depth of the use);
  cost    = (cost of the load << 2 x loop depth of the load) x number of loads; the load costs 1 in a function
  with loops (`MdmDefCost`; loop-free functions use other numbers).
  cost < benefit -> the candidate keeps its register and records net = benefit - cost; otherwise the load is deleted
  and every use reads memory (`NColFoldAwayRegion`).

Per callee-saved register, after all candidates (`NColPostspill`, `NColSpillAllocatedReg`,
`NColUpdatePhysregAvail`, `NColAddComponentUses`; corrected 2026-12-22 after recording the pass with rcfold.py):
1. A total is kept per callee-saved register. Every assignment of a region to the register adds the region's net; a
   region whose net is "cannot fold" (everything that is not a foldable candidate: every ordinary variable) sets the
   total to "cannot fold" for good. Nothing subtracts. Registers named in the code start as "cannot fold".
2. After all candidates: total 0 or "cannot fold" -> nothing happens. Otherwise the threshold is 3 in a function with
   loops, 10 (general) / 12 (xmm) in a loop-free one; a total below it starts an ATTEMPT to give the register up.
3. The attempt walks the lifetimes in index order (= order of first definition) and stops for good
   - at the first lifetime that is an input of a value the allocator recomputes at its uses instead of keeping it
     (for example `lea rcx,[rbx+0x18]` redone before each call), whatever register that lifetime is in;
   - at the first use of a region in this register that cannot take the constant as its own memory operand, or
     when the load has a register source and cannot be redone.
   Every region in the register that passes is folded away (the constant becomes a memory operand).
So "one load, two uses" is dropped only if (a) nothing but foldable candidates ever sat in the register, (b) no
lifetime defined earlier is an input of a recomputed value, (c) every use can fold. The earlier text here
("net below 3 -> given up") was step 2 alone.
Proof on a solved function: 0x141d05bf0 keeps a sign mask in xmm13 with one load and two flat uses: total 1, attempt
made, the walk stops at lifetime #1 (an input of a recomputed address).
Corpus (`rc/rcconst.py scan`): 1,622 game functions keep a read-only constant in a callee-saved xmm register
that holds nothing else; 73 with one load and 1-3 uses outside loops.

Measured on CreatePath: draft (abs mask loaded twice, in two arms) -> "cannot fold", xmm14 kept. Same source with one
`fabsf` at the join -> one load, two uses, net 1 -> xmm14 given up, both `andps` read memory, 52 differing rows.
The game keeps xmm14 with one load and two uses in the final code AND saves it at the join's dominator, so at
allocation time its candidate had either four or more uses (two merged away later), a use inside a loop, or a second
load. Open at the time of writing.

Before the allocator, `NColHandleWorthlessCandidates` (called from `Globregs`) drops a `name$1` candidate whose
weighted use count does not pay for its loads and stores (weight = 1 << loop depth, cap 32).
`NColFoldTooCheap` only handles values computed from registers, not constant loads.

Not read: `NColMdNoFoldBenefit` return values in full, `NColCanRecalc`. Load placement of `Globregs`: read in part
(checkpoint UPDATE 10: `Enterloads`, `AvoidAirlocks`, `GetEnterInsertPoint`).
**12.9 When a value is computed again at its uses (`NColCanRecalc` 1009ae10, read).** Not when it has several definitions that
are not all the same instruction with a constant or address operand; a second destination; a side effect; a source that is a
physical register; a source variable whose lifetime was joined with this value; a source variable that changes inside the
value's life (`NColCandModifiedInLife`); more than one memory or symbol operand, or one `MscAvoidGlobalRefetching` forbids.

## 13. Symbol numbers: what the operand-order hash is computed from (read and measured 2026-12-22)

The key that sorts the operands of a commutative node (section 8) ends in a 16-bit hash of the operands' symbol
NUMBERS. So two sources with the same code can differ in operand order only through numbering. The numbering is
deterministic and replayable (`rc/rcalloc.py` records it, `rc/rcpool.py` replays it exactly).

**Pools.** A number is a slot in a pool of 32. One counter per function hands out pools; a class list takes the next
pool when it has no free slot. Four pools exist at the start. Lists: class 3 (expression temporaries; freed numbers
are reused through a free list), classes 4 and 5 together (locals, parameters, the optimizer's variable-like
temporaries), class 7 (globals), class 15 (hash variables). The variable hash of a non-register symbol is
((number & 0x7ff) << 5) ^ (number >> 11): the slot inside a 2,048 block decides, the block index only toggles low
bits. Key sums wrap at 65,536.

**Who makes class-4 numbers** (Advance, 2,302): user variables and inlined locals / parameters (1,744), field parts
of structs (432, below), initial ones (126).

**Class 15 = one per NEW entry of the global optimizer's expression hash table** (an assignment that finds no
entry, and the table build's own entries). Advance: 4,186. The pool that a class-4 temporary of GlobalOptimize gets
after its list's pool is full therefore depends on how many distinct hashed expressions exist at that moment.

**Field parts of a copied struct.** When local copy propagation replaces a use of a dummy copy of a struct symbol,
the use becomes a retyped part of the source symbol (owner, offset, type): a new class-4 symbol per field. A field
at a non-zero offset takes two numbers (an untyped part, then the typed one), offset 0 takes one. They are made in
the order the copy's statements run, so for a copy helper that assigns fields one by one: in the order of its
statements. Measured on Advance (`runs/pool/equivs.py`): helper order 0,4,20,8,12,16,24,28 -> v3686, v3688,
v3690, v3692, v3694, v3696, v3698, v3700.

**Levers, measured (flags /O2 /GS- /MD /GR).**
| source change | numbering effect | code |
|---|---|---|
| `int d = 0; (void)d;` | +1 class-4 slot at function read | same |
| `int d = a + b; (void)d;` | +1 class 3, +1 class 4 | same |
| `(void)(a + b);` | class-3 allocation, no new slot | same |
| empty block, label, empty forced-inline call | none | same |
| inlined call with a parameter | class 4 -1, class 5 +1 | same |
| any dead construct (17 tried) | no class 15 | same (4 of them changed code) |
| live then folded (`r += (a*3+b) - (a*3+b);` ...) | class 3 only, folded before the hash build | same |
| `if (a != a) r = b;` | +1 class 15 | DIFFERENT |
| a store written in another address form (`*(M[0] + 2) = ...` for `M[0][2] = ...`) | more hash entries | same |
| order of independent field copies in an inlined copy helper | permutes the field parts' numbers | same |

**Inverse, as built.** `rc/rcnum.py ADDR [--src F] sets|try|at [--fn NAME]`: marks a block of dead locals,
records allocations and every sorted operand list once, then replays the pools for every block size and prints the
distinct outcomes (which lists change order); `try` compiles one size per outcome. First use: MovieImpl::Advance,
1,025 locals (the blind sweep tried multiples of 8 up to 1,024), then the address form (27 -> 9 rows) and the copy
helper's natural order (9 -> 1): matched.

## 14. Inline expansion: where an inlined helper's return value goes (part 1, 2026-12-22)

Own reading of `CanMoveReturnExpr` (10192620; arguments: the inlinee's return tuple, the point it sits at, the
consuming tuple in the caller). It answers "may the returned expression be moved straight into the caller's
consuming expression, so that no result variable is needed". By the kind of the returned operand:
- constant / address-like kinds (operand kinds 7, 8, 3, 4): always yes;
- under debug code generation: no for everything else;
- a plain variable (kind 2): yes unless that variable is written between the return point and the consumer; when the
  consumer is itself inside a larger expression tree, also unless it is written between the consumer and the root
  of that tree;
- an expression result (kind 1) that has a defining tree: yes unless the tree cannot be moved at all, or one of its
  inputs is written between the return point and the consumer (and, as above, up to the root of the consuming
  tree);
- anything else (a memory operand used directly, kind 6): no.
When the answer is no the inliner falls back to the caller's own assignment target or to a fresh result variable
(`UseCallDst`, `CleanupInlinee`: not read by me yet; order per Codex #3681, static reading: CanMoveReturnExpr ->
UseCallDst -> result symbol -> CanAvoidTempCopy).

What it means for reading bytes back: when the move succeeds the helper boundary is gone and a flat expression is
the same program. When it fails there is a named result value, which a flat source can also write as a variable.
Measured 2026-12-22 on 115 matched functions (truth against reader candidate at the boundary after inline
expansion): "truth has more variable assignments" is in 45 % of the functions the reader reproduces exactly and 58 %
of those it does not, so these temporaries do not separate failures from successes. What separates them there is
control-flow shape: truth has more branch-if-equal (2 % / 25 %) and more jumps (4 % / 25 %), the candidate more
branch-if-not-equal (2 % / 22 %) and more return tuples (7 % / 22 %): if-bodies with one exit against inverted
tests with early returns.

## 15. Sending an edge past a repeated test (2026-12-22)

Routines: `GoptConstantFoldCompareBlk` (101119f0) -> `GoptRedirectConstantCompareJump` (10162520), helper
`GoptSideEffectsInRange` (101122e0). Read by agent 2 from the decompile and, independently, by Codex; P = confirmed
by a compiled probe (`thrprobe.py`, /O2 /GS- /MD /EHsc /GR), U = read only.

What it does: when a block ends in a test whose outcome the incoming path has already decided, that incoming
edge is sent straight to the decided target. If every incoming edge is decided, the later test is gone from the
function; the bytes then hold a jump from inside the first region to a point behind the second one.

- P  The fact comes from the predecessor's own branch, or from a branch above it that is reached over a chain of
     blocks with a single predecessor each.
- P  Same operands (also swapped) and an equal or the inverse condition. U: conditions that are merely implied
     (x == 0 deciding x < 5) were not checked and are not offered by the reader.
- P  Nothing may lie between the edge and the later test: a shared block holding a call or a store stops it.
- P  A value in a register variable survives calls and stores and dies only at a new definition.
- P  A value held in memory dies at any call or store, also a store to another field or to a global of another
     type.
- P  An address-taken local dies at a call, not at a store to a global (the reader treats it the strict way).
- P  The first compare MAY read memory directly (Codex's static read said no; probe "mem" and 0x141b0bf50
     thread with memory compares).
- U  The compare must stand directly in front of its branch; both tests in the same loop; at most 10 jumps are
     followed; one copy may be passed on the way.

Inverse in the reader (v13): site kind `rethread`, key = instruction index of the later test's compare. Flipped:
the test is put back on all edges the compiler sent past it (the later block is split in front of its compare
when it holds statements). Not flipped: the early-return form. 16 functions / 20 sites in the seven samples.
The same bytes come from `if (!p) return false;` inside the first block, so both stay alternatives.

Also confirmed by probe: the compiler merges identical tails of two paths (probe "tailcall"), so printing a
shared tail twice is a grounded inverse for the "shared tail" gotos. Not built yet.

## 16. Forward rules confirmed by compiled probes only (compiler routine not read yet)

Agent 5, 2026-12-22, one flag set (/O2 /GS- /MD /EHsc /GR). These are observations of the real compiler's output,
not readings of its code; each needs its routine found before it counts as understood.

- `v - C` with C > 0: `add r, -C` when v is a variable (named local or parameter), `sub r, C` when v is an
  expression temporary. Pointer arithmetic and the compiler's own range tests use `sub` either way. This replaces
  my earlier "context effect" note.
- `x = A; if (c) x = K;` with K a 32 / 64-bit constant becomes a conditional move; the if / else form and `?:`
  keep a branch over `mov r, K`.
- signed division by 2^k: `cdq; sub eax, edx; sar eax, 1` for k = 1, otherwise `cdq; and edx, 2^k - 1; add; sar k`.
- register choice follows source statement order through liveness: a global loaded before a parameter dereference
  cannot take the parameter's register (still in use) and gets the next volatile register; loaded after the
  dereference it takes the freed parameter register.
- 13 probe shapes x both source orders of two independent loads: 7 shapes give identical bytes for both orders.
  With both values kept across a call the instruction order follows the source; a global and a dereferenced
  parameter keep their registers in both orders (global rdi, dereferenced value rbx), two globals swap registers
  with the order. Section 6's tie rule (equal priority: first appearance first) predicts a swap in both cases, so
  one of its inputs is not what I assumed there. OPEN until the decision record is dumped for these shapes.

## 17. One-block lifetimes: the priority decides, not a class and not a tie (records, 2026-12-22)

Measured with `rcncol.py` (the allocator's own lifetime records) on 6 one-function probes, flag set
`/O2 /GS- /MD /EHsc /GR` (agent 6, Part 0); 4 probes replayed by me, 14 records.

- For an integer lifetime that lives in one block the priority is `K - (end - start)`: K = tuple count of the
  function at NColor entry, start / end = first definition and last use in tuple numbers. All 14 records equal it.
- Processing order = priority descending, ties by lifetime index ascending (one tie in the records, taken in
  index order). The first callee-saved request gets rbx, the next rdi.
- Two globals loaded one after the other and added (S12): both end at the add, so the LATER load is one tuple
  shorter: 11 against 10 in both source orders. It is processed first and gets rbx; swapping the two source
  statements swaps the registers.
- A global and a dereferenced parameter combined as `a * 3 + b` (S2): the compiler reuses the register of `a` as
  the accumulator of the result, so `a` lives to the return while `b` ends at the lea: 15 / 11 and 14 / 12, `b`
  gets rbx in both source orders. With `b * 3 + a` the roles turn round: the value that is NOT the accumulator
  gets rbx in both orders.
- Refuted: "a global load goes into a later class than a dereference" (peer hypothesis; a hook on
  `NColUsesOnlyConsts` shows it answers 0 for every definition it is asked about, the global loads included, and
  all these lifetimes are in the same class) and my own "the two priorities tie and the lifetime index decides"
  (section 6: the priorities were never equal; the missing input was the end of the lifetime).
- Inverse (read from the bytes): among the integer values of one block that are kept across a call, rbx marks the
  shortest lifetime. With a common last use, rbx = the value loaded last. With different last uses the registers
  say which value the result is accumulated in (the one in the later register).
- Not covered: lifetimes over several blocks (weighted use counts), float lifetimes, lifetimes whose preferred
  register is not the return register.

## 18. Constant add / subtract: `lea d,[s+C]`, `add r,-C`, `sub r,C` (2026-12-22; pinned on firing records and instruction-list snapshots)

Instruments: `rc/rcfire.py` (which routines act on a probe; `--prim A,B` = who calls a primitive) and
`rc/rcil.py --at ROUTINE:enter|leave --defs --brief --name X` (the compiler's instruction list at any routine;
`'` marks a symbol with a definition link). Probes: scratch pa.cpp, pb.cpp, b1.cpp, b4.cpp (16 one-line functions).

Five actors shape this one source operation, in pass order. Each was seen firing:
1. GlobalOptimize: a subtraction of a constant can leave the optimizer as an addition of the negated constant
   (seen: `v -= 5` in a loop, `*p - 5`); `v - 5` on a parameter arrived at the address pass still as a subtraction.
   Which routine and when: NOT pinned (OptBuildTree rewrote sub to add and OptFinalPeeps add to sub on every probe).
2. `AddrModes` 10062620 -> `BuildAddr` 10062950, called from `dop2_PreLowerGlobalOpts` before `Lower`. READ, below.
3. Late machine peepholes (AFTER register allocation, section 19): `PpSsaTryRemoveMOV` -> `PpSsaCanRewrite` ->
   `PpSsaRewriteByLea` turned `sub eax,5 ; mov ecx,eax` into `lea ecx,[rax-5]` for a call result (`g(k() - 5)`).
   READ, section 19.1.
4. `PpSsaAddImmed`, same late pass: folds an add of a constant into its uses: `int x = *p - 5; h(x); return x;` ends
   as the load kept in rbx and TWO `lea r,[rbx-5]`. READ, section 19.2.
   Probes of 2026-12-23 (an1.cpp, an2.cpp, /O2), which spelling gives which form: `x - 3` and `x + -3` never differ. A place reached through a
   pointer parameter: always `add [m], -3`. A field of a named local object, however it is reached (directly, inlined member function, copy of
   its address, reference): always `sub [m], 3`. A NAMED difference `n = x.len - 2` that is stored back and read again: `add r, -2` and
   later uses as `lea r,[n+3]`; `x.len -= 2; h(x.len + 3)`: `sub r, 2`. Not explained: `add dword ptr [rbp-8], -3` on a frame object
   (0x141b11d20).
5. `LoFinalLower` (before the late peepholes) prints `lea r,[r+d]` (same register, no index) as `add r,d` and keeps
   the sign: this is where `add r,-C` comes from (provenance record: lea -> add under LoFinalLower). The routine
   inside LoFinalLower is not read.

Symbols at this stage (seen on the snapshots, used by `BuildAddr`): every expression result is a temporary whose
symbol has a DEFINITION LINK (symbol +0x18 = the one tuple that defines it). User variables (parameters, locals,
globals read by name) are symbols WITHOUT one; a local is assigned by a separate copy tuple from the expression
temporary. A named local that the optimizer forwards into its use is gone by then (`int t = a*b; g(t-5)` = `g(a*b-5)`);
a local assigned from a call stays (`int v = k(); g(v-5)`: copy from the call's result temporary).
Who sets the link: not read.

`AddrModes` as read:
- Forward walk: an 8-byte data-address operand of any instruction other than a plain copy is first loaded into a
  temporary by its own copy tuple.
- Backward walk over the instructions; per instruction, `BuildAddr` is tried for (a) a memory destination whose base
  register has a definition link, (b) the instruction itself when its result is a register leaf of an integer or
  pointer class of 4 or 8 bytes, (c) the first and the second source when they are memory operands like (a).
`BuildAddr` as read (state: base, index, scale, 64-bit displacement; a "slot" selector that starts at the base):
- It folds the tuple it is looking at into the state, then moves on to the DEFINITION of the current slot's register
  and repeats. It only moves through definition links, so a named variable ends the chase; so does a volatile
  operand, a definition of another operand size, or a definition already visited.
- Foldable tuples: a copy (of a register or symbol: taken over; of a constant: into the displacement); an addition
  (register + constant: displacement; register + register: base + index when the index is free; a data address as
  base, one at most); a subtraction of a constant; a multiplication by 1, 2, 4 or 8 and a left shift by 1, 2 or 3
  (the scale, only while the scale is still 1). A folded tuple is removed from the list, unless it is the instruction
  itself. Memory operands of a folded tuple are loaded into temporaries first.
- Any other tuple closes the slot and the selector goes to the other slot.
- Nothing folded: the instruction is left alone.
- Result for case (b) with one register and a displacement other than 0:
  `lea` when (the destination's symbol has no definition link OR the base's symbol has none) AND base and
  destination are not the same symbol; otherwise a two-operand `add` (displacement > 0) or `sub` (displacement < 0)
  with the positive constant. Displacement 0: a plain move.
- Other shapes (base + index, index * scale, data address) leave through a jump table: NOT read.

Checked on the records (address pass in -> out -> emitted):
| source | at the address pass | emitted |
|---|---|---|
| `g(v - 5)`, v parameter | sub v,5 -> lea [v-5] | `add ecx,-5` |
| `v -= 5; g(v)` | same as above (the new value is a temporary) | `add ecx,-5` |
| `g(G - 5)`, G global | lea [G-5], G loaded by the allocator stage | `mov ecx,G ; add ecx,-5` |
| `int v = k(); g(v - 5)` | lea [v-5] (v has no link) | `lea ecx,[rax-5]` |
| `g(k() - 5)` | sub t,5 (both temporaries) | `lea ecx,[rax-5]` (actor 3) |
| `g(*p - 5)` | load to a temporary + sub t,5 | `mov ecx,[rcx] ; sub ecx,5` |
| `int t = a*b; g(t - 5)` and `g(a*b - 5)` | sub t,5 | `imul ecx,edx ; sub ecx,5` |
| `while (v > 100) { h(v); v -= 5; }` | add v,-5 -> sub v,5 (same symbol) | `sub ebx,5` |
| `int x = *p - 5; h(x); return x;` | sub t,5 ; copy to x | load in rbx, `lea ecx,[rbx-5]`, `lea eax,[rbx-5]` (actor 4) |

Inverse (reader), as far as it is exact today:
- `add r,-C` (two-address, negative immediate): an address-pass lea whose base and result got one register. The
  left operand was a symbol without definition link: a parameter, a global, a local that survived (several uses, or
  assigned from a call), NOT an inline expression. (Actors 3 and 4 never make it: they run after the lea -> add
  step and their lea has two different registers by construction.)
- `sub r,C` right after the instruction that computed r: both sides were temporaries (an inline expression, or a
  single-use local), or the statement is `v -= C` on a variable that keeps its symbol (loop-carried).
- `lea d,[s-C]` alone says nothing: actors 2, 3 and 4 all make it. With s = a call result in rax it is
  `k() - C` written inline OR through a local; the two are the same bytes.
- Two `lea` with the same base and displacement = one source value with exactly two register uses (actor 4), not two
  expressions. Three or more uses, a store of the value or a compare of it: `sub r,C` stays and the uses are moves.

Refuted on the way (each was written down as the explanation before): the probe rule "variable against temporary"
without the exceptions; the signedness note G078 (it is actor 1, a rewrite inside the optimizer, not the choice of the
instruction); `PpSsaALUToLea` / `PpSsaIsAGUOperationCandidate` as the gate (it did not fire on any probe); my guess
that `add -C` against `sub C` tells `int v = k(); g(v-5)` from `g(k()-5)` (both emit the same lea).
Method that held: (1) firing record first, (2) read the routine that fired, (3) snapshot before / after on a probe
for each branch. A code reading or a probe alone was wrong four times on this one pattern.

## 19. Late machine peepholes: `LateGlobalOptimize` -> `SsaPeeps` -> `SsaPeepIterations` (2026-12-22)

Where: after register allocation and after `LoFinalLower` (provenance record, `rcprov.py --stack 6`: the rewrites
below carry the stack `... < SsaPeepIterations < SsaPeeps < LateGlobalOptimize`). Operands are physical registers
here. `SsaPeeps` 1007ce80 = containing blocks, `SsaPeepIterations`, `PpSsaCombineStores`, `CleanSsa`,
`PpSsaDeadStores`. The same dispatcher also serves the `Peeps` pass before allocation (not checked which routines
fire there on real code).

`SsaPeepIterations` 10076bf0 as read (the integer part): at most 4 rounds over all instructions, a further round only
when the previous one changed something. Per instruction, by opcode, the first routine that reports a change ends
the instruction's turn:
- every opcode first: `PpSsaForwardHighZero`; sign / zero extensions also `PpSsaSignZeroExtendProp`.
- mov: `PpSsaMov`, `PpSsaMovIndir`, (register stored to memory: `PpSsaFoldMemOpEq`), `PpSsaTryRemoveMOV`,
  `PpSsaMoveUseUp`, `PpSsaMovMinusOne`, `PpSsaMovZero`, `PpSsaALUToLea`, `PpSsaSwapMovs`.
- add: `PpSsaAddReg`, then the group below. sub, inc, dec: the group: `PpSsaAddImmed`, `PpSsaALUToLea`,
  `PpSsaMovAddToLea`, (sub only) `PpSsaSubToCmp`, `PpSsaRetargetAddImmed`, `PpSsaHoistAddImmed`.
- lea: `PpSsaLea`, `PpSsaTryRewriteLea`, `PpSsaSplitComplexLea`, `PpSsaRetargetAddImmed`, `PpSsaHoistAddImmed`.
- cmp: `PpSsaCmp`, `PpSsaExtraCompare`, `PpSsaLengthenCompare`. test: `PpSsaTest`, `PpSsaSrcTest`,
  `PpSsaExtraCompare`. shl: `PpSsaShl`, `PpSsaFoldShl`. sar: `PpSsaSar`. xor: `PpSsaXOR`.
- extensions: `PpSsaMov`, `PpSsaMovzxd`, `PpSsaMoveUseUp`, `PpSsaTryRemoveMOV`, `PpSsaMOVZX`, `PpSsaSignExtend`,
  `PpSsaTrySignExtendA`, `PpSsaExtendByteToWord`.
- first round only: the load / store forwarding block (`PpSsaIndirLoad`, `PpSsaIndirStore`, `PpSsaRegCopy`).
Read so far: 19.1 and 19.2. All others: NOT read (about 35 integer routines; this list is the reading order for the
last decision level before emission).

### 19.1 Copy retargeting: `PpSsaTryRemoveMOV` 10077f70, `PpSsaCanRewrite` 10078f20, `PpSsaRewriteByLea` 100e7fc0

At a register-to-register move `mov D,S` (one destination):
- S and D are the same register (after allocation): a plain copy of equal size is deleted and its uses read the
  source's definition.
- Otherwise the compiler tries to make the instruction that DEFINES S write D directly. Conditions: the definition is
  a machine instruction in the same block; the value has exactly one use (this move); D is neither used nor defined
  between the definition and the move; some opcodes are excluded by a table (fixed-register results such as a call).
  - defining instruction not two-address (mov, lea, extensions ...): its destination becomes D.
  - two-address: the same question is asked again for the tied source (recursion down the chain). For a commutative
    opcode the other source is tried too and the sources are swapped when that one can live in D.
  - when the chain stops (the tied source is fixed, has other uses, sits in another block ...): `add r,C`,
    `add r,r2`, `sub r,C`, `inc`, `dec` whose flags are unused are rewritten to `lea D,[r+C]` / `lea D,[r2+r]`
    (`PpSsaRewriteByLea`: constant must fit 32 bits; operands narrower than 8 bytes are widened to 8 for the address,
    the result is at least 4 bytes; for register + register the SECOND source is the base and the tied one the
    index). Anything else: nothing happens, the move stays.
  The move itself becomes `mov D,D` and is deleted in the next round.
Checked on probes (scratch pc.cpp): `g(k() - 5)` -> `lea ecx,[rax-5]`; `g(*p - 5)` -> `mov ecx,[rcx] ; sub ecx,5`;
`g(k() + a)` and `g(a + k())` -> both `lea ecx,[rbx+rax]`; `g(b + *p)` and `g(*p + b)` -> both
`mov ecx,[rcx] ; add ecx,edx`.
Inverse:
- A single-use value that ends in a fixed register (argument, return value) is computed in that register whenever
  the chain allows: the register of such a temporary says nothing about the allocator's order (it never competed).
- `lea D,[r+C]` / `lea D,[r2+r]` in front of a call or return with r a call result (rax), a callee-saved variable
  or a value used again later: the plain expression `r + C` / `r + r2`; the lea is this routine, not a source form.
- Operand order of a commutative operation is NOT recoverable at these places (both orders give the same bytes):
  the reader must not spend candidates on it.

### 19.2 Constant forwarding: `PpSsaAddImmed` 1007f040

Entry: add, sub, inc, dec (byte-sized add / sub with a register destination: left alone).
1. Form of the instruction itself:
   - `add r,128` with unused flags becomes `sub r,-128`; `sub r,128` becomes `add r,-128` (the constant then fits one
     byte).
   - carry and overflow flags unused: `add r,1` -> `inc`, `add r,-1` -> `dec`, `sub r,1` -> `dec`, `sub r,-1` -> `inc`
     (also the all-ones constant of the operand size).
2. Forwarding into the uses. For `r = r + C` (destination and source the same register, flags unused): when EVERY use
   of the result is one of
   - base or index of a memory operand (the displacement takes C, or C shifted by the scale),
   - another `add / sub / inc / dec` of a constant on the same register with unused flags (the constants are merged),
   - a register-to-register `mov` of 4 or 8 bytes, at most TWO of them (each becomes `lea x,[r+C]`),
   and every new displacement fits 32 bits, then all uses are rewritten and the add is deleted: r keeps the value
   from before the addition. One use of any other kind (a store of the value, a compare, a third move, a call
   argument that is not a plain move ...) and nothing is forwarded.
Checked on probes (pc.cpp): two uses -> load in rbx and two `lea r,[rbx-5]`; three uses -> `sub ebx,5` and three
moves; a store of the value or a compare of it -> `sub ebx,5`; `+128` with four uses -> `sub ebx,-128`; `+1` ->
`inc ebx`; `-1` -> `dec ebx`.
Inverse:
- `sub r,-128` = `+ 128` and `add r,-128` = `- 128` in the source (never a negative constant written by the
  programmer); `inc` / `dec` = `+ 1` / `- 1` (or `++` / `--`); these are canonical, no candidates needed.
- An add of a constant is emitted at its USES, also across a call: `int t = x + 1; foo(); use(t);` and
  `foo(); int t = x + 1; use(t);` are the same bytes (`mov ebx,ecx ; call foo ; lea ecx,[rbx+1]`; probe pd.cpp).
  Where `t = x + C` stood relative to a call is not recoverable when t has at most two register uses: no candidates.
  (`x = f(x)` against a fresh `y = f(x)`: also the same bytes.)
- `[r+d]` memory operands after a pointer adjustment by a constant: the adjustment is folded into d; the register
  keeps the unadjusted pointer. `p += 4; ... p[1]` and `p[5]` on the old p give the same operand: one source value,
  the reader may print either.

## 20. Correlated compares: when a second compare of the same value survives (flow level)

Found with the provenance diff (rcprov) on game function 0x14019b1c0: the true source and the reader's candidate
differ in which routine redirects a jump. Method: firing record -> routines read -> probes (pf.cpp, pg.cpp, 11
functions).

### 20.1 Optimizer level: `GoptConstantFoldCompareBlk` (101119f0) -> `GoptRedirectConstantCompareJump` (10162520)

Read in full (2026-12-23; the earlier text of this section had the two blocks the wrong way round: the routine is called for
the block P that was just handled and looks at P's SUCCESSORS).

- Called at the end of the block visit of sweep 1 (`GoptOptimizeBlock`, with value propagation) when the function flag is set,
  and once before the sweeps from `GoptQuickConstantFoldCompare` (without propagation).
- P's own compare counts when P ends with a conditional branch fed by the generic compare, without a memory operand and without
  side effects between the two. All ways out of P up to a per-function limit are tried; the fall-through way is left out only when
  optimizing for size.
- On each way: up to 10 unconditional jumps are followed; pseudo instructions and ONE copy in front are passed; then the first
  real instruction of the successor S must be a compare whose flag feeds a branch, without side effects. S must come later in
  depth-first order and must not lie in a loop P is not in (leaving a loop is allowed).
- The outcome is known when a trial compare at the end of P has two constant operands (with propagation: the value table at P's
  end, which also holds "this variable equals C" behind an equality branch), or when P's own compare has the same operand leaves
  (straight or swapped) and the same or the reverse relation. NOT known: relations that follow from another relation, and
  compares of blocks further back (only their equalities, as values).
- A copy in front of S's compare is looked through unless its target is live later.
- Then the way P -> S is led to S's taken target or its fall-through; the copy in front is made again on the way.

### 20.2 Machine level, after register allocation: `FgDoLateFlowOptsOnce` -> `FgCompareMerge` (100b4910), `FgFixJccToJcc` (100b4240)

Read in full: both routines, `FgCompareMergeHelper`, `FgAreSameCompare`, `FgFindCompare` (not the out-of-line
fragments for string compares and for opcodes above 0x5bb).

`FgCompareMerge(C1, B1)`, C1 a flag-setting instruction and B1 the branch that uses it:
- C1's operands must not be changed between C1 and B1.
- Part A, taken edge: the first instruction at B1's target is a flag-setting instruction C2 that matches C1
  instruction for instruction (physical registers, memory operands). Then B1 is retargeted to a label right after
  C2. C2 stays for its other predecessors.
  Swapped operands also match: same opcode and operand size, sources exchanged. For opcodes other than `cmp` at
  once. For `cmp` only when B1 directly follows C1, nothing else reads C1's flags (not the instruction after B1,
  not the first one at the target) and B1's condition has a reverse: then C1's sources are swapped and B1's
  condition is reversed IN PLACE.
- Part B, fall-through: the next flag-setting instruction on the fall-through path is looked up (instructions that
  do not set flags and conditional branches are passed over; a live label, a jump, a return or a switch ends the
  search). When it matches C1 and C1's operands are unchanged up to it, it is deleted; its conditional branch is
  removed when it can no longer be taken.

`FgFixJccToJcc(B1)`: the first instruction at B1's target is a conditional branch B2 (so it reads the same flags).
- B1's condition excludes B2's (table TupCCExclude): B1 goes to the label right after B2.
- B1's condition implies B2's (table TupCCChain): B1 goes to B2's target; repeated through at most 4 branches.
- The same (branch, target) pair is not redirected twice in a row.

Firing record: probes q1..q4 and the true source of 0x14019b1c0: the first branch carries
`FgCompareMerge` then `FgFixJccToJcc`, the second test carries the label insert of `FgCompareMerge`.

### 20.3 Probes (default flags)

| source | bytes |
|---|---|
| q1 inline helper `H(o->form, 42)` twice (byte parameter) | `mov rax,[rcx+224]` `test rax,rax` `je X` `cmp byte [rax+26],42` `je B` `test rax,rax` `je X` `cmp byte [rax+26],55` `jne X` |
| q2 same, int parameter | same as q1 |
| q3 two locals `f1 = o->form`, `f2 = o->form` | same as q1 |
| q4 `o->form` written four times | same as q1 |
| q5 ONE local `f = o->form` for both tests | `test rax,rax` `je X` `movzx eax, byte [rax+26]` `cmp al,42` `je B` `cmp al,55` `jne X` |
| q6 one local passed to the helper twice | same as q5 |
| p1..p5 parameter `p` tested twice (helper, nested ifs, short circuit, gotos) | all as q5 |

### 20.4 Inverse

- A compare C2 whose outcome is already fixed by a dominating compare C1 on the same register (same operands, not
  redefined in between) survives only when the two compares were on DIFFERENT values while the optimizer ran (20.1
  needs equal leaves). The register is one because the two evaluations were shared afterwards. Source: the tested
  value is evaluated a second time at C2: the same memory read again (`o->form` written again, a second local
  loaded from it, or an inlined helper called twice with the same argument expression). Determined by the bytes,
  no trial needed.
- One local for both tests gives ONE test, and the loads behind it are shared (`movzx` once, two register
  compares). So a shared load after two tests of one register means one local; two memory compares
  (`cmp byte [r+26],42` ... `cmp byte [r+26],55`) mean two evaluations of the base.
- Whether the source's first jump went to the final target or into the second test (short circuit
  `(a && x) || (a && y)`) is not recoverable: 20.2 makes both the same bytes.
- Swapped `cmp`: where part A matched with swapped operands, the first compare shows the SECOND compare's operand
  order; its source order is not recoverable there.
- Reader today: writes the redundant test on the same local; 20.1 then removes it and the rows differ. Site to
  add: `recmp` (determined): at a redundant compare, re-read the value's memory source into a second local and
  use that for the compare and the accesses that follow it.

## 21. Inline expansion: what an expanded helper looks like in the instruction list (part 2, 2026-12-22)

Why this is the next section: measured with the compiler's own `InlineInlinee` / `ActualsToFormals` under the tracer on
the true sources of pools t42c / t42d / t42e (399 with a true source; scratch inl_scan.py, runs/inlscan.jsonl), the
reader (v14e) reproduces 157 of 214 functions whose true source has NO inline expansion (73 %; by pool 86 / 60 / 52 %),
28 of 66 with one or two expansions (42 %; 93 / 11 / 0 %) and 13 of 119 with three or more (11 %; 20 / 25 / 3 %). 144
of the 201 failures (72 %) have inline expansion in the true source; its share grows with size (21 / 48 / 77 %).

Routines read: `InlineInlinee` (100ba7b0, the driver; to the splice of the body, about 330 of 424 decompiled lines),
`BuildArgMap` (100b9e10; the memory-operand case is garbled in the decompile and was settled by probe), `RewriteFormals`
/ `RewriteFormal` (100b99e0 / 100b9ac0), `ActualsToFormals` (10060930; the copy case, first 150 lines). NOT read:
`ExamineInlinee`, `UseCallDst`, `CleanupInlinee`, `CanAvoidTempCopy`, `SubstituteReturnExpr`, `MoveExpr`, `MoveBlkends`,
and the choice of which calls are expanded (`GetInlineCandidates`, `ShouldInlineCallTuple`, `ShouldInlineInlinee`).

Order of work in `InlineInlinee` (call tuple, inlinee body): the inlinee's symbol table is merged into the caller's;
the argument map is built (per argument: the argument tuple, the formal's symbol, a "substitutable actual" or none);
the body is examined (number of returns, the single return tuple); for every formal with a substitutable actual each
use in the body is replaced by a copy of the actual (`RewriteFormals`; a narrower formal gets a part symbol of the
actual, a constant is retyped, an address-of use becomes the address of the actual's symbol); `ActualsToFormals` turns
the other argument tuples into assignments; the return value is wired (below); `CleanupInlinee`; two marker pragmas
(opcodes mapped from 0x5a3 and 0x5a4) are put around the spliced body and the inlinee's leading tuples are dropped.

Parameters. Conditions read in `BuildArgMap` for "substitutable": argument and formal types compatible; the formal has
no wider or float / non-float overlay; two flag bits of the formal's symbol are clear (+0x31 bit 0, +9 bit 2; what sets
them is not read, the probes below cover "written" and "read more than once for an expression"); the actual is not
written between its evaluation and the call (`KilledBetween` / `MovingTreeKilledBetween`); under debug code generation
only plain leaves. Probes (instruction list at GlobalOptimize:enter, scratch ph.cpp):

| call | the formal inside the helper | what the list holds |
|---|---|---|
| `h(v)`, v a variable | only read (once or twice; also a narrower formal type) | substituted: the helper reads `v` itself (a `char` formal reads the low byte of `v`) |
| `h(o->a)`, `h(v + 1)` | read once | substituted: the expression sits at the use, no variable |
| `h(o->a)`, `h(v + 1)` | read twice | copy: `fresh local = expression` before the body, ONE evaluation |
| any actual | written in the helper | copy |

Copies are placed in right-to-left argument order (`h(u, v, w)`: the copy of `w` first). Each copy is the former
argument tuple itself, re-opcoded from 0x50d to 0x510 (0x525 for a struct), moved to the expansion point; its
destination is a NEW symbol made for this expansion (front-end record created in `ActualsToFormals`, symbol kind 4).

Return value. One return and `CanMoveReturnExpr` (section 14) holds: the returned expression is the value; when the
consumer cannot take it directly (`CanAvoidTempCopy`, not read; probe: the consumer is a call argument) an assignment
`fresh local = expression` (0x510, or the struct copy 0x525) is made at the call's position and the expression's tree is
moved there. More than one return, or not movable: the result variable is the caller's own destination when the call's
value is assigned to a variable (`UseCallDst`, not read; probe `int r = h(..)`: the list assigns `r` directly),
otherwise a fresh local; every return of the helper becomes `result = value` and a jump to the end of the expansion
(opcode 0x547 with the end label); the helper's blocks keep their own order and branch senses.

What it means for reading bytes back. A flat source gives the same list when it writes an expanded call as a block:
the copies of the written / multiply-read parameters right-to-left, then the body with every return as an assignment to
ONE result variable followed by a jump to the end. Within one expansion an argument expression is evaluated once (the
copy) or sits at its single use; two expansions with the same argument expression evaluate it twice (section 20).
Not checked: whether the marker pragmas, the fresh symbols' kind or their position in the symbol table change anything
in the generated code. The round trip "instruction list of the true source printed as flat C, compiled again" decides
that and is the next experiment.

## 22. The instruction list at optimizer entry (IL0) and the block order the setup phase gives it

IL0 = the tuple list at `GlobalOptimize:enter`. Tool: `rc/rcil0.py` (capture with symbols, `Stmts` = the
statements with expression trees folded, `diff` / `census` / `table` = true source against the reader's candidate).
Dictionary (opcodes, type classes, relation codes, the inversion-parity bit 0x20, front-end shapes): checkpoint 15f.

### 22.1 Order of work in `dop2_InitialOptsAndSetup` (read; call order only)
GS / partial-inline / global-ctor pre-passes, `RdrUntangleExpressions` per instruction (one mode only), `Inline`,
a minimal flow graph for `StackPack::DetectCantPack`, EH and SEH setup (`RgnCreateRegionTree`,
`ComputeAddressTaken`, `EhStateNumbering` ...), warnings, `MscFixGotoLinenumber`, run-time checks, then under
optimization: `FgSimpleFoldCmps`, `FgBuildFlowGraph`, `ItfBuildInterference`, `MscRemoveDeadArguments`,
`FgEliminateTailRecursions`, `RefCounting::FillRefInstrs`, **`FgDFOReorderLoopRecogEx(func, 1, 0)`**,
`MscRemoveAcyclicScopeEntryKills`, `MdmFlagUnsafeForStackPackParams`, `SymGarbageCollection`.

### 22.2 What the front end hands over (probe, capture at `dop2_InitialOptsAndSetup:enter`)
`if (X) goto L;` arrives as a branch on NOT X over a jump: `br(!X) skip; jmp pad; ... pad: jmp L'`. Every user label
has landing-pad jumps in front of it, and a `goto` is followed by dead jumps. So the raw list is full of jump chains;
the shapes of 15f (one branch per test) exist only after 22.3.

### 22.3 `FgBuildFlowGraph` and `FgDFOReorderLoopRecogEx` (read)
`FgBuildFlowGraph`: `FgCoalesceLabels`, `FgDeleteUnusedLabels`, `FgBuildBasicBlocks`, `FgAddAllArcs`, `FgSortFlow`
(`FgSortFlow` only re-adds the arcs of a switch block: default arc, then `FgCaseArcs`).

`FgAddAllArcs` walks the blocks in layout order. For each block: (1) if it starts with a label, one arc per
referencing branch, from the branch's block to this block; (2) if the previous block can fall through, the
fall-through arc from it. A block falls through unless it ends in an unconditional jump, a switch or the exit;
after a return tuple a per-thread setting decides. `FgAddArc` PREPENDS the new arc to the source block's successor
list. Consequence: **a block's successor list is ordered by DESCENDING layout position of the target** (for one
target: fall-through arc before branch arc).

`FgDFOReorderLoopRecogEx` = `FgThreadDFOAndFreeDeadCode`, `FgChangeNextToDFOEx`, `FgNumberBlocksHelper`,
`FgFindDominatorsGraph`, `LgBuildLoopGraph`.
- `FgThreadDFOAndFreeDeadCode`: `GrInitDFOWalk`, then every block the walk did not reach is deleted with its tuples.
- `GrInitDFOWalk`: an iterative depth-first walk from the first block; successors are taken in successor-list
  order, already visited ones skipped; a block is chained when all its successors are done (post-order chain).
- `FgChangeNextToDFOEx` walks the post-order chain and puts each block at the FRONT of the new block list: the new
  layout is **reverse post-order**. Where a block's new successor in the layout is not its old one,
  `FgBreakFallThrough` runs: if the block could fall through (its last tuple is not an unconditional jump, switch,
  or a 0x528 return in kind 0x14), it gets a new jump (`FgMakeGoto`; this is the opcode 0x103 jump of 15f) in a
  split-off block, to a label made at the head of the old successor if it has none. The exit block is put back at
  the end.

**Rule in one line:** the layout becomes the reverse post-order of a depth-first walk that visits, at every block,
the successor that lies FARTHEST down the old layout first and the nearest one last. The nearest successor (for a
conditional branch: the fall-through) therefore follows its block directly; a block reached only by an
unconditional forward jump is pulled up behind that jump, ahead of everything the walk had not placed yet.

Probes (scratch il0/d4.cpp, early.py):
- structured if / else: `C: brN Le; A; jmp Lx; Le: B; Lx:` -> walk at C takes B first, then A; reverse post-order
  C, A, B, X: unchanged.
- `if (a <= 5) goto L; A; r = ext0(); goto X; L: B; r = b; X: return r;` (raw layout C, J, A, B, X with J the jump
  to L): walk at C takes A first (farther), then J -> B; post-order X, A, B, J, C; layout **C, B, A, X**: the goto's
  target block is pulled up and the two arms swap; bytes differ from the structured if / else (`jg` layout).
- `if (a <= 5) goto L; A; L: B` (A falls into B): walk at C takes A -> B first, then J (B done); layout C, J, A, B;
  J is an empty jump block between the branch and its target, removed afterwards with the branch inverted (bit 0x20
  set). Which routine removes it (inside `LgBuildLoopGraph` -> `FgFlowOpts`?) is NOT READ.
- With `return` in both arms the pulled-up block gets the 0x103 jump to the exit.

Consequences for the reader. (1) Source order of blocks is only kept where it agrees with this walk; any printed
`goto` whose target is reached by nothing else moves its target block up to the goto. (2) To keep an arm order the
candidate must make the wanted block the nearest successor: a structured `if`, or the two-jump spelling
`if (NEG) goto Lft; goto L; Lft:` (probe g_ifgoto2: one branch on the negated relation, bit clear, target L; leaves a
pragma 0x59e where `Lft` stood - effect of that pragma NOT CHECKED). (3) `FgDFOReorderLoopRecogEx` has 6 callers:
the same rule is applied again later in the pipeline (callers NOT READ).

## 23. Flow level of the setup phase and its inverse (2026-12-22, read + probed f1..f6)
"ifN" = branch with bit 0x20 of +0xf clear, "if" = set. Raw list = at `dop2_InitialOptsAndSetup:enter`.

**23.1 Raw list of each spelling** (what the front end hands over):
| source | raw list |
|---|---|
| `if (X) {A}` | `ifN(!X) e; A; e:` |
| `if (X) {A} else {B}` | `ifN(!X) l; A; goto e; l: B; e:` |
| `if (A or B) {S}` | `if(A) t; ifN(!B) e; t: S; e:` |
| `if (A and B) {S}` | `ifN(!A) e; ifN(!B) e; S; e:` |
| `!( ... )` around a test | flips the bit of that branch, no jump block |
| `if (X) goto L;` | `ifN(!X) s; goto pad; goto s; s: ... pad: goto L` (the label L gets the pad) |
| written `goto L;` | `goto pad; goto next` and a pad at L; backward goto: no pad |
| `do {S} while (X);` | `top: S; c: if(X) top; b:` ; with `and`: an extra label in front of b that is NOT merged later |
| `while (X) {S}` | `top: ifN(!X) b; S; goto top; b:` |
| `break;` | `goto b` in a block of its own |
| `while ((s, a) and b)` | s; test a; test b. `(s, a and b)` builds a 1 / 0 value first |

**23.2 FgFlowOpts** (per block b, layout successor n; after a change the walk goes back one block): all arcs to n: branch removed;
b ends in a conditional branch and n is only an unconditional jump without label and one arc of b goes behind n: FgJumpInvert
(relation inverted, bit 0x20 flipped, targets swapped); runs of label-only blocks merged (not loop heads); unused labels removed; b
merged with n when b is empty or n has no label and b is its only predecessor.
**23.3 LgBuildLoopGraph order:** LgFindLoops, LgFixupTails, LgRemoveBreakBlocks, LgZtripTest, FgFlowOpts, exit blocks, landing / sink pads.
**23.4 LgRemoveBreakBlocks1:** blocks inside the loop's layout range that do not belong to the loop go behind the tail in original
order. The tail then needs its own jump back, so the loop's last test stays apart: `ifN(!X) b; goto top (0x103); B: ...; b:`.
Inverse: a block directly behind the last jump, reached by one test inside the loop, ending in a jump / return or falling into the
place the other exits go to, was the body of that test (`if (X) { ...; break; }`); not when it is the loop's only way out.
**23.5 LgZtripTest1 (rotation):** a loop whose header ends in an exit test and whose tail jumps back: header moved in front, copy at
the tail; the copied branch is inverted, gets flag 0x80 at +0xd and a jump 0x103 to the exit. Not when LgDontDupLoopTest sees
intrinsic 0xde or op 0x555. Alias classes are given out before it, so a printed rotated loop has other classes: undo the rotation.
**23.6 0x103** = jump made by the compiler. In front of a loop exit: 23.4 / 23.5. Else: the block order walk put the else part first.

**23.7 Value forms of IL0:** `(T)#c` with a narrower or odd constant type, `(s8)#k * #n`, a constant test: the constant was an argument
of an inlined helper (the front end folds written ones). `(s8)(u4)x:u2`: a parameter of an inlined helper in between.
`p + (x * #1)`: subscript of a byte array; `p + (#16 * #k)`: subscript with a literal index. `((this - #0) + #c)`: member read
inside `&member[...]` in a class method. Union-access flag 0x40000 on an address sum: RdrOpField / RdrSetUnionAccess / RdrFinalCleanup;
`p->next->b`, `p[i].b`, `p->in.y` have it; `p->b`, `&p->b`, indexing, plain sums do not.
**23.8 Dictionary corrections:** 0x517 = written parentheses around a float; 0x514 = conversion (vector classes: cast intrinsics); relation
of a compare sits at +0x3c of the QUESTION and +0xf of the branch; float constants are 8-byte doubles; switch tuple 0x550: case list
+0x40, default +0x3c; intrinsic number +0x48; 0x54e behind a call = noreturn; constants among memset / memcpy arguments go through 0x50d.

## 24. Hidden state of the first list: names, scopes, evaluation order, definition numbers, arc order (2026-12-23)

Two texts can give the same statement list and still other code. What the compiler keeps beside the statements, which routine
reads it, and the spelling that sets it (probes: scratch il0 d*, g*, h*.cpp; effect measured by the round trip of 417 true sources).

**24.1 Named and nameless variables: `GoptCanCopyValue` (1010f280), asked by `GoptFindCopyValue` (1005b2e0).** In the sweeps a use
of variable S whose reaching definition is `S = V` is replaced by V. When V is a compiler temporary (symbol kind 3: a common
subexpression's temp), this is done only when S is itself a temporary or when S has NO NAME in its front-end record (record +4
is empty, automatic storage). A local of the source has a name and keeps its own copy (`S = V` stays: later a second lifetime
or a `mov r,r`); the parameter of an inlined function was bound to a fresh nameless variable (`ActualsToFormals`; symbol byte +9
bit 0) and disappears into V. So `P v = o + 7; use v twice` and `h(o + 7)` with the same body differ as soon as `o + 7` is computed
elsewhere too. Inverse: two or more uses of a shared address that have no own register / copy = parameter of an inlined
function; an own copy next to the shared value = named local.
**24.2 Arguments put in directly or copied: `BuildArgMap` (100b9e10).** A plain variable (leaf kind 2) as argument is put in for a
parameter that is only read, unless the leaf carries flag 0x100 at +0x1c = the variable's address is taken somewhere in the
text (also by a call of an inlined member function with that object, or an empty by-reference helper): then the list has
`fresh = variable`. An expression argument read once is put in; if a variable is still there with one read, the function
returned its parameter too (constructor, `return *this`). Results: `x = h(..)` assigns x at every return (`UseCallDst`).
**24.3 Scopes.** The reader hands over scope begin / end tuples 0x598 / 0x599 with the locals of each block. `ItfRepairScopes` moves
locals used outside to an outer scope; `ItfRemoveScopes` turns the rest into lists per block and puts a 0x577 "dead at entry"
in front for address-taken aggregates over 16 bytes (`StkIsScopeSensitiveLocal`); `MscRemoveAcyclicScopeEntryKills` drops those
outside loops. An address-taken local lives only inside its scope: decides shared frame slots (`StackPack`), tail calls (jmp
against call + ret) and stores that may be dropped.
**24.4 Evaluation order: `MoveExpr` / `MoveExprTuple`.** A written expression is evaluated left to right. An expression moved by the
inline expansion comes out right to left (each operand's definition is put in front of the ones before it), recursively.
Inverse: operands of one statement evaluated right to left = the expression went through an inlined function.
**24.5 Definition numbers: `EnumerateDefinitions` (10052430)** numbers every variable definition in raw list order before the block
order walk; expression temporaries' ids show the same. `for (..; ..; i++)`: i++ numbered before the body; `while`: behind it.
**24.6 Arc order: `FgAddArc`, `FgChangeSink`, `FgJumpInvert`.** A new arc is put at the head of its block's successor list and of the
target's predecessor list; a retargeted arc at the head of the new target's list; arcs are made in reverse layout order, the
straight-on arc before the jump arc. Result: test of an `if` / `&&` / `||`: jump arc first. `if (R) return;` or `goto`: the jump
stood in a block of its own, FgJumpInvert re-made the straight-on arc: straight-on first. Also straight-on first: every test
right in front of a loop; there the target's predecessor list tells (this test in front of the loop's test = early exit).
Predecessors of a join: `a && b` ascending, nested ifs inner first, two early returns in descending order. A return of an
inlined function shares the join block behind it; a user label behind a closing brace makes a second, empty block.
**24.7 Pointer bit:** symbol byte +0xb bit 0x20 = declared as a pointer (bit 1: char*): read by `EnumerateDefinitions` and
`AllocateSymAliasInfoStructs` (alias classes). A pointer PARAMETER used in a compare gives an unsigned compare.
**24.8 Buckets:** the expression table's bucket is (opcode + size + sum of leaf values) mod 101, a variable's leaf value is its symbol
id: ids order the kill lists. Whether that ever changes code: not established.

## 25. What the back end changes in a statement: inverses used by the lifter (`rc/rclow.py`), 2026-12-23
Own words; each rule: compiler routine, effect, what the bytes tell about the other side.

**25.1 Breakable dependencies of the scheduler (`SchmdDepIsBreakable` 100e67b0, `SchmdBreakDep` 100e5fa0, helpers
`SchmdFindAGI` 100e7070, `SchmdFindIndir` 100e7160).** A register update U (`add/sub r,C`, `inc`, `dec`, `lea r,[s+C]`, flags
not read, r not rsp) and a memory access M with r as base or index may trade places. U stood first and M overtakes it: M's
displacement grows by C. M stood first and U overtakes it: M's displacement shrinks by C. So the displacement tells which of
the two stood first, never the order in the bytes. Lifter: `moved()`.
**25.2 Constant stores merged late (`PpSsaCombineStores` 1007de40, up to 4 rounds, functions below 2,000 instructions).** Two
stores of integer constants of the same size (1, 2, 4) at neighbouring places in one block, at most 50 instructions apart,
become one store of exactly twice the size in the place of the LATER one; two 4-byte constants only when the 8-byte value is a
sign-extended 32-bit immediate; vector stores join to 16 bytes. Inverse: axis `split`.
**25.3 A compare-exchange loop gets its own `prefetchw` (`CgiAddPrefetchWForLockCmpXchg` 101ac9a0).** It is not in the source.
**25.4 Masked merge.** `(t & m) | (v & ~m)` becomes `((t ^ v) & m) ^ v` between GlobalOptimize and Mul2Shift.
**25.5 Division by a constant (`MsSignedDivide` 10158aa0, `MsUnsignedDivide` 10194fe0; magic numbers `MsGetSignedMagic`
10157580 / 101576c0, `MsGetUnsignedMagic` 10195390 / 101954c0).** Signed: q = high half of x * M; + x when the divisor is
positive and M negative, - x in the opposite case; arithmetic shift by s; plus the sign bit of q. Unsigned: q = high half >> s,
or with a 33-bit multiplier t = high half, q = (((x - t) >> 1) + t) >> (s - 1). Remainder = x - q * C. Powers of two go to
`LoDivOrRemByPow2` 1014d5f0 in Lower. Inverse: `divisor(M, s, add, n, signed)`, checked for every divisor 3 .. 2,999 in 32 and
64 bits.
**25.6 floor / ceil under /fp:fast** are expanded: truncate, compare with 0x80000000, compare back, subtract (add) the sign
of the difference. Without /fp:fast they are calls. A float `a > b ? a : b` never becomes maxss in this compiler; maxss comes
from the intrinsic.
**25.7 Array size of `new T[n]`:** `mul`, then all ones on overflow (`cmovo`); `(n << 1) | (n >> 31)` = `rol`.
**25.8 Bit fields and `SizeOpt` 10143160 (probed for units of 1, 2, 4 bytes and bits 1, 7, 9).** Test of one bit written as
`(unit >> N) & 1` in int arithmetic, or as a mask, gives `test [m], mask` for every unit size. A real bit field, where the shifted
value is cut to a byte BEFORE the and, keeps the shift: unit 1 byte still `test byte [m], mask`; unit 2 bytes `movzx eax, byte
[m]; shr al,N; test al,1` for N < 8 (the shift is narrowed) and `movzx eax, word [m]; shr ax,N; test al,1` above; unit 4 bytes
`mov eax,[m]; shr eax,N; test al,1`. Inverse: a byte-size shift of a loaded byte in front of `test al,mask` = a 2-byte unit.
**25.9 Two-byte constants.** A 2-byte immediate is never written; the constant is put into a 32-bit register first. Upper half
clear and bit 15 set (0FF7Fh) = constant of an UNSIGNED 2-byte operation; upper half set (0FFFFFF7Fh) or a short immediate =
signed. (Sizes and classes come from the operation, not from the variable.)
**25.10 Load and test that survives.** `mov r,[m]; test r,r` instead of `cmp [m],0`: the loaded value has another reader, or
the place is volatile. `mov al,[m]; and al,1` instead of `test byte [m],1`: the and had a second reader when it was lowered.
**25.11 Which neighbouring constant stores are merged, exactly.** From each store on, `PpSsaCombineStores` looks at the FIRST
following store of the same opcode and size whose distance is below twice the size, within 50 instructions of the same block and
region: it completes the pair or ends the attempt (value no constant, same place, an access of the place in between, an 8-byte
value that is no sign-extended 32-bit immediate). Alignment plays no part. A volatile store is no candidate. **Inverse**
(`rclow.Lift.lonely`): a pair the rule would join but the bytes keep apart = volatile stores. 0.35 % of the functions; with the
whole reader 33 of 34 exact, none before.
**25.12 Statement order in front of the scheduler, read from a register** (`rclow.Lift.prior`). The allocator runs before
`Schedule`; it offers the partner of a value first (the register the value is copied to at the end of its life) and takes it when
it is free over the whole life (section 6, choice rule 1). A value that ends in `r` by `mov r,p` / `lea r,[p+c]` but lies in `p`,
while `r` is free between definition and use IN THE BYTES, was therefore defined in front of the instruction that read `r` last:
the scheduler exchanged the two. 6,000 random functions: 31 first texts changed, 27 exact against 1.

## 26. Exits and joins, for reading them backwards (2026-12-23)
**26.1 One return, copied:** `FgEarlyTailDup` 1016b3f0 copies the block that falls into the exit into each way that leads to
it. Read 2026-12-23: with the speed flag (TLS+0xdd08) only when nothing but plain jumps of the exception code (op 0x54d) goes to the
label in front of the function's exit, i.e. when all ways go through this ONE block; then the block is counted: a call, op 0x555 or the
state marker 0x58f ends it, every instruction except 0x577 counts 1 (`return constant` and `return variable` alike); at most 2 (size: 1)
and ways * instructions <= 8 (size: 4); no way may end in a switch. The last way gets the original, the others copies. So separate
epilogues for the SAME value come from ONE return statement; with a second return statement elsewhere nothing is copied here.
**26.2 Several returns, merged:** returns written separately for the same constant are merged (`FgReturnValueMerge` 1019d8f0: only with
the speed flag off, so not under /O2; later `FgTryTailMerge` 100b6d60, `FgTryCommonTailMerge` 100b4d10: also equal jcc / setcc behind different compares).
**26.3 A result variable with a value in front** (`r = 0; if (..) { ..; r = 1; } return r;`) is not the same as returns on every
way: the variable lives through the whole function and takes a register from the values computed in between. Eight functions of
one template family need exactly this form.
**26.4 Equal heads: `FgTryHeadMerge` 100b4540, `FgTryCommonHeadMerge` 100b2a00** (not under PGO mode 1). When the target of a
conditional jump has only this one way in, the starts of both arms become two dependence graphs; ready nodes that match (same
opcode, size, operands, registers) are moved up and ONE copy goes in front of the jump: in front of the compare when it does
not touch what the compare reads, else between compare and jump when it leaves the flags alone. Inverse: a statement in front of
an `if` may have stood in both arms.
**26.5 Known tests: `GoptConstantFoldCompareBlk`** leads a way on which the outcome of a later test is known past that test.
Inverse: lead it to the test again when, walking the way backwards, a comparison, a constant or a copy settles it; never for the
last test of a loop and never into the middle of a loop.
**26.6 `FgSimpleFoldCmps` 100b31b0** evaluates branches on two constants and drops jumps to the next label.
**`GoptRangeCmpFold` 10155b40** joins two ORDER tests of one variable with the same target into one unsigned test (first sweep
only). Two EQUALITY tests with constants that differ in one bit are joined elsewhere (routine not identified; the masked value
needs a variable of its own in the text).
**26.7 Tests of one variable against several constants are joined by the bit-test pass** (`btopt` 10102b70, once, behind the
sweeps of GlobalOptimize; found with `rcfork.py` on two probes that differ in one constant; read and probed `eq2.cpp`).
`BtIdentifyGroup` 10102c20 collects a chain of neighbouring blocks that each compare the SAME variable with a constant
(`BtCheckBlock` 10102e80: equality, order, or `v - C` compared unsigned; a conversion in front is followed), every later block
entered only from inside the group, exactly two ways out. `BTComputeSATs` 10042900 works out the set of values that lead to each
way out. `BtCodeGen` 10043d60 then tries in this order:
(1) `BtSunflowerCheck` 10044390: the set is a base plus every combination of a few bits: `((v - a) & ~bits) == 0`, one test. Two
values are enough when they differ by a power of two. If one value is missing from such a full set, it gets an equality test of
its own in front (`BtFindMissingFloret` 10042350).
(2) `BtCheckArithmeticSeries` 10043900: three or more single values at a constant distance that is a power of two: subtract,
unsigned range test, test of the low bits.
(3) `BtEstimateSplitCodeCost` 100436b0 / `BtOptimalSplit` 100436f0: a range costs 2 (one value or open end) or 3, a `bt` with a
mask costs 5 and covers 64 values; taken only when cheaper than the instructions of the group.
Which constants were written, and in which order, does not show. **Inverse** (`rclow.Lift.bitsets`): `((x + C) & ~bits) == 0` with
1..3 free bits becomes one equality test per value. 8,000 random functions: 117 first texts changed, 64 exact against 2, none
worse. Forms (2), (3) and the missing value are not inverted yet (`bt r,r`: 0.13 % of the functions).
**26.8 `FgCompareMerge` 100b4910 / `FgCompareMergeHelper` 100b4bb0** do not join different tests: they drop a second EQUAL compare
when nothing in between changes its operands, and lead the branch past it.

## 27. What the prototypes in the debug information settle (2026-12-23)
**27.1 Class returned through a hidden pointer:** bit 0 of the attribute byte of the function type record ("C++ style returned
UDT") says so for free functions as well. Counts over 411,713 procedures: member functions 5,637 small + 2,627 others with the
bit; free functions 1,866 others and 1,121 SMALL ones with it, 1,017 others without (962 of them `__m128`, returned in xmm0), 44
small without. The size rule alone gave 1,121 wrong prototypes (one argument missing).
**27.2 Size of an object whose address goes to a call:** the parameter's type gives it (`StackPack` orders the frame by size
first). What is written behind that size and never read belongs to the object as well (it was built as a derived or larger
class).

## 28. Loops, single-use values, known constants: what stays in a variable (2026-12-23)
**28.1 Loop phase** (GlobalOptimize phase 2; `rc/rcloop.py` is the inverse with its probe table): `LgZtripTest1` 100496c0
copies the test in front of the loop (guard), `LoptStrengthReduce` turns the index into a moving pointer,
`LoptCalcLoopCount` 1015d1e0 / `LoptCountCalculator` 1008b4c0 give the count (limit - start [- 1 for a strict test]) / step + 1,
unsigned, and `LoptCountedLoop` 10157900 replaces an index that only its step and the test read by a count-down temporary
(`LoptMakeLoopCountTemp` 10157b50: 8 bytes when the count type has at most 4). The bytes show the type of the index: signed
4-byte -> the limit is sign-extended BEFORE the guard (`test n,n; jle`), unsigned -> `test; je` and the extension behind it,
8-byte -> no extension. 78 of 88 probe forms read back; only 1 of 73 functions of the pools became better by it: loops are not
the barrier.
**28.2 `GoptSingleUseCopyProp` 1010c770** puts a value into the expression of its only reader. The candidates (sparse set, thread
block +0xde3c) are collected ONCE, before the first run (`...RebuildCandidateList` 1009b790), and again only when the vectorizer
or the store-forwarding pass changed something. Taken: one definition, one reader, same size and offset, no aggregate, no
volatile, definition dominates the reader, not into a loop. `...Legal` 1009b880: the value may be moved over everything between
definition and reader AND over the whole tree that holds the reader, including what this tree writes; never into a QUESTION.
Consequence: a value that has a second reader or a second definition at that moment, or does not exist yet (made later by value
sharing), keeps a variable of its own for good, also when one reader is left at the end. It shows only where a rule works across
the border: `(x + 511) & 511`, `a + 4 - 1`, `cmp; setg al; test al,al`, `(x & C) | C`, `lea r,[a+b*8]; mov [r],..`,
`and al,1` for `test al,1`, `lea r,[r+r*2]` with a scaled access.
Inverse: a second reader that disappears later, `v = v ? v : v;` right behind the definition. `v = v`, `v + 0`, `v * 1`, identity
helpers and dead copies do not keep it. The same holds for a value written twice in one block (`V = E1; V = E2(V)`).
**28.3 A constant that a variable is known to hold** (assertions of `GoptFindCopyValue` 1005b2e0): on the way out of a test where
`r == C` holds, `x = C;` becomes `x = r;`, and that copy disappears when both get the same register. So one register can carry
two source variables: the tested one and, behind the join, another one. Certain when the readers behind the join take fewer
bytes than were tested; else a choice.
**28.4 Sign of an operation on bit 31:** the constant of a SIGNED 4-byte operation is a sign-extended immediate (`test / or r,
0x80000000`); the one of an UNSIGNED operation is 0x0000000080000000 and fits no immediate, which leaves `bt / bts / btc r,31`.
With a memory operand both give the immediate form.
**28.5 Width:** there is no 1-byte conditional move; a 1-byte variable is widened (`movzx r,r`) and the result has 4 bytes. The
width of the variable is what its readers use, not what the instructions write.
**28.6 Unaligned 16-byte moves** (`movups`, `movupd`, `movdqu`) come from the `loadu` / `storeu` intrinsics (and the vectorizer),
never from struct copies, which are split into moves of the member type up to 8 bytes.
**28.7 A 1- or 2-byte variable is copied with `movzx r32,r8`.** A value whose definitions are all zero extensions from n bytes
and whose readers use only n bytes is a variable of n bytes, not of 4 (`rclow.Lift.copies1`). 4,000 random functions: 214 first
texts changed, 87 exact against 15. Constants do not count as a sign (`mov eax,1` proves a 4-byte variable).
**28.8 A load kept apart from a compare of two registers** (`mov r,[m]; cmp r,r2` with no other reader of r) is a volatile read,
like the load kept apart from a compare with a constant (25.10).

## 29. Frame, arguments, returns, evaluation order: what the bytes prove (2026-12-23)
**29.1 Home cells** (`MdmFlagUnsafeForStackPackParams` 10072750, runs once in `dop2_InitialOptsAndSetup`; 20 probe forms). The
parameters are walked; one that an instruction (not an argument row 0x50d, not a struct argument 0x524) reads as a plain
symbol operand, in a block that lies on every way, is taken off the list; every parameter left is marked "unsafe" (symbol
byte +10, bit 4) and shares its home cell with nobody. So a local of at most 8 bytes goes into the home cell of the first
parameter that is read plainly on every way (`a0 + 8`, `if (a0)`, `v = a1`, `DAT = a1`), but not into the cell of one that is
only handed on or only dereferenced (`*(s8*)a0`); otherwise it goes behind the home cells of ALL parameters. Inverse: a local
further up shows parameters nobody reads (a choice, not a proof: something small may lie in front of it). Axis `np`.
What is needed on top of that for a cell to be free (`ColorStackElements` 100e1b40, read): the element fits (size and alignment) and
shares no moment of its life with what is in the cell already. Elements come in ascending size, so the 4-byte results of interlocked operations
that nobody reads (dead stores, 29.14 d) are placed in front of an 8-byte local and take the first free cell. Three cases of section 49 below depend on it.
**29.2 Parameters that are only handed on:** a later argument register is set for an unknown call while an earlier one is
untouched since the entry -> the function has that parameter (proof). The allocator takes scratch registers in the order rax rcx
rdx r8 r9 r10 r11: one taken above an untouched argument register in front of an unknown call shows a handed-on parameter
(first value of axis `np`).
**29.3 Structs that stay in the frame:** (a) a struct with ONE member whose address is taken stays in memory as a whole, also
when callee-saved registers are free; (b) a struct that is set member by member and copied whole keeps in memory what is read
back in another width; a member read in its own width is forwarded behind the optimizer and its cell never appears (then the
store of the plain value into the target is that member); (c) a small object in the local area although a home cell is free is
the end of a larger one (`ColorStackElements` gives elements of at most 8 bytes a free home cell first). Axis `under`
(cells side by side / with gaps); `rcwhole.certain` writes the copies the frame proves. "4-byte store read back as 8 bytes"
stands in 4,674 of 238,645 functions (2.0 %), 2,222 of them the pair {function address, 0} of a member-function pointer.
**29.4 Frame size:** local area and outgoing-argument area are each rounded up to 16 bytes; the highest object ends at the lowest
push offset (or 0) moved down to an entry offset of 8 mod 16.
**29.5 Struct copies** (`LoMBAssign` 10045f80, table measured): one row 0x525 up to the end of the optimizer, cut in Lower.
Sizes 1, 2, 4, 8 -> one move; alignment 1 / 2 -> 8-byte moves and one of 4, 2, 1 for the rest; 4 -> 4-byte moves; 8 -> 8-byte
moves; 16 -> movaps; 64 bytes: groups of movups / movaps. Load, store, load, store; through a local value the pieces stay in
registers. Inverse `rcwhole.py`.
**29.6 Arguments of calls without a prototype:** cells of the outgoing area `[rsp+0x20+8k]` written on every way behind the last call
are arguments 5 and up. A value computed for nobody but the call is certainly an argument.
**29.7 Returns:** a value made for the returns alone proves a returned value, except results of calls and of instructions with
other effects, second results of one instruction, and plain register copies when other values reach the return. All returns
of one function have one width; a narrower value is zero-extended.
**29.8 Order of evaluation** (probed, inverse `rclow.Lift.inorder`): arguments from the last to the first; an argument that is a
plain place in memory is read at the call itself, but its address and any computed argument in argument order; the vtable is
read BEFORE the arguments of a virtual call, a function pointer in memory AFTER them; of two operands the one with (more) calls
first, of two calls the left one; compares left first; a store's value before its address, but with calls on both sides the
address first; `p->n->a += g()` loads the address first. A variable keeps the load in front of the call.
**29.9 Allocator:** `NColPrioritizeCandidates` 10184d70 takes lifetimes whose type class lies outside 1..4 (floats, vectors AND
aggregates) before every integer: a scalar that is the only member of a class object gets the first free callee-saved register.
Alternative `object`.
**29.10 Constants in registers** (`CmdIdentifyImmedCandidates` 10067bc0, `CmdCanEnregImmed` 1018dac0, `GrgRewriteImmedAsReg`): every
constant operand of an allowed opcode is a candidate, not in blocks of more than 4,000 instructions. No source decision.
**29.11 Tail merge** (`FgTryTailMerge` 100b6d60, `FgTryCommonTailMerge` 100b4d10): a statement behind an if / else may have stood at the
end of both arms (alternative `tail`); at the end of a void function the continuation is `return;`.
**29.12 Copies at a join** (`PpEliminateMoves`, subsumption in the allocator): one register for `v = f(); if (v) { .. w = v; } else
w = 0; .. w ..`. The bytes show one variable; alternative `apart` gives the n-th assignment a variable of its own and writes the
copy where the ways meet (inverse of `own`).
**29.13** A call of the function itself must be printed with its own name (its addresses may live in registers over the call).
Unoptimized code: 48 of 238,645 functions. Dead register copies (15 of 810 functions) show a value that was computed twice.
**29.14 Which home cell a small local gets, for reading it backwards.** Candidates are the cells of parameters that an
instruction reads as a plain operand in a block on every way (`MdmFlagUnsafeForStackPackParams` walks the parameters and drops
those it meets; argument passing 0x50d and the entry list 0x524 do not count, a base register of an address does not either);
if none is left over, the first cell BEHIND the homes of all parameters is taken. So:
(a) a local two or more cells behind the last parameter that is read shows parameters nobody reads (`np`);
(b) a local in the cell of a parameter that is only dereferenced or handed on shows a copy of that parameter first: the `this`
of an expanded member function (`rclow.Lift.plain`);
(c) a small object at the bottom of the local area although a home cell is free is the beginning of a larger object (`small`);
(d) cells the register saves skip (`MdmUsesOneParamHomeLocation` 1008fc00: a cell counts as used when any instruction still
refers to the parameter or to a symbol that shares its cell) belong to a variable that is stored and never read: in most cases
the NAMED result of an interlocked operation, which `CgiInterlocked` leaves as a dead store. No skipped cell = the result was used
in the test directly (`rclow.nameless`, `Lift.lone`).
Exact first texts with / without: (a) 6 / 0 of 6, (b) 82 / 76 of 353, (c) 32 / 0 of 52, (d) 72 / 44 of 199.
**29.15 A jump to the last callee proves scopes.** `call f; ret` becomes `jmp f` only when no own object whose address went away
is still in scope. The bytes hold the jump and such an object: its scope ended before the call, it stood in a block of its own
(`rcread.ended`).
**29.16 A returned call has the function's return type.** `return f(..)` where only calls and constants reach the return: the
callee's value is taken in the size the function returns, no conversion (`cret`): 36 / 0 of 42 exact.
**29.17 A returned value that a test settles.** `if (v == 0) .. return v;` puts the constant there again (`xor eax,eax`). The
bytes do not set it: the function returns nothing (`Lift.tested`).

## 30. Tests whose outcome the optimizer knows (assertions), and what a surviving one says about the source (2026-12-23)
Read in full: `GdfInsertAssertions` 100c0280, `GdfInsertAssertion` 100bf0f0, `HshCompareAssertion` 10164f30,
`HshGetAssertionOpcode` 10164f90. They run in front of the first sweep and again in front of the second.
**30.1 Where an assertion is made.**
- Behind every instruction that reads or writes through a pointer: `pointer != 0`. The pointer has to be a variable of the source
  (its symbol has a front-end symbol) or such a variable plus a constant; not when the instruction itself sets the variable
  (`p = p->next`), not for an address with an index.
- Behind a compare that is directly followed by its branch: the condition on the taken way, the opposite on the other one, each
  only when the block there has no other entrance. None when an operand is a temporary with a definition of its own (the value was
  just loaded or computed for the test) and none for two constants. Float compares only in the forms that are safe for NaN.
- Also behind the compiler's own form of `__assume` (opcode 0x58d).
**30.2 Where it holds.** Assertions are expressions of the available-expression analysis: they hold where every way brings them,
and an assignment to the variable ends them. A compare asks for the assertion with its own operands when the table is built.
**30.3 Inverse.** A test in the bytes whose outcome follows from 30.1 and 30.2 for the variable in that register cannot have been a
test of that variable. Two sources give it:
1. the value was written again (`if (o->list != 0) .. if (o->list != 0)`): its operand is a temporary, no assertion;
2. the tested variable is a COPY of a result variable with several sources: `r = 0; .. r = e; break; .. q = r; if (q != 0)`, the
   shape an inlined search function leaves (r inside the function, q in its caller).
Probes (hash lookup of an inlined find, 6 forms): one copy (`r = e` and `r = 0`, `if (r)`) loses the test, two copies keep it,
no matter whether r starts as 0 or gets its 0 at the end, with `break` or `goto`.
**30.4 Counts.** 19 of 806 development functions have such a test; 18 of them were not read before. With the inverse in the
straight text (`Lift.facts`, `vain`, `anew`, `found`; choice `vain`: "" again where possible, else the result variable; res; 0 =
left as it is) the rows that differ in structure drop in 14, rise in 3 (the search takes the other choice), stay in 2.

**30.5 Ways that still go through a test they know (2026-12-23).** Inverse of 20.1: a way P -> S on which S's compare has a known
outcome by the rules of 20.1 and which still goes through S in the bytes proves that S did not begin with that compare while the
routine looked at it. Three sources, in the order the lifter tries them (`Lift.kept`, `settled`):
1. **two tests of one condition** (`Lift.twins`): S compares two variables which ONE test sets, both constant on one way: begin
   and end of an array, `b = n ? p : 0; e = n ? p + n : 0; while (b != e)`. While the end of the first test is handled only `b`
   is known; the way from the first to the second test is redirected after S had been looked at. The inverse gives each variable a
   test of its own, constants first, the size and the pointer as memory expressions written again.
2. **the value was computed again** (`Lift.anew`, now for any definition that reaches the test and can be evaluated there): S
   began with a load.
3. **a copy in front with a second reader** (`Lift.copied`): `q = v; if (q ..) .. q ..`.
Counts: 31 of 810 development functions have such a way, 22 of them were not read before. Straight texts: 5 more exact, 13 more
with fewer differing rows, none with more. With the search 7 of the 17 functions tried became exact.

**30.6 More sources of a surviving known test (2026-12-23).**
4. **the two tests differ in signedness.** `GoptConstantFoldCompareBlk` accepts == / != for any type word, but then asks
   `Tuple::CmpLeafs` 100a2480 whether the operands are equal. Two registers of class signed and unsigned are equal there (same
   size, classes 1..4 count as one group), two constants are compared as 64-bit numbers: -1 of a signed compare and 0xffffffff
   of an unsigned one are DIFFERENT, while 0 or 5 are the same in both. So a surviving known == / != test against a NEGATIVE
   constant says: one of the two tests is signed, the other unsigned (the shape of every array find: the loop returns an int
   index, the caller keeps it as unsigned and compares with (unsigned)-1). Inverse: the later test gets the other signedness
   (`Lift.vain`, `flip`; choice `vain` = "" flipped, "new" the older sources, "res", "0").
5. **a flag in a loop condition.** `do { if (C) { v = K1; .. } else { rest } } while (v == K0 && E);` keeps the exit test behind the
   loop. It differs from `break` only in which predecessor of a shared return gets the copy; with the operands of && exchanged
   an extra test is visible.
6. **a known constant that is CONVERTED at a return** (`xor al,al` from a 4-byte 0) marks a copy of one shared return statement
   (FgEarlyTailDup): the lifter must not replace it by a constant of its own (`Lift.consts`).

**30.7 First arm in front of the branch.** `if (c) v = A; else v = B;`: the FIRST arm is moved in front of the branch, after shared
loads and addresses have been settled. An address computed in front of a branch while the other arm computes the same address
inside its memory operand (`lea rcx,[r8+18h] / jne / mov rcx,[r8+18h]`) comes from `if (c) v = p + 24; else v = *(p + 24);`, never
from `v = p + 24; if (!c) v = *v;`, which reads through the register. The small-array accessor (local buffer or heap pointer) has
this shape. The routine that moves the arm is not named yet.

## 31. C++ exception functions: what the tables say about the source (2026-12-23)
Handler `__CxxFrameHandler3`; all 4,010 functions with such tables carry the /EHsc flag, 407 have a try block; 7,769 cleanup or
catch funclets. Tables: unwind map (state -> next state, cleanup funclet), IP-to-state map (exact address of each state change),
try map. Funclets get the parent's frame in rdx; a cleanup that addresses home cell i of the parent works on parameter i.
**31.1 States are objects.** State k = "object k needs its destructor". In a constructor state k begins behind the construction of
subobject k and all states end together at the end; in a destructor the function starts in the highest state and each state ends in
FRONT of the call of the subobject's destructor. Base and member give the same code. A `nop` separates a call from a state change
that directly follows it. The instruction scheduler does not run in these functions.
**31.2 A state change is a barrier.** The optimizer shares and forwards no load across it and drops no dead store there. States in
which nothing can throw are removed from the tables, but the barrier stays visible (hidden states).
**31.3 (old) Source forms** (rc/rcobj.py writes them, rc/rceh.py reads the tables): members / bases with destructors;
`new T(args)` whose cleanup calls operator delete on the unfinished object; a constructor whose own state ends early = a base with
an expanded constructor; deleting destructors; an object returned by value: flag cell set to 0 at the start (nobody has built the
result yet) and to 1 at the exact END of the construction of the result, so stores in front of that point are its expanded
constructor and a call right in front of it is an external one; a call whose returned pointer is used = result by value in a
temporary.
**31.4 Parameter bound.** A local variable or a cell only the cleanups use can sit in home cell i only when the function has fewer
than i+1 parameters or never reads register i: upper bound for the number of parameters (`Lift.most`).
**31.5 Adjustor thunks** (1,790 functions, 0.75 % of the game): `sub rcx,n; jmp f` = the function is virtual in two bases of
its class; text by `rceh.thunk`, 8 of 8 tried exact.
**31.6 (old) Counts.** 100 random functions with cleanups and no try block, straight texts without search: flat text 0 exact, with classes 36.
Forms still missing: local objects whose destructor is expanded in the main path, temporaries returned by value, class
parameters by value, functions with try blocks (together about 0.4 % of the game).

**The following blocks (31.3, 31.6 .. 31.12) are the work of agent exc, 2026-12-23, merged; every rule has a switch `RCOBJ_<name>=0`; they replace
the older 31.3 and 31.6 above.**

### 31.3 What decides whether a state stands in the tables

Order in the back end: `dop2_InitialOptsAndSetup` 100961b0 calls `EhStateNumbering` 1010a020 (states get numbers) and then
`EhSynchronousCleanup` 100996c0, behind the inliner and in front of every folding of constants.

* `EhSyncWalk` 10097d20 goes through the list with a stack of open states. A call whose callee may throw marks ALL states that are
  open at that place. These do not mark: a callee with the nothrow attribute (the front end gives it to `extern "C"` functions under /EHsc), a
  callee that was compiled before and cannot throw (bottom-up information, used only when reading it is deterministic), and every call
  inside the expansion of an inlined function of these two kinds. With the function's flag 0x20 (synchronous model, meaning taken from the
  context) off, every tuple that may trap marks the states (`EhMarkLiveStates`).
* `EhSyncCheckDead` 10098880 looks at the mark when the state ends; `EhSyncCleanDtor` 10098b90 takes unmarked states out. The place of
  the state change stays a barrier (31.2).

**So: a state is in the tables exactly when, at the start of the optimizer, it held a call that may throw.** Two uses:
a state in the tables that holds NO call in the final code held one that was folded away later (rule `ghost`), and an object without a
state may still have a destructor: nothing in its scope could throw. A callee declared `extern "C"` never marks: called functions
have to be declared with C++ linkage in the text (`rcbatch`).

`ItfProcessFunclet` 10191810: the set of places the piece of a state can read is built once and added to the sources of every call in the
state, the sets of the outer states included. That is why stores into such places survive in front of a call and only there.

### 31.6 Pieces: the comparison

A piece has no text of its own: `rceh.owner(addr)` gives the function, `rcread.start / lifted / one` lift that one, `rcbatch.run` compiles its
text and takes the code of the piece out of the object file: unwind info of `rt_fn` -> handler data -> unwind map entry `s` (cleanup) or
try map / handler `h` (catch), followed through the relocations, never through symbol numbers. `rceh.pieces()` = the piece's place in its
function's own tables. Names for the comparison: a compiler-made destructor or delete of a class of `rcobj` stands for the address in the class name
(`.._D<addr>`, `.._X<addr>`, `rccmp._ROLE`).

### 31.7 Cells of the compiler in the frame (`rcfn._states`, `_aliases`, `_cookie`; `rceh.cells`, `pins`, `homes`, `taken`)

State word (-2, stored once), result flag, one cell per address a piece reads, cookie. They are found through every register that holds
a copy of rsp (r11 or rax of the prologue, rbp): the copy is followed through the flow graph until a call or a new value destroys it. Their stores are
taken out of the list, the cells are walls for the objects of the frame. Marks left in the text: `FUN_e001+s()` state change, `FUN_e801()` result
complete, `FUN_eaNN(p)` address stored into the NN-th cell a piece reads.
The area is given out by ascending size (section 9). An object of which only the address is used, right in front of such a cell or in a home cell, is
therefore 1 byte: an empty class (allocator tag).
The home of a parameter that lives in a register is given to the first variable that needs a cell.

### 31.8 Rules (functions with tables, sample of 400, seed 7; `rules.py`, `lifts.py`)

394 of the 400 functions can be lifted, 256 exact. "changed" = the text differs when the rule is off; the rows of `RCOBJ_<rule>=0` against all rules on.

| rule | changed | exact with / without | fewer / more rows | what it undoes |
|---|---|---|---|---|
| `result` | 58 | 58 / 0 | 58 / 0 | object returned by value, built or named next to temporaries |
| `dtor` | 41 | 22 / 0 | 41 / 0 | destructor expanded in the main path, called out of line in the piece |
| `built` | 28 | 18 / 2 | 26 / 0 | object reached through a pointer: constructor or destructor expanded |
| `try` | 25 | 12 / 0 | 25 / 0 | `try {..} catch (...) {.. throw;}` |
| `vnew` | 18 | 18 / 9 | 9 / 0 | `new` as a statement of a function without a value |
| `ghost` | 17 | 17 / 4 | 13 / 0 | state that holds no call in the final code |
| `pinobj` | 14 | 11 / 0 | 14 / 0 | constructor of a frame object expanded, its address in a cell |
| `part` | 11 | 5 / 0 | 10 / 1 | base or member complete first, then the whole object |
| `glob` | 10 | 10 / 0 | 10 / 0 | constructor / destructor of a global object |
| `home` | 10 | 8 / 0 | 10 / 0 | the parameter itself lives in its home |
| `nested` | 9 | 9 / 0 | 9 / 0 | `v = new (p) C(..); f(&T(v))` |
| `param` | 9 | 8 / 2 | 7 / 0 | class parameters taken by value |
| `split` | 8 | 3 / 0 | 5 / 0 | halves of one variable |
| `novalue` | 7 | 6 / 0 | 7 / 0 | second attempt: the function returns nothing |
| `vol` | 7 | 7 / 0 | 7 / 0 | an object with a state is not `volatile` |
| `classes` | 4 | 3 / 0 | 4 / 0 | iterator class by value in a function with a try block |
| `alive` 3, `ctor` 2, `again` 1, `hidden` 1, `place` 1 | 8 | 5 / 0 | 8 / 0 | see below |
| lifter, 200 functions: `pin` | 22 | 130 / 115 | 22 / 0 | address stored into a cell a piece reads |
| `gs` | 14 | 130 / 127 | 13 / 1 | instructions of the cookie check |
| `fork` | 7 | 130 / 125 | 7 / 0 | two calls whose equal tails were joined |
| `undef` | 5 | 130 / 127 | 5 / 0 | arguments a prototype has too many |
| `pair` | 5 | 130 / 129 | 5 / 0 | `if (p->f) p->f(p->x)` |

`dtor`. The piece calls the out-of-line destructor; its lifted body (`rcdtor.body`) is looked for behind the state and at every way out of the scope
and becomes the inline destructor of the class. Differences between the two copies: values known in the main path (tests folded, stores to a dying object
gone); one more level inlined in the out-of-line copy (`Body.back`); an imported empty function called only there (`Body.drop`, 0x142c176f8 = the container
base of the library).
`result` (flag cell). What stands in front of the store of the flag builds the result, what stands behind uses it by name or destroys temporaries. The call's rax
used as the address of the object = a temporary, `lea` of the cell again = a named object. The flag store itself is dead when nothing behind it can throw.
`vnew`. `new` as a statement of a function without a value: the pointer left in rax is a by-product. A null value set in front of the test belongs to the else arm.
`ghost`. A class with an `s8` member that is 0 and a destructor `if (f) ((void(*)())f)();`: folded behind `EhSynchronousCleanup`, the state stays (0x1425fdd10, 42 B).
`glob`. Piece `lea rcx,[g]; (add rcx,k;) jmp ~Base`: `((T*)&g)->~T();` in an exit function, `((T*)&g)->T::T(args);` + `atexit` in a start-up function. The explicit constructor
call, not placement new: placement new keeps the address in a cell.
`part`. Two states of one place side by side: first a base or member at offset 0 is complete, then the whole object.
`ctor`. Calls between the first store into an object and the start of its state belong to its expanded constructor.
`built` / `pinobj`. The address the piece loads is that of the object: destroyed behind the state = `((T*)p)->~T();`, otherwise it is under construction =
`((K*)p)->K::K(args);`. With the address of a frame object the pointer has to be a VARIABLE (`p = (P)&v; ((K*)p)->K::K(..)`): with the address
written in place the cell for the piece is missing.
`param`. **A class parameter taken by value is destroyed by the function itself**: outermost state, entered before anything is called, its cell is the home of the
parameter (filled in front of the prologue) or its place on the stack, and the destructor (called or expanded) stands behind the state, in front of the return
only. Several such parameters: the last one has the outermost state. The value left by the destructor's last call is no return value. For parameter 0
the same bytes are a member function; that reading comes first. All 126 functions of the game with K > 0: 62 exact (0 without), 3 fewer rows, 0 lost;
41 of the others fail at overlapping objects (31.10). Name clash: `rclow` has an option `byval` for small structs (35.2); this switch is `RCOBJ_param`.
`classes`. In a function with a try block a parameter whose home is filled in front of the prologue, that no piece reads and that the function steps is a class of one
pointer taken by value (iterator): such an object is not kept in a register for the whole function where an exception may pass.
`home` / `split` / `alive`. The parameter itself is stepped, not a copy; moves between two halves of a variable made by the allocator are taken out.
`unused`. An unused declared parameter keeps its home cell; a cell of the compiler above empty homes tells how many there are. Try functions: 82 exact with it, 76 without; no text of the 400 changes.
`fork` (`rcjoin.py`). A diamond whose two arms only load the same argument registers (constant, register, address of a frame object) did not exist in front of register allocation, because
`SsaSearchCmovs` would have made a conditional move of it: two calls, whose equal tails `FgTryTailMerge` joined.
`undef` (`rclow.defined`). The last arguments of a known prototype that lie in registers another call has destroyed on one way to the call: the prototype has too many.

### 31.9 try blocks

Region of a state without a piece whose number is the low state of a try. 204 handlers in 22 forms, all but about 6 are `catch (...)`, about 196 end
with the rethrow (`FUN_142937684(0, 0)` = `throw;`). The handler is lifted as a function whose second parameter is the frame of the parent: `frame + N` is the variable of the
parent whose value is stored into that cell. A cell that keeps an OLDER value of a variable is a variable of its own (the start of the range that is
destroyed again). `if (c) { x = V; do {..} while (c); }` in a handler is `while (c)`.
Not written: handlers of a type (5 functions), handlers that return (1).
All 203 functions with try blocks: 82 exact, 102 of the 184 catch pieces of the functions that can be lifted.

### 31.10 Open forms, counted over the whole game (functions; 3,806 with tables)

* **An object outlives a temporary it was built with**: states i (temporary, to t), j (object, to i), k (the same object, to t): 205. A base or member whose constructor takes a
  temporary 57 + 28 (0x142656110: `D(..) : m0(this, 1, text(T(a, b)), ..)`), a local initialised with one 56 + 14 (0x14257e380), pieces with a body of their own 27 + 11. It is
  behind "object used outside of its scope", the most frequent reason left (19 of 400).
* Member of a frame object under construction (`add rcx,N` in the piece) about 90; static locals (`guard &= ~1` in the piece) 4; imported destructors 4 (need a dllimport class).
* An object the frame partition has cut into several variables (the destructor reads behind the first one; closure objects, 0x1425c7470): refused.
* 0 shared between a test and the null value of a new expression (0x1425e2cd0).
* Reader outside of the exception forms: `mov eax,[p]; and al,3; cmp al,1` is a 4-byte load, the text gives a byte load (0x14148a470, 0x141486cc0); loop
  pointers based at a field (0x142681450 and three more, 7 rows each); `mulhi` cannot be lifted (20 of the 203 functions with try).

### 31.11 Measured

Start state of the copy against the final state, same functions, one run each (seed 7 / 31):

| sample | start | end | lost |
|---|---|---|---|
| 400 functions with tables, 24-900 B | 118 (29.5 %) | 256 (64.0 %) | 0; 12 of the inexact ones have more rows (up to 15) |
| 300 pieces | 0 | 215 (71.7 %) | - ; 55 have no code to compare because the parent could not be raised |
| 2,000 random functions | 1,187 (59.4 %) | 1,212 (60.6 %) | 0 |
| - of these plain 1,953 | 1,181 | 1,184 | 0; 3 inexact ones with a cookie have more rows |
| - with tables 33 | 6 | 16 | 0 |
| - pieces 14 | 0 | 12 | - |
| 126 functions with a class parameter by value (K > 0) | 0 | 62 | 0 |

Reasons left in the 400: raised but not exact 79 (25 of them within 8 rows), object used outside of its scope 19, form body 8, cannot be lifted 6, object without a
name 5, value set in an expanded body 5, constructor of an object 3, 14 reasons with one or two functions each (19 functions).

Not explained: 0x1426a6770 (147 B) is exact when it is lifted and compiled alone, and has 11 rows inside the run over all 203 functions with try (its text after lifting the 151 functions in front of
it is the same as alone): something outlives a function in that process. It is counted as not exact above.

### 31.12 Meeting the newer rules of the main tree (trial merge of 14:52, `run/x/merge.py` -> `snap/m1`)

Four text conflicts: in `rcfn`, `rclow` and `rcread` both sides add at the same place (keep both), in `rcbatch` one expression (`(?:T_@)` -> `(?:[TQ]_@)` in the newer form of the main tree).
`rcfork.py` stays the old tool, the new module is `rcjoin.py`. Two rules meet:
* option `pred` (`straight`: a test at the top without a copy went through a variable) must leave loops alone that hold a state change: of the 64 loops in functions with tables that are closed by a jump and
  tested at the top 52 hold one, and the plain `while` is exact for them (0x1425efab0, 0x1426d1510, 0x1414853d0, 0x141485460, 0x1426a6770). `LgDontDupLoopTest` 100483b0
  refuses test blocks with a tuple of kind 0x15 and operation 0x555; that this is the state change is not checked.
* `outgoing` takes a lone `mov dword ptr [rsp+0x20], 0` for a fifth argument; in a function that returns an object it is the result flag nobody reads (0x1426c02e0).

| | main tree alone | with this block |
|---|---|---|
| 400 functions with tables | 129 | 257 (nothing lost against the copy) |
| 300 pieces | not measured (0 of the 14 in the random sample) | 223 |
| 2,000 random functions | 1,230 (61.5 %) | 1,255 (62.8 %), 0 lost (state before the `pred` limit was widened from the first block to the whole loop) |
| 203 functions with try: exact / catch pieces exact | not measured | 82 / 145 of 193 |

## 32. Switches, memory reached by pointers, own objects behind a pointer, what is known about a callee (2026-12-23)

**32.1 Switch lowering** (read in full). It happens while the front end's stream is read, so the first list already holds the
lowered form. `SwGenSwitch` 101655d0: `SwNoDefault` 10165830 (default = `__assume(0)`), `SwTidyCases` 10165660 (neighbouring
values with one target become a range; a case is dropped when its target is the default, or its block starts with a plain jump to the
default's label or to where the default jumps), `SwChooseMethod` 10165880.
- `SwNumCases` 10165ad0 counts compares (single value 1, range 2). `SwSelectType` 10165a40, table 0x10016360: speed (6, 4, 3, 255),
  size (10, 4, 3, 0). Fewer than 6 compares (size: 10): linear search. Otherwise operand <= 8 bytes and (max - min < 255 or
  <= 4 * compares): jump table. Else binary split (`SwBinarySearch` 10167360: `cmp x,C; jg upper; je target`, both halves again
  through the choice). For size the table is taken only when it is smaller than the linear search.
- Linear search: `SwMdDoCmpAsSub` 10165bb0 (optimizer on, operand <= 8 bytes, single ascending values >= 0; score 1 per difference of 1,
  + 3 per value outside imm8 whose difference fits imm8). Score > 0: one switch tuple 0x550, lowered by `SwMdLowerSubSwitch` 10155690
  to the subtract chain (`dec` / `sub t,diff`, `je case`, the last `sub` becomes `cmp`). Score 0: plain compares (range `cmp x,lo; jl
  default; cmp x,hi; jle target`).
- Consequences for reading: a subtract chain shows EVERY case of the source, also those that lead to the default or to the place of the
  value before (they had statements or labels of their own); a dead `dec / sub / cmp` behind the last jump is one more case whose
  body equals the default. Arc order: default side first, then the cases from last to first (`FgCaseArcs` 101a6050 + §22.3).
- Counts: subtract chains 0.64 % of the functions, jump tables 0.36 %, any switch 1.01 % (over 900 B 16 %).
**32.2 Range tests.** `GoptRangeCmpFold` 10155b40 joins `x >= a && x <= b` to `(unsigned)(x - a) <= b - a`. `add r,-C; cmp; ja` 0.18 %,
`lea r,[s-C]` 0.36 %, `sub r,C` 0.08 % of the functions; by §18 `add r,-C` means a named variable with two uses.
**32.3 Variadic callees.** A double for `...` travels in the xmm register AND the integer register of its place. A function is variadic
when its prologue stores r_j..r9 to the home cells and it takes the address of home cell j (122 functions; 3,947 call sites in 1 % of the
functions; table `data/variadic.json`). The number of fixed parameters is not visible at a call site.
**32.4 What a pointer may reach** (`ComputeReachesAndAliases` 101ca080; every line probed, `al1.cpp`, `al2.cpp`). Independent of the order
of the statements:
- a parameter reaches everything except the function's own objects;
- the address of an object or global, with any index, reaches only that object;
- a pointer loaded from memory or returned by a call reaches also every own object whose address leaves the function anywhere
  (passed to a call, stored to memory, handed over inside a struct), even when that happens later;
- an 8-byte number loaded from memory and added to a parameter makes the address unknown as well;
- a variable reaches the union of what its definitions reach;
- a call changes only own objects whose address leaves the function.
The reader's model is `rc/rcmem.py` (`Ctx.reach`).
**32.5 An own object written through a pointer variable** (`this` of an inlined member function). The address takes the pointer's place
behind the first round of single-use joining, so what was stored through it and read again stays apart: two bit fields set one after
the other keep `and x,mask` + `bts x,31`, while the same two statements on the object itself fold to one constant. Text form:
`p = &obj; *p = *p & C1; *p = *p | C2;` (rclow.bits, rcread `via`). 0.37 % of the functions hold the pair.
**32.6 Partial availability.** A named place (own object, global) whose value stands in a register on one way to a join and was changed on
the other is read again only at the end of the changed way; the source reads it once behind the join. Not done for places
reached by a pointer (those are read again at the join). Inverse: `Lift.partial` (probe `pre1.cpp`).
**32.7 What the compiler knows about a callee whose body stands in the same file.** Without /GL too: the file's functions are compiled
callees first (`CgBuildCallGraph` 10115bb0, `CgBottomUpOrder` 10136260; the callee may stand below the caller), and each leaves a
record (`BottomUpInformation`, made by `ItfFuncInterf2` 1004fff0 / `ItfSummarizeFuncInterf` 1004f680, read by `ItfBuildCallInterf`
100d0d40): no unknown kills / references, globals changed / read, memory changed / read behind which parameters, parameters
that do not leave the callee, parameters returned, no throw, no return, only repeatable intrinsics. Templates, inline functions and
member functions count as well. Not for a call to the function itself. Probed effects (`know1..3.cpp`):
- a value read from memory survives the call when the callee changes nothing it could be; an own object handed to such a callee has not
  left the function;
- two equal calls of a callee without effects become one, an unused one disappears, and such a call may move behind a later call
  (`Tuple::CallSideEffectCardinality` 10181420 = 0);
- a `static` callee's killed registers are known: values stay in volatile registers across the call (4,000 random functions: at most 5
  cases, so nearly everything in the game has external linkage);
- unread parameters are still passed.
`__declspec(noalias)` on a declaration gives the memory part for a callee in another file (`ItfBuildNoAliasCallInterf`).
**32.8 Objects in different arms.** `StackPack` (§9) joins an object to an existing cell when their lifetimes are apart and size <= 2 *
cell size: two objects of similar size at different cells had overlapping scopes (rcread `scope`).

## 33. What a register that was passed over says about the source (agent reg, 2026-12-23; merged)
`NColDeterminePhysregAvail` (10069570) takes, for a value without a partner, the first free register of rax rcx rdx (used
callee-saved ones) r8 r9 r10 r11. NColor runs before Schedule. So a value in a LATER register proves that the earlier one was busy, or
set aside, over the value's whole life in the order in front of the scheduler. What may excuse a passed register:
- the value has a partner (copied to or from a register, argument of a call, shift count, base of a `lea`);
- the passed register lies in the preference window of another value (15 tuple NUMBERS around the copy; placeholder tuples count);
- it had been free for less than one tuple (3 for float).
`rclow`: `chosen` (load or address filled by free choice), `window`, `passed` (argument on some way), `gone`, `chain`, `livein`.

**33.1 The value in rax is returned** (`skipsrax`, option `keep`). Behind the last instruction that touches rax, on a way to a
return, a load or an address was put into rcx, rdx, .. ; or the value was copied out of eax (`mov ecx, eax`, not directly behind the call)
although nothing reads eax any more: rax was still live, so the function returns what lies in it (the result of the last call,
mostly) and is not void. Pairs void / returned compiled: 0x1407f7df0 5 -> 0 rows, 0x140b299b0 5 -> 0 (the copy), 0x141714fc0 4 -> 0.
Traps: a load of an argument for a call on another way is no free choice (`passed`); a copy into eax within 16 instructions behind
may have set rax aside. 8,000 random functions: 104 changed, 76 exact with, 2 without, none lost.

**33.2 The returned variable had its constant early** (`early`). The same sign in front of the `xor al,al` / `mov al,1` of a return: the
result variable was set further up. Text: `r = c;` at the top, other values assigned on the way, one return (rcalt.result). Trap: with a
call behind the assignment the variable would have needed a callee-saved register, so only the stretch behind the last call counts.
0x1407bbac0 6 -> 0 rows, 0x141b49050 6 -> 0, 0x141b1fc00 28 -> 0. A copy out of rax up to 18 instructions in front on any way excuses the
register as well (`behind`). 8,000 random functions: 22 changed, 13 exact with, 6 without, none lost.

**33.3 An argument that is only handed on** (`stay`; passes, sits). In front of an indirect call or a call without a known
prototype: the call target or another value lies behind an argument register that nothing reads any more (`mov r8,[rcx]; call [r8+8]`
with rdx = a1 untouched): that register is an argument of the call. Same for a value that sits in rdx from the start although rax was free
(`and edx, ~3; lock ..; call`). 0x141a2c340 2 -> 0 rows, 0x14212b000 and 0x1422e4ea0 3 -> 0. Extends 29.2 (untouched parameters).

**33.4 A store of 0 in front of the store of a table address** (`zero`). `xor edx,edx` for the zeros while `lea rax,[table]; mov [p],rax`
is the only other use of rax: both lived together; a 0 first used behind the store of the address would have found rax free. So a store of
0 stands first in the source. 0x1425a6070 8 -> 0 rows.

**33.5 Value or address loaded first** (`rank`; NColPrioritizeCandidates 10184d70). In `mov [p+c], v` with p and v loaded for this store
alone both lives end together; the shorter one is served first, so the one loaded LAST has the earlier register. The compiler loads the
address first, then a value that is a plain place in memory. v in the later register: v was loaded first, it stood in a variable.
0x1425fe820 3 -> 0 rows (naming the address instead: still 3).

**33.6 Struct copy against member copies: not decided by the bytes** (axis `whole`, rcwhole.every). A struct copy (LoMBAssign 10045f80)
leaves 2 placeholder tuples (op 0x577) behind, so the preference window of a call result in front of it ends one member earlier and a later
piece gets rax in place of rcx (0x1400d7fe0: 45 against 47 tuples, 2 -> 0 rows). Taking the struct copy always: 7 functions won, 6
lost (4,000 functions). "The pieces change from rcx to rax" does not separate the two (1 won, 2 lost with the change). Both are tried.

**33.7 rcreg.py**: `rcreg.py ADDR [k=v ..] [all]` compiles the first text with the recorder, aligns it with the game's code and
names the first decision of the allocator that differs. Later differences are consequences. Letting the search try the changes at
the root's two lifetimes first (`rcread.focus`, RC_FOCUS=1) brought nothing: 64 functions, 44 exact against 45, 219 s against 189 s.
Off.

**33.8 Callee-saved registers in another order: an object** (`rcread.directed`, RC_REG=0 switches it off). The root loses its register to
a lifetime y that the game served first and ours later. When y is a variable, making it a one-member object (a smart pointer) gives it
the higher rank: 67 functions of this class, y is a variable in 50, exact with this one change in 34, fewer rows in 42; making the root
itself an object: exact in 0. Tried once behind the axes (up to 3 decisions one after the other). When y is a parameter (12 of 67) the
reason is open.

**33.9 What it brings.** 64 functions of the class (seed 11; some of them were used to find the rules): exact before any search 12 -> 22, none
worse. The whole reader with 4 s per function solves 45 of 64 with and without, 182 s against 178 s: its search found the same changes
already. The gain is in the first text (8,000 random functions: 33.1 +74 exact, 33.2 +7, 33.3 +3, 33.4 +2, 33.5 0). 33.6 is kept only
when it settles the function; as a start for the search it hid the way for 0x14026f9b0.

Corrections: §6 "15 tuples" are tuple numbers, placeholders count. 29.8 "a store's value before its address" does not hold for a value that
is a plain place in memory (address first, 33.5). The class "registers" of missclass.py holds mostly other things, see the census.

## 34. Loops, early exits, registers saved in vain: read and inverted 2026-12-23 (lead)

**34.0 Loops the optimizer leaves as they are written.** `LgFindLoops` 10072360 asks `LgFindTryInLoop` 10197380 for every loop when the
function's flags +0xe4 have a bit of 0x4800000 (exception states). It walks the loop's blocks: a tuple of op 0x54b, 0x54d, 0x54f, 0x551 or
0x578, or a definition of a register with flag 0x2000 (or a symbol with bit 0 of byte +10), i.e. a change of the exception state, sets bit 2
of the loop's flags +0x4c; `LgFindLoops` then sets bit 0 on this loop and on every loop around it (bit 0 is also the mark of a loop with more
than one entry). Such a loop keeps its test at the top (`LgZtripTest1` 100496c0 returns at once), gets no landing or sink pad
(10106440, 10106ae0), no unrolling (`LurClassifyLoop` 10088700), and `GoptOptimizeLoopHelper` 1015c4c0 does no code motion, no induction variables,
no strength reduction, no scalar replacement. Recorded on 0x1414853d0 (`ztrip.py`): the loop with the state change has flags 5, the catch
block's loop without one has 0 and is turned round. *Inverse* (`rclow.Lift.barred`): a loop that holds a state change is printed exactly as the
bytes have it: test at the top, no index recovered, no field promoted.

**34.1 When a loop's test is copied in front of the loop** (`LgZtripTest1` 100496c0). The loop must be closed by ONE unconditional jump
from its tail block to its head. `LgHasZtripTest` 1004a810: the head block ends in a conditional branch whose TAKEN target lies outside
the loop, directly in the parent loop (anywhere when there is no parent). `LgUsefulZtripTest` 10102a90: not when the body is empty (then
`FgJumpInvert`), nor when the tail holds only the jump and all blocks between are bare conditional branches. `LgDontDupLoopTest`
100483b0: not when the head holds the call tuple with id 0xde or a tuple 0x555 of kind 0x15, nor when the body does not follow the test and
the exit block is itself a loop's first block (`LgIsLoopBody` 101a97c0). The SIZE of the test plays no part.

**34.2 A loop still closed by a plain `jmp` with its test at the top** (1.1 % of the functions) therefore had a first block that did not leave
the loop: the whole condition went through a variable, `while (it.valid())` with an expanded function `if (..) return true; return
false;`. The first branch leads to `b = 0` INSIDE the loop, so nothing is copied; jump threading removes the variable later.
`Rows.straight` marks such loops, `predicate` writes `while (1) { if (A && B) { b = 1; } else { b = 0; } if (!b) break;`. It must be the
`if / else` form for a single test: `bool b = A;`, `A ? 1 : 0` and the plain condition are all rotated (probe on 0x14075f600: 0 rows against
8 to 13). 13 spellings of a loop with two tests (0x140b44da0): only the variable stays unrotated. Of 86 functions 5 were exact before, 24
after (option `pred`). A join further up reached by a jump back is no loop (cold block at the end): not marked.

**34.3 A test whose outcome is known and that is still there** (option `thr`, `Lift.still`). The hash-table loops test the table pointer a
second time behind the first `if`. Nested inside the first `if` the test is removed (it is dominated by the way on which the outcome is known);
standing BEHIND it the block is a join when the assertions are applied, and jump threading takes the other way past it afterwards. So a
surviving test that an earlier one settles on every way left to it stood behind the block of the first: the ways round it lead to it
again. 14 functions of the hash-table family 5..25 -> 0 rows.

**34.4 Strength reduction** (`LoptStrengthReduce` 1015e900, up to 32 rounds). `LoptFindCandidates` collects operation(induction variable,
region constant), conversions included; each becomes a new variable (`LoptMakeIVorRC` 1015e210); `LoptInsertIVUpdates` 1015e410 puts its start
into the landing pad through `LoptGenExpression` 100cd090 as ONE ASSIGNMENT PER STEP of the chain, and its step behind each step of the parent.
So `lea r,[i*k]` without a base, or a separate `mov r32,r32`, in front of a loop is an address computed in the loop from the counter. Option `idx`:
an address stepped next to a counter that goes up by one, once, at the top level of the loop, whose start holds the counter and
stands between the loop's test and the loop, is written at the loop's top. 8,000 functions: changed 277, exact with 43 / without 9, fewer 37,
more 3, none lost. For counters that go DOWN or start at a constant the index form is wrong more often than right: left alone.

**34.5 Scalar replacement** (`LoptScalarReplace` 1015a0d0; corrects gopt.md 6.7). A place with a region-constant address that the loop only
reads and writes by plain loads and stores of one shape, at least one of them on every way through the loop, is kept in a new variable R: load
in the landing pad, `R = value` at each store. `ItfWithOperandInRange` then decides about the store: something else in the loop may WRITE the
place: no replacement; something else may READ it (a load through another pointer is enough): `place = R` STAYS in the loop behind each
`R = value`; nothing does: one store behind the loop. Inverse (option `rep`, `Lift.promoted`): a loop register that is loaded from
the place in front of the loop, set by a COPY of a value that is used on its own as well, and stored to the place right there is the place itself,
read again wherever the register or the value is read behind the store. The copy is the mark; a variable of the source is one register
(probe idx1.cpp: `t->last = (t->last - 1) & m; .. d[t->last]` against `i = ..; t->last = i; .. d[i]`). The scheduler may
have put the store behind other uses: it goes back next to the copy first. 24 of 8,000 functions: 13 -> 2 rows (0 with `ret=value`) or exact.

**34.6 The entry test in front of the prologue** (`MdmEarlyExits` 10252c60, called at the very end from `dop2_CodegenFinish` 10091c90, behind
`LateGlobalOptimize`). Conditions: frame register rsp; more than one instruction in the prologue; a conditional branch within 8 tuples
behind the prologue marker; no call, marker or label on the way; it leads straight to the epilogue; the tuple in front of the
branch is its compare, whose operands are constants or registers that nothing in front of it writes or reads. The prologue and all
that stands between it and the branch then go BEHIND the branch, which gets its own `repz ret`. Backwards: up to 8 tuples behind such a test may
have stood in front of it in the source; a callee-saved register saved there although all its uses are behind the test was defined in front.

**34.7 A register saved and never used** (`NColCanRecalc` 1009ae10 writes `pointer + C` out again at each use): §33 / copy kep N.1 has the
rule in the lifter; `rc/rcsub.py` tries the member object's range in the search (which accesses go through the pointer is not
in the bytes: no order rule is better than half). 220 missed functions: 61 exact with this one change.

**34.8 What is left in rax.** Statistic over 3,529 functions with a debug record (`retstat.py`): a value made for the returns alone on every way:
returns a value 1,090 / void 311; the result of a call left there on every way 90 / 253; a value also read by others 40 / 390; the old value of
an atomic exchange 1 / 36. A scratch register other than rax used while rax holds something is NO proof of a value on its own (value 10,
void 70): the preferences of the allocator have to be excused first, see §33.1.

## 35. Calls in front of the return, and what the outgoing argument area shows

**35.1 When a last call becomes a jump** (`LoFinalTryCallRetToJmp` 1016cba0, run at every epilogue marker by `LoFinalRunAtEnd`
100e0760; decision `LoCheckCallRetToJmp` 1016cfe0). In front of the epilogue only restores of saved registers and marker tuples may
stand, then the call. Conditions: the arguments need at most 0x20 bytes, or the caller's own parameter area is large enough and every
stack argument is dead or is the caller's parameter of the same place (`ArgumentIsSameSlotParameter` 1016dad0, `MscParamIsDead`); behind
the call nothing but writes of saved registers and rsp; and **no points-to operand of the call (destination or source list) holds a
symbol of kind 3, 4, 5 or 6: a temporary, local or parameter of this function**, i.e. the callee cannot reach an object that dies with
the frame.

**35.2 A small struct passed by value keeps every call a call.** A parameter of class type (1, 2, 4 or 8 bytes, an empty tag class too)
is address-taken from the start, so it is in the points-to set of every unknown callee: probes `tail1.cpp` a1 .. a8, b1, c2, c3: the last
call stays `call F; add rsp, N; ret`, even when the parameter is never read. Scalars whose address goes through inline functions, a local
struct handed on by value and a tag temporary do not have this effect (b2 .. b5, a3, c1, a7). Recorded signatures (all functions with a
debug record, no frame address): small struct 72 calls against 9 jumps.
Second mark of such a parameter: stored to its home cell in front of the prologue and read back behind a store through a pointer.
*Inverse* (`rclow.stays` / `byvalue`, option `byval`): a call directly in front of the epilogue with none of the reasons of 35.1 in sight
makes one parameter a struct passed by value: the homed one that is read back, else one nobody reads, else one more behind the last
(it changes no other code). Not from the bytes: WHICH parameter it is.
*When the call proves nothing* (read in 1016cba0 / 1016cfe0, probes `shex.cpp` e1 .. e9, s1 .. s6):
- **A way joins behind the epilogue marker** (label at a `pop` or at `ret`, as in shrink-wrapped functions): the search for the return
  meets a label tuple and gives up, the call stays (e7).
- **A way joins between the call and the marker** (label at a restoring `mov` or at `add rsp`): the exit is shared. The routine adds up
  the bytes from behind the call to the end of `ret`, minus 4 when the frame is the argument area alone. Shorter than 8: the exit is
  COPIED behind the call and the call becomes a jump (e1: 1 byte, e2: 6); 8 or more: the call stays (e3: 11). The copy is made only
  when the function is built for speed (state +0xdd08, bit 23 of the option word, `MscProcessPragstat` 10189b30); under /Os a shared
  exit always keeps the call (s1, s2, s6). 4,984 functions of the game are built for size (kit list).
- **Cleanup and catch pieces** (`EhMakeFunclet` 100457c0 sets +0xe4 bit 0x80000): no jump when an instruction of the piece's last block writes register 3 (rdx,
  in which the parent's frame arrives; numbers as in `rcil.regname`): a cleanup call with one argument is `lea rcx,[rdx+N]; jmp F`, one with
  two arguments (placement delete) keeps `push rbp; sub rsp,20h; mov rbp,rdx; ..; call F` (probe `fun3.cpp`).
Before these three conditions the mark fired in 242 of 8,000 functions, 105 of them exact without it.

**35.3 A conditional jump to another function.** When every call became a jump, `TryRemoveArgumentAreaFromStackFrame` 1016d6d0 takes the
argument area away (`StackHasOnlyArgumentArea` 1016d920, no call left, rsp used by nothing else) and runs `FgFixInvertedBranches` 100b4140
at each removed `add rsp`: a branch over nothing but a jump is turned round and takes the jump's target. So `jcc F` = `if (C) return F(..);`
with all arguments in place already, THE CALL ARM DIRECTLY BEHIND THE BRANCH. Probes e1, e3, e4, e8 (`if (i) return h(i); return 0;`,
`i ? h(i) : 0`, result variable, `if (i) n(); else ..`) give `jne h`; e2, e5, e7, e9 (the other arm first) give `jne L .. L: jmp h`.
*Inverse* (`rcfn._conditional`): the six bytes of the branch are read as an inverted branch over a jump. 0.28 % of all functions.

**35.4 Fifth and later arguments a callee does not show** (forwarding thunks, callees that never read them, calls through pointers). The
argument area is the lowest part of the frame, and stores nobody reads do not survive the optimizer: a store below every place that is
read or pointed to, made on every way to a call behind the last call before it, is an argument of that call, and the register arguments
in front of it exist too. *Inverse* (`rclow.outgoing`, option `out`): 64 of 8,000 functions change, 27 exact with it, 13 without, none lost.

## 36. String and block intrinsics (`CgiLowerIntrin` 10151f20, behind the optimizer)

The intrinsic stays ONE tuple through the whole optimizer and is written out only here, so nothing of its loop was moved, merged or
strength-reduced. Codes: 0xa5 / 0x34d strcmp / wcscmp, 0xa6 / 0x34e strcat / wcscat, 0xa7 / 0x34f strlen / wcslen, 0xaa memcmp,
0xac memcpy, 0xad memset; 0x96 / 0x97 block move / block init (struct copies, array initializers).

**36.1 strlen, wcslen** (`CgiStringLength` 101508d0, `CgiStringLengthMain` 10150660). The pointer goes into a temporary of its own, the
counter starts at -1, then: label, `inc`, compare of [POINTER + counter * size] with 0, `jne`. The pointer is the FIRST part of the
address; a loop somebody wrote (`do ++n; while (p[n])`) is strength-reduced and never has this form (probe `str3.cpp` c1). 716 of the 804
loops of the game with this shape have the pointer first.
**Without a destination nothing is written at all** (first test of 101508d0). So the reads of the loop itself are no readers: a counter
nobody else reads is an argument of the next call, or the function's result. *Inverse:* `rclow.strings` (text) and `Lift.turns`
(readers), option `str`. `mov eax, eax` in front of the return: the length was converted to 4 bytes and widened again, the function
returns 8 bytes. Sample of 160 functions with such a loop: 0 exact before, 44 now.

**36.2 strcat, wcscat** (`CgiStringCat` 1014e1d0, `CgiStringEndMain` 1014e600). The end: temporary pointer minus one element; label, plus
one element, compare [pointer] with 0, `jne`. Then: a constant source becomes a memcpy of its length including the 0 (36.4); any other
source a loop with ONE index for both addresses, starting at 0: load, store, `inc`, test, `jne`. Not wired yet.

**36.3 strcpy** has no routine here: it comes from the front end as a loop and goes through the loop phase, which keeps the distance
of the two pointers in one register: `sub d, s; L: mov c, [s]; lea s, [s + 1]; mov [d + s - 1], c; test c, c; jne L`. *Inverse:*
`rclow.strings`. The loop is verified in probes only (`str1.cpp`); not traced through the loop phase.

**36.4 Blocks.** `CgiBestBlockIntrinExpansionMethod` 101533f0 decides alone for memcpy, memset, block move and block init: 0 plain moves
(`CgiUnrollBlockIntrin` 10151a10), 1 SSE moves (`CgiUnrollXMMBlockIntrin` 10153030), 2 `rep` with bytes, 3 `rep` with the alignment's
element and a constant count, 4 call, 5 loop, 6 SSE loop (`CgiXmmLoopForBlockIntrin` 10154110). It asks the `CgiGcpu..WorthIt` routines
with the size class, the size and the smaller alignment of the two sides.
Thresholds read 2026-12-23: size class (`CgiGcpuClassifyMemBlockType` 10153800): 0 -> 5, up to 0x80 -> 1, up to 0x84 -> 2, up to 0x10000 -> 3.
SSE moves (`CgiGcpuMemcpyBlkMovAlignedXMMUnrollWorthIt` 10153860): alignment at least 16, class 1..4, fewer than 10 pieces for speed, fewer
than 4 for size. Plain moves (`CgiGcpuMemcpyUnrollWorthIt` 101af150, `CgiGcpuMemsetUnrollWorthIt` 101ae970): class 1, alignment known, pieces =
size / alignment, or size / 8 where `CgiGcpuBlockIntrinBreakAlignOracle` 10151930 (not read) allows it; the same limits 10 and 4. Probe `blk1.cpp`:
a struct assignment and a memcpy of n bytes give the same pieces; memset of u4* with 72 and 80 bytes is a (tail) call.

## 37. When two memory accesses may pass each other (scheduler and about 50 other callers)

**37.1 The test.** `DagBuildGraph` 100e29e0 -> `DagMakeAntiOutputDeps` 100e4e10 -> `DagChkMemrefDefs` 100e1450 (against earlier
stores) and `DagChkMemrefRefs` 101bdbc0 (against earlier loads) -> `ItfPartialInterf` 100ddb70 -> for two accesses through a pointer
`ItfPasInterf` 100de4f0. An access carries an index (leaf +0x28): 1 everything, 2 nothing, 3 only itself, below TLS+0xec48 a points-to
set, from there on a NUMBERED access (16 bytes in the table TLS+0xec1c: set, base number, size, offset). Two numbered accesses with
the same base number whose ranges do not overlap are independent. Everything else falls back to the sets and to the type
(pointer or not, `ItfIndirPasIsPtr` 100e5280): with one parameter as the origin of both that means dependent, the order stays.

**37.2 Who has the same base number.** `MapPointsAtSets` 100541f0 (called by `ItfBuildInterference` 10052840, in front of the optimizer)
asks `GetShapeAndOffset` 10055b00 for the address as text, split into a constant offset and the rest; per points-to set equal rest =
equal number. The walk goes through conversions, additions, subtractions, products and through compiler temporaries (leaf kind 1, op
0x4fb, with a definition link +0x18). It stops at a NAMED variable (leaf kind 2, op 0x4fc): that one is written as S<number>, its
definition is not looked at. More than 0x5f accesses in one set, or a text longer than 0x1ff: no number. Records: `shape.py`, `pasrec.py`.
- `*(T*)(p + 4)`, `p->b`, `d->v.x[1]` with p, d named: base S<p>, offset 4. A plain copy `q = p` is replaced before this pass: same base.
- `q = p + 4; *(T*)q` with q named, or the `this` of an expanded member function on a member (`v(b)` in a constructor): base S<q>. Between
  q's accesses and p's accesses the scheduler keeps the order of the source.
- A struct copy, `memcpy` and single field copies through one pointer: one base, any order.
**37.3 Inverse.** Two accesses of one object, not overlapping, that the scheduler would have exchanged and the game has not: one of
them goes through a named pointer to a member (offset not 0), or one of them is volatile. The member pointer is the usual case: a copy
constructor, `operator=` or constructor of a member. Alternatives `base` (rcread.based) and `chain` (rcsched).
**37.4 Without search (`rcsched.locks`, called by `rcread.lifted`).** The first text is compiled once; the pairs of accesses that the text and the
game have in one order and our code in the other (`passed`) are exactly the ones the overlap test let pass. One of them gets a named pointer to
its address (`held`), or a run of neighbouring accesses one pointer to the object they form (`heldrun`), all candidates in one batch, up to four
rounds; the pointer must not be a plain copy (offset 0: `GoptOptimizeBlock` replaces it in front of `MapPointsAtSets`). Measured on the first texts
that differ in registers or order only: 887 functions, 92 more exact (85 by a named pointer, 2 by volatile, 5 by moving a line), 39 more with fewer
rows. The offset at which the member object begins stays open where only one access is held.
The opposite change (`freed`): two accesses in the game's order need NO own base number, while the text has a named address: they are written
through the pointer the address was made from. On the 701 texts left: 8 more exact, 40 with fewer rows. An address `p + C` kept in a register is
a named variable by default: of 209 functions 80 are exact with the name and 29 with the sum written at every use, never only with the sum.

## 38. One return statement or several, repeated tests: what the copies of an exit say (agent exi, 2026-12-23; merged)

**38.1 Order of the passes that make, copy and merge exits under /O2** (read; probes `p/a.cpp`, `p/b.cpp`, `p/m.cpp`, `p/t.cpp`)
1. `FgEarlyTailDup` 1016b3f0, in front of register allocation. Only when NOTHING else jumps to the function's exit, so only when
   all ways go through ONE last return block (a4: `z: return 0;` followed by another return is not copied; a8, c3 are). The block
   holds 1..2 instructions, no call, ways * instructions <= 8, no way ends in a switch. A conditional way gets a block of its own.
   `return constant` and `return variable` both count 1.
2. `MscShrinkWrap`: a register that only some ways need is saved and restored on those ways. ONE way out of the region: the restore
   goes there and that end is merged with the others in front of the value. Two or more ways out: one shared restore, which gives
   `value; restore; epilogue` beside `value; epilogue`. It needs no loop (c1..c4).
3. `FgDoLateFlowOpts`: `FgTryTailMerge` 100b6d60 (a jump's tail against the block that falls into the target, any size), then
   `FgTryCommonTailMerge` 100b4d10 / `FgDoCommonTailMerge` 100b4e10 (pairs of jumps to one label): merged only when one copy is a
   WHOLE block (`FgTailMergeWithoutCheck` 10197990) or the common part has more than 20 bytes. So `return c;` standing alone behind
   a test never survives as a second copy.
4. **The late copying routine is `FgCodeMotion` 10048d90, second loop.** Every unconditional jump whose target stretch, up to
   the next unconditional jump or `ret`, is at most 20 bytes gets a copy of the stretch. Conditional jumps and the way that
   falls in keep the original. A jump to the next instruction is removed first. (0x141cddc40.)
5. `MscClean` drops `xor rax,rax` behind `test rax,rax; je`, for 8-byte values only (d1..d4, e6). It stays for 4 and 1 byte.

**38.2 Rules from the bytes** (`rclow.py`; every option "0" = off; all are defaults)
| option | mark in the bytes | reading |
|---|---|---|
| exk | a copy that is a bare epilogue directly behind a `ret` | a return of its own: it held the known 0 (4, 5) |
| exr | all ends return one value, restore different registers, and a restore set occurs twice or the value comes from different registers (`sole`) | one statement (1, 2) |
| exb | a conditional jump BACK to a block that only returns | own return there, merged as a whole block (3); the layout is a reverse post-order, a shared end stands behind its ways |
| exo | a shared epilogue is reached by a way on which a test makes the returned variable a known constant | one statement that returns the variable |
| exv | a bare epilogue directly behind a `ret`, function read as void | not void: the value is in rax |
| exm | a way into the return block ends with a definition of the register X that `mov rax,X` there hands over | one statement that returns a variable |
| exn | the returned variable can only be a constant at a return, but is handed over from a register (`mov eax,ebx`) | all ends are one statement: a return of its own builds the constant (`xor eax,eax`; m2, m3) |
| exw | the way out of a test that does not return reads the same variable | the return keeps the variable, no web of its own |

Fresh sample (3,500 random functions, seed 977, final code, `run/allopt.py`): all nine options together change 124 functions,
**exact 45 with, 6 without, none lost**, fewer rows 90, more 16. Together with a first sample (3,500, seed 151; exb, exr, exm and exn
were tightened on its failures, those functions were measured again with the final code):
| option | changed | exact with / without | fewer / more rows |
|---|---|---|---|
| exk | 35 | 20 / 0 | 35 / 0 |
| exo | 63 | 27 / 5 | 36 / 18 (of the 18, 16 are exception funclets of 38..55 bytes, one row each) |
| exv | 15 | 8 / 0 | 13 / 0 |
| exr | 30 | 6 / 2 | 19 / 4 |
| exw | 10 | 5 / 0 | 9 / 1 |
| exm | 18 | 4 / 3 | 12 / 2 |
| exn | 19 | 0 / 0 | 9 / 2 |
| exb | 23 | 0 / 0 | 5 / 1 |
| thr | 22 | 0 / 0 | 20 / 1 |

Limits put on after the first sample: exb not when a loop leads to the block; exn not when another end builds its constant in rax;
exr counts ways (jumps to a block that only returns), not copies.

**38.3 The mark for known ways (axis `thr`; 26.5, 30.5).** A test `v == c` that is all its block does, entered by two or more ways,
that repeats the test at the end of block P, where P dominates it and nothing sets v in between: nested under P the outcome would be
known on every way and the test gone. It is still in the bytes, so the two tests are separate statements (`if (v) ..  if (v) ..`,
begin() and end() of an array) and the way that jumps past the second one led to it (`Lift.meets`). Probe t8 (two statements: the
second test stands behind the loop) against t9 (nested: the test is gone). Everywhere else the source left on that way. `thr=0` never,
`thr=1` always. On the list the mark was found on (runs/low/startax.json, 345 functions with such a way): changed 28, better 24,
worse 1 (0x140b22280, by one row), no difference 3; 12 functions that want `thr=1` are not caught. On the
two random samples: 22 changed, 20 better, 1 worse (0x14134d8b0), none exact because of it alone.

**38.4 Corrections**
- 26.1: `FgEarlyTailDup` does nothing when any other return statement jumps to the exit.
- 26.2: `FgReturnValueMerge` 1019d8f0 runs only when the optimise-for-speed flag is 0, so not under /O2 (read, not probed).
- 11: shrink wrapping also happens in functions without loops (c1..c4).

**38.5 Open**
- Copies whose stretch from the value to the `ret` is longer than 20 bytes, in a function with several return blocks, cannot come from 1
  or 4 and should be separate statements (0x140743a00: 14 rows as one statement, 0 as several). Not implemented.
- 0x14073ca90, 0x140545ee0 (2 rows), 0x14063b0a0, 0x140dde180 (3 rows): exits right, a register choice is left.
- 0x1416134a0: exr is right about the ends (three `movzx eax, sil`) but the text has more rows (23 against 16): the variable gets two webs.
- exo on exception funclets (0x1429796c2, 0x142984450): a void funclet is read as returning rax; one row more each.
- exn, exm and exw have no probe that isolates them: m1..m7 did not produce their marks. The evidence is game functions compiled both ways.
- Equal endings that are not returns: no rule. The five functions of the group are exact through the rules above.

## 39. Addresses and constants kept in registers (agent kep, 2026-12-23; merged)

**39.1 A saved register that is never used is a pointer variable** (option `van`, default "25"; `rckeep.empty`, `rckeep.objects`).
`p = b + C` with several readers has a register of its own while the allocator runs. Behind it `PpSsaLea` 1008d760 takes the `lea`
out when (a) every reader is the base or index of a memory operand, another `lea`, or a plain register move of 4 bytes or more,
(b) b still has its value at every reader, (c) b is not the stack pointer; with more than one reader the bytes of the longer
displacements are weighed against the `lea`. The readers become `[b+C+d]` and `lea r,[b+C+d]`: the same instructions as for the
address written out, but the function still saves and restores the register. 330 of 8,000 functions (4.1 %) have such a register.
- Explained without a variable (`rckeep.twice`; the 76 exact ones): the address b + C is written, and written again or used as the
  place of an access behind a call that lies on every way there. The common subexpression has the register. Typical:
  constructors that hand `this + C` to a base constructor and store the vtable at `this + C` later.
- Otherwise a pointer to a member object: its address is used on one side of a call, its address or fields on the other. A
  pointer that is only read through is folded into the operands before the allocator (`AddrModes` 10062620) and leaves nothing:
  the bytes are the same with and without it. The same holds for one single use (28.2).
- Which object: the references in the order of the text; a new object starts when one lies in front of the current start or 25
  bytes and more behind it, or when a callee comes back at another place (a second object of the same class). The extent is not in
  the bytes: 17, 33 and 64 are the other values of the axis `van`.
Probes k1.cpp: f01 two addresses written out: no register; f02 f06 f07 pointer, address used over a call: rbx saved, not used;
f03 f04 the same address twice, pointer or written out: the same bytes; f05 only fields: no register; f08 f09 the address itself
is stored: the `lea` stays; f10 one use: no register; f11 expanded constructors with `this` = &member: rbx saved, not used.

**39.2 A zero in a register for one store** (option `mset`; `Lift.zeros`, `Lift.cleared`). `CmdIdentifyImmedCandidates` 10067bc0
passes over operations of less than 4 bytes and, except in plain moves, over constants that fit into 8 bits (not said in 29.10).
As probed: a zero gets a register from two stores of 4 or 8 bytes on, one alone keeps the constant (5 and 500 keep it for two as
well); byte stores alone never have one, they take one that is there for a word; a 2-byte store always goes through a register. So
`xor r,r; mov [m],r` with r volatile and no other reader, or with byte stores only, was not `x = 0`: it is the operand that
`CgiMemset` 10153e30 makes: `memset(&x, 0, n)`, or `x = T()` for a struct without constructor. In a callee-saved register it is a
variable that is zero on this way: left alone. Probes k4.cpp, k5.cpp, k6.cpp.

**39.3 `xor eax,eax; cmp; setcc al; ret`** (option `wide`; `Lift.widened`, `rckeep.truth`): the comparison was made as int and
narrowed: `return a == b` of a C++ function with result `bool`. `(u1)(a == b)` in a function returning a byte has no `xor`. The
cleared register also serves as the zero of the comparison (`cmp [m],al`). The text gets the return type `bool`, other returns
`true` / `false`; when another return hands on a byte that is no constant, nothing changes. Probes k3.cpp g1..g5.

**39.4 `xor r,r; cmp; cmovcc r,s; test r,r; jcc`** (option `csel`; `Lift.settles`): with an `if` around the assignment
`GoptConstantFoldCompareBlk` 101119f0 leads the way that keeps the zero past the test. The test is still there: `cc ? s : 0`
(`p->type == 65 ? p : 0`, an inline function with ?:). Probes k3.cpp g10 / g12 against g11 / g13.

**39.5 `lea r,[b+i*S+C]` in front of its only access** (option `unf`; `Lift.unfolded`, `Lift.hold`): `GoptSingleUseCopyProp`
1010c770 and `AddrModes` would have put the address into the operand. It had a second reader then, most likely a test of the
pointer that went later. Written as `p = p ? p : p`. Probes k7.cpp u1..u4.

**39.6 `mov rax,[m]; lea rcx,[rax+C]; mov [m],rcx; ret`** (option `inc`; `Lift.stepped`): without a reader of the old value this is
`add [m],C`; with the new value as result the sum is made in rax. The lea into another register keeps the old value: the
function returns it (`return p++`). Probes k7.cpp i1..i3.

**39.7 A dead store that is still there.** `GdfInstrLiveDead` 100a0490 takes a store out when a later one in the block covers it and
nothing between them reads it, calls, or is volatile.
- With a store between them (option `over`; `Lift.overwritten`): that one was volatile (two vtable stores around `refcount = 1`).
  Probes k7.cpp o1 / o2.
- Next to each other in front of `ret` (option `late`; `Lift.latedup`): the second store is the copy `FgEarlyTailDup` 1016b3f0
  made of the short block in front of the exit, after the dead stores had been looked for. The text jumps to the other way's store.
  No probe reproduced this copy (k8.cpp t5, t6); the evidence is 0x1420d1a30, 0x1420d1bb0, 0x142255af0 (exact).

**39.8 `lea r,[i*S]` in front of a loop, `add r,S` behind `inc i`** (option `iv`; `rckeep.product`): r is the variable
`LoptStrengthReduce` 1015e900 makes for the product i * S; `LoptInsertIVUpdates` puts its step behind the step of i. The source has
the product at its uses (`t[i]` with a base that is loaded again in the loop); a variable of the source starts with `mov; shl`.
Probes k8.cpp j3 (product) against j4 (own variable): the start stands behind / in front of the loop test.

**39.9 Not in the bytes.** The alternatives `keep` stay in the search: where one `keep` was the whole chain (0x140779cb0, 0x14000d3a0,
0x14085ecf0, 0x141159eb0, 0x140a6b390, 0x140a9b850, 0x140d44f70) no register shows the variable, only the order of independent
instructions differs: the variable changes the input order of the scheduler.

**39.10 Measured** (first texts, 7,200 random functions, seeds 71 72 73; each option against itself switched off):
`van` changed 100, exact with 54 / without 14, fewer 50, more 5, lost 1 (0x1427f2460); `iv` 255, 32 / 15, 19, 0, 0;
`unf` 15, 12 / 0, 13, 1, 0; `wide` 9, 6 / 0, 9, 0, 0; `inc` 5, 5 / 0, 5, 0, 0; `mset` 23, 5 / 0, 22, 0, 0; `late` 10, 5 / 1, 8, 0, 0;
`csel` 8, 2 / 0, 5, 3, 0; `over` 10, 2 / 0, 6, 1, 0. Of 29 functions whose search chain used `address` 19 are exact at the first text
(before: 0), of 32 with `keep` none (before: none).

## 40. One variable or two, a value held or read again (agent var, 2026-12-23; merged)

Code: `rc/rcvar.py` (class `Rules`, a base of `rclow.Lift`), five call sites in `rc/rclow.py`, the one-byte objects in
`rc/rcil2c.py`. Every rule is a default; `NAME=0` switches it off. Tests: `run/ruletest.py N SEED OUT`, `run/lst.py ADDR ..`.

**40.1 What the bytes do NOT show: one variable or two.** A variable updated in place and a new variable give the same bytes,
because the optimizer splits a variable into its webs before anything is coloured. 39 single `own w v` forms on the functions
that the search had closed with an "own" link: 38 keep the number of rows, 1 changes it (0x1416ad2e0 39 -> 17). 30 `unshare` forms:
28 keep it, 2 change it (0x140859f80 1 -> 0, 0x14168e930 26 -> 28). Chains of the search that can be replayed on the present first
text without the own / unshare link: 10, and all 10 are exact (`run/chain.py`); the other chains name variables or steps the
present text does not have. These links rode along in the chains; the step that solved was another one
(`result = (s1)0`, `flag v1 do {, share`, `part return`, `head`). There is no default to gain here, and the two alternatives can
go to the end of the search order.

**40.2 `pcopy`: the copy of a parameter at the entry.** `GoptLocalCopyPropagation` 100623b0 (and the available-copy lookup
`GoptFindCopyValue` 1005b2e0) replace a read of `old` by `a` while `old = a` still holds. A copy at the entry that is READ WHILE
the parameter register still has its value is therefore no copy of the source: it is the parameter in its saved register, and
the variable written later in the incoming register is the new one (`v = a`). A copy read only behind the update is a variable
of the source (`old = a; a = ..`). Not applied when a definition of the parameter is `a = a` (parallel move of a tail jump).
Probes `copy2.cpp`: `pk_new` reads rbx right behind `mov rbx, r8`; `pk_old` goes on reading r8. `copy1.cpp`: `pc_old`, `pc_new`.

**40.3 `stay` and `reread`: value made before the store, loads written again.** `NColSubsumption` 1009ab40 joins `d = s` only when
neither side is changed while the other one lives. `movsxd rcx,[n]; mov rax,rcx; shl rax,4; ..; inc ecx; mov [n],ecx` keeps its copy
because the address was made BEFORE `n = n + 1` took the last life of the loaded value; with the address behind the store the
update is `lea ecx,[rax+1]` and there is no copy. `stay`: a compound value is not carried behind a store to the place its
loaded operand came from. `reread`: a loaded value whose place is updated from it is written as a load at each reader, as long
as the place stands (stores that may alias, effects and changes of the address end it). Probes `copy1.cpp`: `st_before` and
`st_post` have the copy, `st_var` and `st_behind` the `lea`.

**40.4 `field`: a place in memory carried round a loop.** A variable set by loads of one place and by values stored there at once is
that place when the bytes copy the new value into the loop register (`lea ecx,[r8-1]; and ecx,r10d; mov r8d,ecx; mov [m],r8d`): the
shared value is a temporary of its own that a copy joins to the carried one. A variable of the source is updated in place
(probes `copy2.cpp` `fl_var`: `dec r9d; and r9d,..`; `copy1.cpp` `fi_var` and `fi_mem` are the same bytes when nothing in the loop ends
the known value, so without the copy the rule does nothing). The five functions of the census go from 13 to 2 rows and to 0
with `ret=value`.

**40.5 `hcopy`: parameter with its address taken.** It lives in its home cell; a call ends what is known about the cell. Its value
used behind a call out of a register is a variable `k = a` from the entry. Probes `copy1.cpp`: `ho_par` reloads
(`mov edx, a$[rsp]`), `ho_var` keeps rbx; `ho_near` and `ho_nearv` (no call between) are the same bytes. What is left in the largest
family (7 rows, 0x142554950) is the order of the frame cells.

**40.6 `indvar`: index and moving address.** `LoptStrengthReduce` 1015e900 makes `t = i * S` in front of the loop and `t += S` next to `i += 1`.
A variable that starts at an expression linear in the start of the index and moves by the same factor is that temporary: the
source has `base[i]` only. Probe `fnd.cpp`: five natural forms of a search from a start index (for / while, limit in a variable
or not, break or condition) all give the bytes of the 71-byte family (0x1401025c0 ..). `rcloop.counted` did this on the text as an
alternative; here it is a proof on the statement list. Tried and dropped: the same for a pointer that starts at a base with
the index at a constant (`p += 24`): no row changed in 95 loop functions.

**40.7 `truth`: width of a returned comparison.** `QuesTrySetCCPattern` 10045940 writes the setcc into the low byte of a temporary of
the RESULT type and, only when that type is wider than one byte, puts `t = 0` in front of the comparison. The temporary then
interferes with the operands of the comparison (they keep out of rax; a call result is moved away first), and a comparison
of memory with 0 uses it. 4 bytes: `return a == b;` in a bool function, `a == b ? 1 : 0`. 1 byte: `(u1)(a == b)`, `? true : false`,
`if (a == b) return true; return false;`. Same bytes when both operands are untouched parameter registers: then the text is left alone.
Probes `sel1.cpp`, `sel2.cpp`, `w1.cpp`.

**40.8 `swaps`: a stopover is no argument.** `mov r8,rdx; mov rdx,rcx; mov rcx,r8` in front of a virtual call exchanges two arguments; r8 is
not a third one. Had it been one, the parameter would need a second copy (`arg1.cpp`: `mov r8,rdx; mov r9,rdx; ..`). Only for a
parameter still in its register that is overwritten between the two moves; loaded values and constants may well feed two
arguments from one register (`rs`, `cst2`, `same2`).

**40.9 `tags`: objects of one byte.** `xor eax,eax; movzx edx,al` or `mov r8b,1; movzx edx,r8b` hands over an object of one byte (`Tag()`, a class
around a bool); a byte constant is set in the argument register itself. Probe `byte1.cpp`.

**40.10 Measured** on 7,000 random functions of 24 to 900 bytes (3,500 with seed 901, 3,500 with seed 902). All rules together, final code,
over the 318 functions whose text they changed: exact 191 with, 133 without (+58, 0.8 %), no exact function lost; 3 functions have
more rows (0x1414e6090 52 / 34, 0x1420a6700 91 / 83, 0x141d819b0 30 / 21). Single rules, as measured in the two runs:

| rule | changed | exact with / without | rows fewer / more | exact lost |
|---|---|---|---|---|
| `pcopy` | 40 | 14 / 9 | 5 / 3 | 0 |
| `stay` | 14 | 10 / 0 | 12 / 0 | 0 |
| `reread` | 231 | 141 / 131 | 18 / 3 | 1 |
| `field` | 10 | 0 / 0 | 10 / 0 | 0 |
| `hcopy` | 15 | 1 / 0 | 9 / 0 | 0 |
| `indvar` | 11 | 9 / 0 | 11 / 0 | 0 |
| `truth` | 16 | 14 / 0 | 16 / 0 | 0 |
| `swaps` | 3 | 0 / 0 | 3 / 0 | 0 |
| `tags` | 13 | 5 / 2 | 7 / 0 | 0 |

Two faults seen in the seed 902 run were corrected afterwards (sign of a load written again: the one lost function 0x14259baa0; `pcopy` on
`a = a`: both functions with more rows), and the 318 functions were compiled again with the final code. `indvar` was written after the
seed 902 run had shown its family (it does not appear in that run); its row is seed 901 only. A third and fourth seed were queued and
did not get their turn.
`stay` and `reread` belong together: each alone leaves the eight-row family unchanged.
Functions of the search with an own / unshare link that are exact at the first text: 3 (0x1409c4f60, 0x140aff170, 0x1411c7aa0) against 2
without these rules; the last one is new.

**40.11 Census** (first texts of 8,000 functions, seed 31; 300 functions whose rows differ in the number of register copies, 210 groups;
44 more are exception funclets, which cannot be compiled alone)

| n | place of the copy | examples | now |
|---|---|---|---|
| 15 | place in memory carried round a loop | 0x140deb520 0x1424ab2e0 0x1404b4210 | `field`: 13 -> 2, 0 with `ret=value` |
| 11 | operand of the last comparison kept out of rax | 0x140560c10 0x141117090 0x141184530 | `truth`: 0 |
| 8 | in front of the update of a count | 0x1414f8f20 0x1414e1090 0x141964af0 | `stay` + `reread`: 0 |
| 8 | loaded pointer copied in front of a call argument | 0x141b752c0 0x1401950e0 0x1403d4d90 | open, 9 forms tried |
| 7 | parameter at the entry, updated later | 0x142136db0 0x1421d9d80 0x1420caa90 | `pcopy`: 0 |
| 6 | parameter with its address taken | 0x142554950 0x1425283c0 0x1407a2830 | `hcopy`: 13 -> 7, frame order left |
| 9 | extra copy in ours: one argument too many | 0x14251f4e0 0x140401180 0x1413a9530 | `swaps`: 0 (1 in the 0x1413a9530 group) |
| 4 | call result moved out of eax | 0x140386e60 0x142728180 | `truth`: 0 |
| 6 | `mov eax,ecx; and eax,1fh` (value kept beside its masked part) | 0x1423b9d80 0x1422407a0 | left to the copy "kep" |
| 4 | object of one byte | 0x141ac3e50 0x1403f6ce0 0x140e627d0 | `tags`: 0 |

**40.12 Open.** The 0x141b752c0 group: `mov rax,[m]; mov rdx,rax; mov r,[rax+500h]` in front of a call; every form tried puts the load straight
into rdx, the best has 5 rows. Rest of the 0x142554950 family: order of the frame cells. The remaining groups have at most five
functions each.

## 41. Same instructions, other order (agent ord, 2026-12-23; merged; the overlap test itself: 37)

#### What decides the order
`Schedule` 100bf7e0 works per block: `DagBuildGraph` 100e29e0 makes the edges, `SchComputeStaticPriority` 100e65c0 the
key (B, L, number of successors, height, C), `SchAddToReadyList` 100e5ea0 / `SchSelectInstrs` 100e5600 the picks; equal
keys go by the original position. `rcord.py ADDR` prints the first differing pick of every block with the reason: `waits`
(the game's pick still has an unpicked predecessor in ours), `tie`, `prio L|B|nsucc|height|low` (ours has the higher key),
`late ..` (the game's has the higher key but came too late), with the block's graph and every operand's alias class.

Memory edges are decided on alias classes, not on types: `DagChkMemrefDefs` 100e1450 / `DagChkMemrefRefs` 101bdbc0 ->
`ItfPartialInterf` 100ddb70 -> `ItfPasInterf` 100de4f0. Two operands are proved apart by offset when their classes come
from one group with one value number. The groups are made in `MapPointsAtSets` 100541f0 from the SHAPE of the address
(`GetShapeAndOffset` 10055b00): a string over single-definition symbols, constants, + - *, and a constant offset kept
apart. Same string = same base value, then the offsets decide. An address through a symbol without one plain definition
has no shape. Volatile operands are always chained, in statement order.

#### Census (first2.json, 8,000 first texts, seed of the brief; 177 order-only misses)
First differing pick, before the rules: waits load / register move 33 (30 of them the array push below), prio L store /
load 8, prio L move / load 6, tie load / load 7, waits load / load 8, other groups 4 or fewer. A pure tie of two equal keys is
13 of 177: in most cases the order follows from the registers (allocation) or from an edge, not from the statement order.
Of 1,161 near misses with 1-8 rows only 71 have a part in another order.

#### Rules
**rpast** (default, `rpast=0` off; `Low.passed`, `Low.leftover`). `NColor` 10066390 hands out rax first. A short-lived value that a plain
mov / lea / movzx puts in rcx, rdx, r8-r11 at least one instruction after the last touch of rax, while nothing touches rax
on any way to the exits (no call, no tail jump, no fixed-register instruction in the block), shows that rax was still
taken: the function returns what lies there. Probe run/p1.cpp `push_ret` (index returned: `mov rcx,[rdi]; mov edx,eax`)
against `push_void` (`mov edx,eax; mov rax,[rdi]`) and `push_ret_early` (constant returned: as void).
4,500 functions, seed 103: changed 53, exact 49 with / 0 without, fewer 52, more 0. 5,000, seed 101: 74, 47 / 0, 64, 2.

**carry** (default, `carry=0` off, `carry=all` without the evidence; `Low.carry`). A variable whose every definition loads place M or is stored to M at
once is M itself, carried in a register over the join (`SsaPartiallyAvailable` 1008e6e0 -> `SsaMarkInitialUselessPhis`
1008e730, `SsaMarkWebsOfUselessPhis` 1008e770, `SsaGoptPartial` 1008eb30, `SsaPotentialPRE` 1008ee20: a phi all of whose
arguments have a value stays, reads of M become reads of the phi). Evidence demanded: the value is computed in one register and copied
into the carried one. Probe `last_member` (`lea r8d,[rax-1]; and r8d,r9d; mov eax,r8d`) against `last_var` / `last_mix`
(`dec eax; and eax,r9d; mov r8d,eax`). 4,500, seed 103: changed 14, exact 13 / 0, fewer 14, more 0. Without the evidence
one exact function is lost and 3 get more rows.

**sched** (alternative, OFF by default, `RC_SCHED=1` on: it adds nothing inside the search, see below; rcsched.py, called in rcread.search behind `hot`). Pairs game and own instructions, takes the places where
the pairing goes back, names the two statements by the memory operand (offset, size, direction; the listing's line only
as second choice) and proposes: text has the order the other way round -> a in front of b / b behind a; text already has
the game's order, so ours let b overtake a -> the stores between them volatile (`chain`: the two, the range, the stretch).
Probes `tie1` / `tie2` (ties go by source order), `ser0` / `ser1` (volatile stores keep their order), `same_base`,
`diff_base`, `idx_base`, `two_defs`, `loaded_var` (load passes the stores / does not).

| set | exact at first | sched, repeated | all moves by up to 3 lines, one step |
|---|---|---|---|
| 177 order-only | 30 | 36 (2.2 compiles, 0.15 s each) | 38 (19.6 compiles, 0.31 s) |
| 71 near misses | 0 | 2 (1.7) | 4 (4.2) |

First texts only, no search: together 47 against 42 for the moves alone.

Inside the whole reader (grp.py, 4 s, 32 order-only + 32 near misses with 1-8 rows): 44 exact without, 44 with, the same rows
in all 64; 19,709 against 20,409 texts. The `chain` cases (140a40d40, 142658e70, 14266df40, 140633bd0, 14227c720, 1427d9950) are solved by
the existing kinds `keep` and `address` too, in 57-116 texts: `p = a0 + 16` in a variable of its own and the stores
through p. So the order kept by the game does not prove a volatile member; the address of a sub-object in a variable gives it
as well, and that is the more natural reading (a member's inlined constructor). A `chain` solution must not be read as "volatile".

#### Traps
- The line numbers in a /FAsc listing do not name the statement of an instruction after the scheduler: the line records
  keep their place between the instructions and the instructions move over them (14227c720: the store of line 5 stands
  under line 15). `rcread.hot` uses them; as a neighbourhood that is good enough, as a name of the statement it is not.
- rcord's tuple list is one or two off the instruction list in about 37 of 177 functions; these have no reason in the census.

## 42. The other projects as a test set (rcext.py; agent ext, 2026-12-23; merged)

Eleven open-source projects compiled with cl 17.00.61030 x64 (/O2 /Gy /GS- /MD /W0 /Z7 /EHsc /GR) are readable by the same reader.
Every function there has a known source text, and the compiler's own lists of it can be captured.

#### Interface

| call | what it gives |
|---|---|
| `rcext.use(project, rec=None)` | the reader reads this project; `use(None)` goes back to the game. `rec=False` withholds the debug records (names and prototypes), the state of 83 % of the game sample. Sets RCEXT / RCEXT_REC in the environment, so worker processes switch by themselves |
| `rcext.functions(project, kinds=("own","lib","gen"))` | [(address, size, name)]; own = file of the project, lib = STL / CRT header, gen = written by the compiler (deleting destructors, dynamic initialisers ..); exception funclets are left out |
| `rcext.info(address)` | name, decorated name, size, kind, file, line, object file |
| `rcext.source(project, address)` | (file, first line, last line, text of the definition) or None |
| `rcext.unit(project, address)` | (source file, flags with include paths and defines) |
| `rcext.truth(project, address)` | {"first", "opt", "rows", "err", "text", "src", "flags", "name"}: the list at the start and at the end of GlobalOptimize, captured from a compile of the source file |
| `rcext.truths(project, addresses, ..)` | the same for many, each source file compiled once |
| `python run/firstx.py PROJECT\|all N SEED OUT [rec=0\|1\|both] [kinds=..] [MIN MAX]` | first.py for projects; addresses are written "project:0x.."; clus.py and missclass.py read the file unchanged |
| `python run/xmiss.py PROJECT ADDR [opt] [rec=0]` | source, first text, rows, and the true list against the list of our text |
| `python run/xcensus.py OUT MAXROWS MAXN SEED FILE..` | the same differences for many misses |
| `python run/feat.py GAMEFILE EXTFILE..` | what the functions contain, share and exact share, game next to projects; difference forms more frequent in the projects |
| `python run/ehshare.py EXTFILE` | exact share by kind of unwind action |
| `python run/basecmp.py N SEED` | game first texts of this copy against the untouched start copy |

Switches, one per data source: `rcpe.image()` and `rcpe.cxx_handlers()`, `rcdec._kit_size`, `rcdec.variadic`, `rclow.iat`,
`rccmp.kit_symbols`, `rcsig.live_in` / `rcsig.variadic`, `rcbench.flag_sets_of`, `rcprint.truth_cap`; `pdbfull.get`,
`pdbfull._static_member` and the three tables of `devcalls` are replaced in memory while a project is in use. All test `rcpe.EXT`,
which is None for the game. The DLL is rebased in memory to 140000000h. Index: `local/ext_db/<project>.db`, built on first use (42 s for all).

#### Measured (seed 31, 350 random functions of 24-900 B per project, first text only)

Exact with debug records / with the records withheld:

| project | functions | exact | 24-32 | 32-60 | 60-120 | 120-300 | 300-900 | no text |
|---|---|---|---|---|---|---|---|---|
| bullet | 350 | 46.9 / 44.9 % | 90 / 86 | 72 / 71 | 63 / 60 | 13 / 11 | 2 / 2 | 13 / 17 |
| angelscript | 350 | 47.1 / 42.6 | 60 / 60 | 79 / 74 | 59 / 54 | 31 / 22 | 10 / 10 | 2 / 5 |
| recast | 350 | 36.6 / 36.9 | 82 / 82 | 64 / 64 | 54 / 54 | 25 / 26 | 1 / 1 | 7 / 9 |
| ogre | 350 | 46.9 / 43.7 | 67 / 56 | 79 / 77 | 38 / 34 | 10 / 10 | 3 / 0 | 1 / 1 |
| irrlicht | 350 | 41.7 / 40.9 | 88 / 88 | 63 / 63 | 52 / 49 | 15 / 15 | 4 / 4 | 5 / 7 |
| newton | 350 | 46.3 / 44.6 | 78 / 78 | 80 / 77 | 53 / 50 | 20 / 18 | 0 / 0 | 28 / 29 |
| box2d | 350 | 44.0 / 41.7 | 71 / 71 | 73 / 70 | 33 / 31 | 28 / 26 | 17 / 15 | 15 / 18 |
| squirrel | 350 | 42.6 / 40.9 | 80 / 80 | 85 / 83 | 48 / 43 | 34 / 33 | 6 / 6 | 2 / 2 |
| assimp | 350 | 46.3 / 42.6 | 92 / 77 | 75 / 68 | 42 / 40 | 9 / 9 | 0 / 0 | 6 / 9 |
| cegui | 350 | 50.3 / 48.0 | 92 / 92 | 61 / 58 | 45 / 40 | 55 / 54 | 5 / 5 | 4 / 9 |
| torque3d | 4 (all) | 25.0 / 25.0 | - | 1 of 1 | - | 0 of 2 | 0 of 1 | 0 / 0 |
| all | 3504 | 44.8 / 42.6 | 80 / 77 | 73 / 70 | 48 / 45 | 26 / 24 | 5 / 4 | 83 / 106 |
| game (first2) | 8000 | 57.8 | 82 | 86 | 70 | 26 | 5 | 97 |

With the game's class rates and the projects' size mix the game would have 54.5 %. By kind (with records): own 39 % of 2433, lib 42 % of 634,
gen 80 % of 437. One project's cell is a sample of 13 to 133 functions.

#### Where the projects differ from the game

- Two size classes are clearly worse: 32-60 B (73 against 86 %) and 60-120 B (48 against 70 %). Above 120 B the shares are the same.
- Functions with an exception table: 6 / 21 / 27 / 36 % of the functions in the classes 24-60 / 60-120 / 120-300 / 300-900; in the game 1 / 2 / 3 / 2 %.
- Scalar float code: 13 % against 3 % of the 60-120 B functions; exact 27 against 39 %.
- Loops: about as frequent, exact 28 against 41 % (60-120 B) and 18 against 20 % (120-300 B).
- Only registers wrong: 14 % of the 60-120 B functions (game 7 %).

Exact share by unwind action (`rceh.funclet`), projects and game: a local object with a destructor ("obj") alone 1 of 149 and 0 of 20;
a state without an action alone 0 of 73 and 0 of 8; pointer 55 of 118 and 20 of 34; member 43 of 73 and 1 of 1; body 28 of 108 and 11 of 41.

#### Forms, traced to the source

1. **State without an action = placement new with an empty matching delete.** The compiler keeps the state and the frame cell (-2) but has nothing to run.
   `rcobj.write` drops such a region ("none"), so the text has no exception table. Probe `run/none1.py` on assimp 140001e20: as read 9 rows; with
   a class-level `operator new(size_t, void*)` and an empty `operator delete(void*, void*)` 1 row (the name of the called constructor);
   without the delete 9 rows. A declared delete without a body gives the table too. Not wired.
2. **Copy of a pointer read again by the source.** `--p->q->n` and `p->q->f()` read `p->q` each time in the first list; the text holds it in a variable
   that then gets another register (squirrel 14000c290, 14000c860, ogre 140045330; 2-3 rows).
3. **Join of a conditional value.** `x = c ? 0 : a + a/2; if (x < n) x = n;` is read as two exits, one per value (vector growth, angelscript 14000c300; 22 functions, 9 rows).
4. **Empty class objects by value** (iterator tags, the wrapped allocator): an uninitialised byte is copied to the argument cell; read as a plain 0 (assimp 1400b13f0; 4 rows).
5. **`(p - q)` in elements, then times 8, used twice**: the source has a count and two products; the text has one product, which folds to `and -8` (angelscript 1400044c0; 5 rows).
6. **`max(a, b)` of floats**: compare written the other way round (box2d 140014d20: `ja` against `jb`; 9 functions).
7. **Float constants and float members stored as integers**: two neighbouring stores merged into one of 8 bytes, or the register that holds 0 lost (bullet 1400bae40, 140083630).
8. **Early return of 0 before a placement new** read as one `if` (recast 140013810; 4 functions, 3 rows).
9. **Parameter counted down in place** read as a new variable (vector constructor iterator, 140001350 in box2d; 4 functions, 3 rows).

No text at all, over all projects: parity condition of a float compare 31, `dpps` 18, high product 7, tail jump out of the function 4, address part 3, `adc` 2, others 1-2 each.

#### Not covered

- torque3d: only 5 functions of it were built (4 of 24-900 B).
- `source()` returns None for functions written by the compiler and for some made by macros or taken from OpenCL files; own functions found: 1398 of 1418 in a sample.
- Imports and undefined C functions have no prototype; undefined C++ functions get one from the decorated name.
- Exception funclets and adjustor thunks are not in `functions()`.
- One flag set per project (/fp:precise); the game's other sets are not represented.
- The variadic list of a project comes from the same scan as the game's; see below.

#### Side result: the variadic scan of rcsig.py

Of the 37 entries of variadic.json that have a high-tier debug record 23 are variadic with the right count, 1 has the wrong count and 13 are not variadic
(a fourth parameter whose address is taken looks the same); 14 variadic functions with a record are missing. A rewrite that also follows `mov rax, rsp`
homes found no further true one in the game and raised the wrong ones to 19, so it was taken out again.

## 43. Audit of the reader's rules: which routine each one inverts (2026-12-23, owner's order: verify in the compiler's code)
"read" = the branch was read in c2.dll and probed; "language" = follows from C++ or from "the optimizer computes nothing in vain", no decision of
c2; "probe" = compiled probes and measurements only, **not verified in the code**.

| rule (option) | routine | state |
|---|---|---|
| `keep` `rpast` `early` `zero` `rank` `hand` | NColDeterminePhysregAvail 10069570, NColPrioritizeCandidates 10184d70 | read |
| `np` `plain` `lone` `asc` `under` `fit` `small` | MdmFlagUnsafeForStackPackParams 10072750, ColorStackElements, MdmUsesOneParamHomeLocation 1008fc00 | read |
| `byval` `out` | LoFinalTryCallRetToJmp 1016cba0, LoCheckCallRetToJmp 1016cfe0 | read; WHICH parameter is by value: not in the bytes |
| `exk` `exr` `exb` `exo` `exv` `exit` `late` `tail` | FgEarlyTailDup 1016b3f0, FgCodeMotion 10048d90, FgTryTailMerge 100b6d60, FgTryCommonTailMerge 100b4d10, MscClean | read |
| `exw` `exm` `exn` | none found | probe; 45 functions of 3,500 changed, small effect |
| `thr` `pred` `vain` `cond` `csel` | GoptConstantFoldCompareBlk, LgZtripTest1 100496c0, SsaSearchCmovs | read |
| loops with a state change left alone | LgFindTryInLoop 10197380, GoptOptimizeLoopHelper 1015c4c0 | read |
| `idx` `iv` `indvar` `rep` `field` `carry` | LoptStrengthReduce 1015e900, LoptScalarReplace 1015a0d0, SsaPartiallyAvailable 1008e6e0, SsaGoptPartial 1008eb30 | read |
| `pcopy` `hcopy` `stay` `reread` | GoptLocalCopyPropagation 100623b0, GoptFindCopyValue 1005b2e0, NColSubsumption 1009ab40 | read |
| `van` `unf` `over` `mset` | PpSsaLea 1008d760, GoptSingleUseCopyProp, GdfRemoveDeadStores, CmdIdentifyImmedCandidates 10067bc0 | read |
| `truth` `wide` | QuesTrySetCCPattern 10045940 | read (`truth`); kep's `wide`: probe |
| `vol` `vt` `split` | PpSsaCombineStores, SizeOpt 10143160; a load nobody reads would be deleted | read / language |
| `set` | btopt (switch lowering, 32.1) | read |
| `str` | CgiLowerIntrin 10151f20, CgiStringLengthMain 10150660 | read |
| `cross` | FgCrossJumpRemove 100b58e0 (§44.2) | read, traced |
| `sink` | FgTryHeadMerge 100b4540 (§44.3) | read, traced |
| `rb` | LoReturn 1018d940 (§46.1) | read |
| alternative `sign` | GrgRewriteImmedAsReg 10188c00, Tuple::CmpLeafs, NColMdNoFoldBenefit 100cb140 (§46.3) | read |
| lock (rcsched.locks) | GetShapeAndOffset 10055b00, MapPointsAtSets 100541f0, ItfPasInterf 100de4f0 (§37) | read, probe |
| `result` in any flow (rcalt.leaving) | NColDeterminePhysregAvail 10069570 (§45) | read |
| `dep` `back` | SchmdBreakDep, SchmdDepIsBreakable, SchAddToReadyList 100e5ea0 | read |
| `base` / "address" | MapPointsAtSets 100541f0, GetShapeAndOffset 10055b00 | read (37) |
| `vret` `vcall` | none: every way of a function with a result has one | language; 820 of 855 and 36 of 37 recorded signatures |
| `rknown` | GoptConstantFold, GoptFindCopyValue | read; the family 0x1404f9190 contradicts it, open |
| `inc` `swaps` `tags` | none found | probe |
| `gs` `fork` | GS cookie; FgTryTailMerge / SsaSearchCmovs from older notes | probe |
| `ghost` `pin` | EhSyncWalk 10097d20, EhSyncCheckDead 10098880, EhSyncCleanDtor 10098b90, ItfProcessFunclet 10191810 | read |
| the other `RCOBJ_` rules | forms of the front end (c1xx is not decompiled) | probe |

## 44. Late flow changes (between the late optimizer and the scheduler)

**44.1 Where.** `dop2_FinalFlowOpts` 100486d0 calls `FgDoLateFlowOpts` 100b3550 with parameter 2, after `LateGlobalOptimize` 1007bac0 and in
front of `Schedule` 100bf7e0; the earlier call from the frame phase has parameter 0 and leaves out the merges. `FgDoLateFlowOpts` repeats
`FgDoLateFlowOptsOnce` 100b3600 until nothing changes, at most 17 times. One round walks the tuples:
- conditional branch: `FgRemoveRedundantJcc` 101c2520, `FgFixInvertedBranches` 100b4140, `FgFixJccToJcc` 100b4240; with parameter 2 also
  `FgTryHeadMerge` 100b4540, `FgTryLoopInversion` 100b48c0, `FgCompareMerge` 100b4910;
- plain jump: `FgAdjustJumpToExitGoto` 100b3fc0; with parameter 2 `FgTryTailMerge` 100b6d60, then `FgCrossJumpRemove` 100b58e0;
- label, parameter 2: `FgTryCommonTailMerge` 100b4d10, then `FgTryCommonHeadMerge` 100b2a00.

**44.2 `FgCrossJumpRemove` 100b58e0 (read, traced, inverted: option `cross`).** `jcc L1; r = X; jmp L2; L1: r = Y; L2:` with exactly one
instruction in each arm, same destination register and width, loses its jump:
- the FIRST arm moves in front of the branch and the branch is turned round, when neither its destination nor its first source is memory,
  it does not write what the branch reads (the flags) and its destination is not read by the second arm;
- when the first arm touches memory or writes the flags, the SECOND arm moves in front instead: it must not touch memory when the first one
  does, must not write the flags, its destination must not be read by the first arm, and the label L1 has only this branch;
- a first arm that could move but writes something the second one reads: nothing happens.
- Left alone: float class (type class 5), vector classes 0xc / 0xd / 0xe up to 16 bytes and the types 0xc020 / 0xd020 / 0xe020, opcode 0x51b,
  points-to operands.
The moved instruction stands directly in front of the jump, behind the compare; the scheduler may exchange it with the compare.
**Inverse.** `cmp; r = X; jcc L; r = Y; L:` (or `r = X; cmp; jcc L; r = Y; L:`) is an `if` / `else` with one assignment in each arm, not a value set
in front and overwritten. Behind the compare the reading is certain in scheduled functions only as far as the compare does not depend on it;
in front of the compare it is the more frequent one. Option `cross`: "" both places, "back" only behind the compare, "0" none; the axis tries the
others. Functions with C++ exception state are not scheduled: there the assignment stands directly in front of the jump.
Measured on 6,000 random functions (first text, no search): 118 have such a place; assignment behind the compare 57 functions, exact 1 -> 27;
in front of it 54, exact 18 -> 31; 4 worse (0x1411a37f0, 0x140eb4d40, 0x14041d820, 0x141b37a90). Typical source: a small-buffer container's
`(capacity & 0x80000000) ? local : heap`.

**44.3 `FgTryHeadMerge` 100b4540 (read, traced, inverted: option / axis `sink`).** Only when the branch target has this one way in: the instructions of both arms that are
equal (`FgMdInstrsMatch` 100b53a0) and ready at the head of their arm move in front of the compare when they do not interfere with it, else
between compare and jump when they do not write the flags. Mark: an instruction between compare and jump that overwrites an operand of the
compare. Conditions as read: the target label has this one reference and nothing falls into it (`FgOnePathToLabel` 100b4840); an arm ends at the
next label, block mark, call-free branch or after 30 tuples (`FgDagFindEndTuple` 100b6190); "interferes with the compare" (`FgTupInterferesWithCCSetter`
1016c070) = one defines what the other reads, or a flag definition that something behind it still needs. `Lift.sunk` pushes such a definition
back into both arms. Traced on the true sources (`headcen.py`): 24 functions, the merged instructions are argument loads, zero registers, a load
of the vtable, plain register copies. Only the case with the mark is certain (3,000 functions: 9 texts change, 3 closer, 0 worse). In front of
the compare the same code comes from `v = E; if (C)`: 87 texts change, 17 exact with the value left in front, 13 with it moved into the arms:
the value stays, the arms are the axis `sink=1`; plain register copies are never moved (the allocator's own copies, written out anyway).

**44.4 `FgTryTailMerge` 100b6d60 (read).** At `jmp L` with a way falling into L: equal instructions at the end of both ways are merged, in any
order the dependencies allow. A diamond whose arms only load argument registers in front of one call = two calls with merged ends (rule `fork`).
`FgCodeMotion` 10048d90: its first loop moves a block behind its jump target (`FgCanMoveCode` 10049530), its second one copies up to 20 bytes.

## 45. One variable for the result (allocator, any flow)

`NColDeterminePhysregAvail` 10069570 walks the lifetimes that hold a register: a value in rax that lives to the return keeps rax busy at every
point between its first definition and `ret`. Several `return X;` leave rax free in between; one variable `R = X; goto end;` ... `return R;` does
not. The bytes show it only through a neighbour that avoids rax. Alternative `result` (rcalt.leaving): the variable form for any flow, also with
gotos, loops and switches; solved 0x140c2a7f0, 0x1411561e0, 0x141351d20, 0x140243380, 0x14250f230 at once.

## 46. Small forms found by the vocabulary test (2026-12-23)

**46.1 Result of one byte** (option / axis `rb`; `Lift.retbyte`). `LoReturn` 1018d940 moves the value into the part of rax that the type of the
result has; a copy of a byte between registers is written `movzx`. So `movzx eax, r8; ret` in front of every return (r8 not al) = the function returns a
byte variable, not `(u4)v`. 8,000 random functions: 71 texts change, exact 21 with, 17 without; 2 exact only the old way: kept as an axis.
**Condition added (evening):** the byte form does not hold when a CONSTANT for that byte reaches the `movzx eax, r8` on one of the ways into it (set
in front, or known from `test r8,r8` / `cmp r8,imm` with je / jne): `FgEarlyTailDup` 1016b3f0 copies a short return to every way that knows the
value, and a byte result would have been written there as a constant. The one shared `movzx` says the value was widened first: a 4-byte result
(`Lift.byteway`). The 71 functions again: without such a way byte better 9, wide better 2, same 29; with one 1 / 15 / 15.
**46.2 A switch right behind a call** (§32.1): the chain's first `sub` / `dec` is a difference to the previous case, so a definition in front of the first
test belongs to the chain only when it is `x +- constant`; a call result tested directly is the operand itself (`Lift.link`).
At the END of a chain a `dec` / `sub` / `cmp` counts as the rest of a dropped case test only when neither its register nor its flags are read
afterwards (`Lift.wasted`); else it is a statement of the source (0x14086d5d0, 0x14117abb0: 21 rows -> 0).
**46.3 Constants with all bits set** (alternative `sign`, `rcalt.unsigned`). `GrgRewriteImmedAsReg` 10188c00 finds the register of a constant through a hash over
kind and both 4-byte halves; `Tuple::CmpLeafs` compares the same way. -1 of type int has the upper half set, 0xffffffff of an unsigned does not: two
constants, never one register, never one known value. In the bytes: a store that keeps 0xffffffff as an immediate beside a register with -1 (`or r,-1`, always there in
front of `lock xadd`), or `mov r,0xffff` beside `or r,-1`. Which one is unsigned the bytes do not say. `NColMdNoFoldBenefit` 100cb140 (when a constant goes back into its
instruction): only for constants of up to 4 bytes or in the range of a signed 4-byte value, never for a 2-byte operation; for speed each use then costs nothing (0),
except a zero moved into a register (1); for size a store costs its operand size - 1, imm8 operands 1, others the operand size. When all uses of a lifetime
can take the constant (no use answers 0x7fffffff) and it is defined by equal instructions, `NColFoldTooCheap` 10066040 folds it, so two stores of -1 stay immediates; one use that needs
the register (`xadd`, 2-byte store) keeps it for all.
Solved 0x140678db0, 0x141d72be0 (whole reader). Rare: 9 of 20,000 functions have both 4-byte forms, 33 have 0xffff beside -1.

## 47. Widths and float tests, read 2026-12-23 evening
**47.1 Float compares (`LoCmp` 101860b0, read in full).** Integers: `cmp`, a constant in first place goes to the right and the relation is
turned round. Float: `ucomis*` for == and !=, `comis*` for the order relations. Precise mode (bit 31 of the function's options and
`FPMOperationIsAllowed(3)` 1010ac10 false): `!=` gets a parity jump to its own target in front of the `jne`, `==` a parity jump to a new
label directly behind the branch; order relations go through `LoCorrectRelativeCCForNanCompare` 10186360: a branch that is turned round
(`if (C) S`) ends as `jb` / `jbe`, one that is not (`if (C) goto L`) as `ja` / `jae`, the operands exchanged to get there. Fast mode: no
parity jump, operands and relation as written, except that a constant or a memory operand in first place goes to the right (relation turned
round). Probes: nan1.cpp in both modes, par1.cpp.
**Inverse** (`rclow.Lift.unordered`): `ucomiss; jp X; jne X` and `ucomiss; jp F; je Y; F:` are one test for (in)equality. 27 of 25,000 functions
have such a test. Open: the form with a plain `mov` between the two jumps (`r = c ? a : b`).

**47.2 Sign of a 2-byte constant.** `mov r32, 0FFFFh` is the unsigned constant, `or r32,-1` / `mov r32, 0FFFF8000h` the signed one (probe
neg1.cpp; see 25.9). A 4-byte constant 8000h..FFFFh stored as 2 bytes is printed as `(u2)`, and the store gets the unsigned type.

**47.3 `SizeOpt` 10143160: which operations get narrower.** Per block: `SzoHiZero` 10143220 (forward: how many upper bits of a value are
known to be 0, or copies of the sign of its low 8 / 16 / 32 bits) and `SzoHiGarbage` 10143a50 (backward: how many upper bits nobody needs)
are repeated until nothing changes, then `SzoShortenToWord` 10143870, `SzoWidenImmediates` 10144c30. Both know only values made and read inside the
block (temporaries of the block).
- **Compares** (`SzoResizeCmp` 10142bc0, for the compare of every branch and QUESTION). To 1 byte when both sides have at most 8 bits that can
  be set and the relation is ==, != or unsigned; or, for any relation, when both sides have at most 7 bits or are extensions of a signed
  byte. To 2 bytes with the same rule for 16 / 15 bits, but only when the first side comes from a value of 2 bytes.
  An 8-byte compare never becomes a 4-byte one.
  "Unsigned" = `SzoUnsignedCC` 101aa370: a relation that is its own entry in the table of unsigned versions at 100025fc; that holds for
  the four unsigned relations and for == and !=.
- **Operations** (`SmdResizeWorthIt` 10142330). 4 bytes to 1: an `and` only when its one reader is a compare with 0, or with the single
  bit that is also its mask; a move of a constant; a load only under a condition on its alignment; add, or, xor, shifts: never.
  2 bytes to 1: always. 8 bytes to 1: always; to 4: add, sub, mul, and, or, xor, moves with a memory operand on the right.
  Nothing gets narrower than its reader reads (except the count of a shift).
- So `and edx,1Fh; cmp dl,9` is an int compare, `(v & 31) > 9`, that the compiler cut down. A compare written in bytes, `(u1)(v & 31) > 9`,
  gives `and dl,1Fh`: the front end moves the conversion inside the `and`.
- **Inverse** (`rclow.Lift.squeezed`, option `sqz`): a byte compare of a value made with 4 or 8 bytes in the same block, whose known upper
  bits satisfy the rule, is printed with the width of the value. 126 of 8,400 functions had the byte form where the game keeps
  4 bytes; the ten looked at first: nine exact at the first text, one no case of the rule (the value lives in several blocks).

**47.4 Functions without a text (1.2 % of all, 12 % from 900 bytes on).** Not compiler decisions but limits of the reader, removed:
- the old reader (`rcdec`), which the lifter asks for signatures and calls only, gave up on values it could not type: with option `join` such a value
  is unknown instead (`Dec.refuse`, `rcsem.LAX`);
- a frame cell that is set in parts and read whole (a struct built in place and copied) stays one object in the frame layout
  (`Lift.odds`, `rcframe.Cell.mix`);
- the address behind the last element of a frame array, where a saved register or the return address lies, belongs to the array
  (`Lift.atobj`);
- `mov rax, rsp` of the prologue still in rax at a `ret`: nothing is returned (`Dec._entry_rax`, `_rax_written`);
- a whole vector in xmm0 at every `ret`, written behind the last call: the result is a vector (`Dec._vector_ret`).
- registers set for an access to thread-local storage (`mov ecx,[_tls_index]; mov rax,gs:[58h]; mov edx,off; mov rax,[rax+rcx*8]`) are no
  arguments of the next call (`Lift.tlsleft`, `tlsregs`), and the thread's block put away in the frame is not a variable: every cell or variable
  that only ever holds a part of such an address is replaced by the address (`Lift.steady`, the cell goes to `fn.wall`);
- single bits of a value loaded from memory keep the parts of the address (`Rows.leaf`);
- `cvtdq2ps` of a plain int inside vector code is the conversion of one int, `_mm_cvtepi32_ps` only when the source register holds a whole vector;
- `rdtsc; shl rdx,20h; or rax,rdx` is the value of `__rdtsc()`: 590 functions of the game, 320 of them from 900 bytes on (`simp`:
  `X | ((X >> 32) << 32)` = X).
Of the 134 functions of two random draws that had no text about 110 have one now; what is left is in the checkpoint file.

**47.5 What a float text does not show, and what it does** (probes dot1.cpp, gem1.cpp, both float modes; the routines are not read):
- A constant whose initializer is visible (`static const`, `extern const` with initializer, element of a const array) is the literal: the same
  `__real@` symbol, the same code.
- A VARIABLE as a factor is loaded into the register that takes the product (`movaps xmm1,xmm0; movss xmm0,[K]; mulss xmm0,xmm1`), a literal is a memory
  operand (`mulss xmm0,[K]`). In a difference or a quotient both are memory operands.
- `x / C` with a literal: `divss` in precise mode, a product with the reciprocal in fast mode, which is the code of `x * (1/C)` as well.
- A sum of three products: the grouping stays as written in both modes; the two products of the inner sum are put in one order by the
  compiler, so `(z + y) + x` and `x + (y + z)` are the same code. Named products or written out: the same.
- `float t = (float)(x * y)` with a double y: what shows is the conversion, named or not (`(float)(x * y) * x` is the same code, `(float)((x * y) * x)`
  is not).

## 48. Pointers through which nothing else is reached; the place for an object returned by value (read 2026-12-23)

**48.1 Who gets the property.** `WpaBottomUpLocalProcessFunc` 1010daf0 runs per function in front of the optimizer.  It takes the property away
from every pointer parameter (`SSSetIsWpaNoRestrict` 100ceb40) but those `WpaIsRestrictByDesignParam` 101976c0 accepts:
- the hidden pointer to the object returned by value: `WpaSymIsHiddenParam` 10197720 → `EntryHasReturnUDT` 10095c30 looks at the NAME
  `__$ReturnUdt` of the first two parameters (an ordinary parameter with that name is treated the same way);
- `this` of a constructor, only with the option at TLS+0x123f4 on (whole program; off in this game);
- a parameter with a recorded answer (`WpaCodeGenParamIsRestrict` 101016d0, whole program).
A pointer VARIABLE keeps it only while every definition is the constant 0 or the result of a restrict call (`WpaBUProcessDefinitions` 1010df20;
`WpaTupIsRestrictCall` 10103640: callee declared `__declspec(restrict)`, i.e. malloc, not operator new).  `__restrict` on the variable
(`WpaSymIsUserRestrict` 1010dab0) needs neither.

**48.2 Which uses end it.** `WpaBUProcessUses` 1010dbb0: a use as an address (bit 0x100 of the operand) or in a compare is harmless, also through one added
offset with a single reader (`WpaBUTupUsedInRestrictSafeContextOnly` 1010e6a0: 0x52c / 0x52d, end in an address or a compare); being an argument
ends it unless the callee's parameter is known as unaliased (`WpaBUOpargIsRestrict` 100cf640), being stored ends it, being returned ends it for all but the design
parameters (case 0x528).  Probe `slotp.cpp`: used as an address and returned: kept; argument, argument + 8, stored: lost; compared with a
value from memory: kept; with `__restrict` written, being an argument does not matter.

**48.3 What it changes.** `ComputeSymPointsAtSets` 100708f0 gives such a pointer an object of its own, so in the first copy pass and in the scheduler accesses through
it pass every other access.  `MscRVOProcessFunc` 10095540 replaces the one local object that is copy-constructed into the hidden pointer by the
pointer itself, so `return R(..)`, a named object, class or plain struct all give one code.  A struct assignment into such a place writes its last two parts in the other order
than single field copies do.

**48.4 Inverse.** Bytes show only that the pointer comes back.  Option `slot` of the lifter (default on for the SECOND parameter, a member function that returns an
object; `Lift.slotof`, `kept_safe` = 48.2): `alias` answers no for the pointer against anything else, the parameter is printed as `PR` (`typedef P_* __restrict PR`), which
gives the same code as the by-value form.  `return this` looks the same for the first parameter: only an axis (`slot=01`).  Of 8,000 functions 231 texts change with it: 110 exact against 132 with the plain parameter, so it is no default.  72 of 5,000 functions hand back their second
parameter.  Measured on 8,000 functions: 9 exact only with it, none lost; without the condition 48.2 two were lost (0x142078150, 0x14221f3d0).
Alternative `free` (rcalt.unaliased): any pointer the text reaches memory through as an unaliased one, or back; on 146 functions the
reader had missed it alone solved 2 and brought 3 nearer.  rcmem knows the type (`R<name>` = an object of its own).

## 49. A way out that was folded away shows in the frame; a dead read of a whole struct (2026-12-23)

**49.1 The mark.** `MdmFlagUnsafeForStackPackParams` 10072750 (29.1) runs in the first setup phase and tests the bit vector +0x9c of the entry record ("block lies on every
way"). A condition that an expanded helper turns into a constant (`static bool f() { return false; } .. if (f()) return;`) is still a branch then, so no block behind it lies on every way and no
parameter is taken off the list: a local of at most 8 bytes goes behind the homes of ALL parameters although a parameter with a free home is read plainly on every way. The
branch itself is folded later and leaves nothing else. Probe forms: `if (hf()) return;` in front of everything, helper returning the constant false.

**49.2 Inverse.** Option / axis `fold0` (`Lift.vanished`, text function `wayout`): default when the contradiction is found, "0" off. The cell must be free: neither an object nor a
variable whose address is taken, and not a cell the register saves pass over (`MdmUsesOneParamHomeLocation` 1008fc00: something that is stored and never read lies there, 29.14 d). That last condition
came from reading `ColorStackElements`; without it 8 of 27 functions got worse.
8,000 functions: 18 texts change, exact 3 with / 2 without, fewer rows 13, more 1. A template family of the scripting layer (0x142107c80, 0x14228cc20, 0x1422cade0, 0x141361160) is exact in the whole reader with it.

**49.3 Dead struct read.** `mov rax,[rax]` whose value nobody reads, into the pointer's own register: a whole struct with volatile content read and thrown away (`(void)*(volatile T*)p`). A scalar volatile read takes another
register (probes `dead1.cpp`, `dead2.cpp`; the pointer still lives at the read of a scalar, the struct read is one tuple that ends it). 58 dead loads in 30,000 functions, 8 of this form: noted, not written.

**49.4 Values nobody reads at all**: 389 of 19,499 functions (2.0 %) hold a register definition without a reader: a load written again 115, a register copy at the end of a block 78, a copy written again 53, a constant 16. No rule.

**49.5 Eight-byte arguments.** `LoLoadArgIntoReg` 10147ae0 moves an argument into as much of its register as the argument has bytes. So an 8-byte `mov` into an argument register proves an 8-byte parameter, whatever type was stored in
the place before (a union handed over by value). Option `arg8` (`Lift.moved8`), for callees without a known type only.


*Sections 50 to 54 are the notes of five agents (2026-12-23), in their own words, one per group of source forms the reader could not produce. "Read" in them means the agent
read the routine. Checked by me in the compiler's code as well: `LoCheckCallRetToJmp` 1016cfe0, `LoLoadArgIntoReg` 10147ae0, `CgiMemcmpUnroll` 1014f260, `GoptSingleUseCopyProp` 1010c770 (definitions and
uses are counted at symbol + 0xc, the base symbol), `GoptSingleUseCpropDef` 101a7ba0, `MscQuestionToAbs` 1018ed30 (not for == and !=, one arm a negation, compare against zero), `LoCorrectRelativeCCForNanCompare` 10186360.
They correct earlier sections: 28.7 (`mov eax,1` does not prove a 4-byte variable: `E ? 1 : 0` into a byte variable gives it too), 30.3 (a value is read again in front of the operation inside an arm as well),
39.1 (an object pointer can stand where its base gets its value). `movzx r32,m8; test r32,r32` is a variable with a second reader, not a volatile field.*


## 50. Width and sign of integer variables, conversions, constants in variables (agent typ; merged into rc (8e66c6c))
Merged into `rc/` on 2026-12-23 (the copy this was written in is not kept; listing of a probe: `scripts/pr.py FILE`).
All rules in own words; a rule without a routine is marked "not verified in the code".

### 50.1. What the compiler does with widths (read in the code)

**SizeOpt 10143160.** Clears the per-symbol width facts, then for each block `SizeOptBlock` 101431d0: a forward pass
(`SzoHiZero` 10143220) and a backward pass (`SzoHiGarbage` 10143a50) take turns until neither changes anything (50 rounds at
most), then `SzoShortenToWord` 10143870, then `SzoWidenImmediates` 10144c30 (one `SmdWidenImmediate` 10146a90 per instruction).

* Forward facts exist only for values with ONE known definition (temporaries). `SzoInstrHiZero` 10143670 knows how many upper bits are zero for:
  a conversion, AND (the larger count of both sides), OR (the smaller), an unsigned right shift by a constant. Everything else
  counts as 0. A second fact, "the upper part is the sign extension of the low 32 / 16 / 8 bits", comes from 10143620 / 101437d0 / 10143820.
  **A variable with two definitions, or one that is read twice and therefore kept, has no facts: its compares stay 4 bytes wide.**
* `SzoResizeCmp` 10142bc0 tries the sizes 1, 2, 4 for a compare: (A) both sides have at most 8w significant bits and the relation is
  unsigned or an equality (`SzoUnsignedCC` 101aa370); (B) both sides have fewer than 8w bits, or are sign extensions of the low part: any relation.
* `SmdResizeWorthIt` 10142330 decides whether the narrower form is taken: a register result whose first reader takes more bytes is
  not narrowed (a shift count does not count as such a reader); 2 -> 1 always; a 4-byte compare -> 1 yes, -> 2 only when its left side is
  a conversion from 2 bytes or a 2-byte move; a 4-byte AND -> 1 only when its reader is a compare with 0, or with a positive power of
  two that is not the mask itself; a constant move -> 1 when the constant is not 0; other 4-byte operations never -> 1; 8 -> 1 yes; 8 -> 4 / 2 only for
  move / add / sub / mul / and / or / xor with a memory operand; an 8-byte compare never -> 4.
* Backward: operations are narrowed to what is read (`SzoInstrChangeable` 10144020, `SzoLeafChangeable` 10144250), masks and conversions whose
  effect nobody reads are dropped (`SmdRemoveHiGarbage` 10144470).
* `SmdWidenImmediate` 10146a90: a 2-byte constant is loaded into a 4-byte register, unless it is a shift count or fits a signed byte as it is
  stored. The value is widened as it is stored: 65535 of an unsigned operand gives `mov r32, 0xffff`, -1 of a signed one `or r32, -1`.

### 50.2. New defaults of the lifter (the bytes decide)

#### 50.2.1 `szo`: a narrow compare whose left side was made in 4 or 8 bytes
`and eax, 31; cmp al, 9; jle` : the AND is a 4-byte operation, the compare has 1 byte. Only `SzoResizeCmp` leaves this pair: a source operation in 1 byte
gives `movzx eax, [m]; and al, 31`. So the compare is written in the width of the operation: `(x & 31) > 9` with an int x. Condition: the left side is a
conversion of a 4- or 8-byte AND / OR / SHR whose upper part is known clear (`bitsof` in rcszo.py = the facts of SzoInstrHiZero, also through a variable with one definition), and the constant fits
the bits of case (A) or (B). Second case: a 1-byte AND of a 4-byte load whose result is compared with a power of two that is not the mask: AND and
compare in 4 bytes (`SmdResizeWorthIt`, probe p1 `==8`).
Probe p1.cpp: signed `jle`, unsigned `jbe`, `==9`, `==10 with mask 143`, `==8`, the 1-byte forms, the 8-byte forms.
Rows: 0x14215e280, 0x140bca390, 0x1420e68e0, 0x140b1adb0, 0x14215e9a0, 0x14182f150 2 -> 0 each.

#### 50.2.2 `word`: a 2-byte compare with a constant in a register is unsigned
`mov ecx, 0xffff.. ; cmp [m], cx`: SmdWidenImmediate loads the constant into 4 bytes as it is stored; bit 15 set and the upper half clear = the compare is of an unsigned
short, also for == and !=. (Was only used for arithmetic, function `inreg`.) 0x142489a60 2 -> 0, 0x1424b3150 the form is right, the register is not.

#### 50.2.3 `argb`: an argument of 1 or 2 bytes
`movzx edx, bl` in front of a call where bl is a byte value that was already clean (`movzx`, a byte operation) = the PARAMETER of the callee has 1 byte; a callee with a 4-byte parameter
gets `mov edx, ebx`. Two equal byte constants side by side (`g(a, 1, 1)`) give `mov r8b, 1; movzx edx, r8b`. Probe p2.cpp (byte variable kept over a call, u1 / u2 / u4 parameter; masked call result; direct loads and direct results: the same
bytes for both, no rule).  Rows: 0x140daf9c0 -> 0, 0x140466660 1 -> 0, 0x1429703a0 2 -> 0, 0x1404b9750 4 -> 0, 0x140f6ed70 1 -> 0.
The place of the movzx decides between the two readings (0x141f451c0, both texts compiled): the arguments are moved from the last one to the first, so with a 2-byte parameter `xor r8d, r8d` (third argument) stands in front of `movzx edx, bx`; a conversion written in the argument
(`(u4)a2`) is computed before the moves: `movzx edx, bx; xor r8d, r8d`. A movzx in front of the constant of a later argument stays a conversion.
Routine: `LoLoadArgIntoReg` 10147ae0 (read): the argument goes into the part of its register that is as wide as the argument itself (`RegGetSubReg` with 8 * size), with a move of that width.
A 1-byte register move is written `movzx r32, r8` later; which peephole does that is **not verified in the code** (probe only).

#### 50.2.4 `bsign`: the sign of a byte variable comes from its readers that extend it
A copy `movzx r32, r8` of a byte variable is how a register of 1 byte is copied and says nothing about its sign; `movsx` at a reader does. The class of the copy's movzx is no longer carried to the readers. 0x140da3d60: movsx right (2 rows left are another form).

#### 50.2.5 `cmov1`: a byte variable that a conditional move writes
There is no 1-byte cmov (rc_passes 28.5): `movzx ecx, bl; ..; cmove ecx, r14d; movzx eax, cl` = `u1 v = w; if (..) v = 1; return v;`. The move writes 4 bytes, but its source is a constant or a value of 1 byte and only the low byte is read:
the variable has 1 byte (the missing 1-byte cmov is taken from rc_passes 28.5, not read again). At least one definition must be a `movzx` copy of the narrow width (a constant alone in a 4-byte register would be made in the byte register: `xor al, al`). 0x140da46c0 4 -> 0, 0x140621c80 6 -> 1.

#### 50.2.6 `cshare`: a register that holds the constant already does not widen the variable
`mov ecx, 0xffff; cmp rax, rcx; cmovbe cx, ax`: the compare reads 8 bytes of the register, but every definition that reaches it is the constant (`GrgRewriteImmedAsReg` 10188c00, read: a constant is looked up by its two 4-byte halves alone, whatever the width of the use; the one register it gets
takes the widest size that is needed). The reader is the constant itself, the variable keeps the 2 bytes of its other readers.
0x1400c1310: the variable of the first minimum is now u2 as in the true source.

#### 50.2.7 `uword`: 65535 or -1 stored in 2 bytes
`mov eax, 0xffff; mov word ptr [m], ax` = the source stores 65535 into an unsigned short; `or eax, -1; mov word ptr [m], ax` = -1 into a short (SmdWidenImmediate). 0x140309420 1 -> 0, 0x1417225a0 7 -> 6, 0x141d72be0 9 -> 7.

#### 50.2.8 `ret1`: a result of 1 byte
On some way the last write to rax in front of the `ret` is a write to al alone (`mov al, 1`, `xor al, al`, `and al, 1`): the result type has 1 byte (`LoReturn` 1018d940, read: the value is moved into the part of rax that has the size of the return operation). 0x1401cfa70 5 -> 2 (the rest is `repz ret`).

#### 50.2.9 `imm16`: a 2-byte compare with the constant in the instruction
`cmp dx, 0xffff`, `cmp word ptr [rcx], 0x165`: SmdWidenImmediate 10146a90 loads a constant of a 2-byte compare into a register when it does not fit a signed byte. One that stands in the instruction was the constant of a
4-byte compare: `(x & 65535) == K`, made narrow afterwards by `SzoResizeCmp` 10142bc0 (4 -> 2 only when the left side is a conversion from 2 bytes or a 2-byte move, SmdResizeWorthIt). 0x14230af70 7 -> 0, 0x141b014dc 7 -> 5 (other cause left).

#### 50.2.10 `twob`: a 4-byte compare that SizeOpt left alone
`movzx eax, byte ptr [m]; test eax, eax` and `and eax, 3; cmp eax, 1`: the value has at most 8 bits, so SzoResizeCmp would have made `cmp byte ptr [m], 0` / `cmp al, 1` of it. It knows the clear upper part only of a TEMPORARY:
`SzoLeafHiZero` 10142fc0 (read) returns the noted zero bytes only when the symbol is the kind that lives in one block (field +18 of its record), 0 for a variable of the source. A variable with ONE reader is copied into the reader
(GoptSingleUseCopyProp 1010c770), so it had a second reader, which went after SizeOpt: `v == 0 || v == 1` that became `v <= 1`, `if (v) {.. if (v) ..}`, `v ? v : v`. Written as `v = ..; v = v ? v : v; if (v <= 1)` (the form of option hold).
Probes p8.cpp, p9.cpp (30 forms: expression, bit field, switch, two tests, signed / unsigned): the variable read twice gives the 4-byte compare, every expression the narrow one; `switch (x & 3)` keeps 4 bytes as well.
0x140d74d70 1 -> 0, 0x14209a120 4 -> 1, 0x1422a3f80 18 -> 16.
Not used yet: the opposite, a NARROW compare of a register with several readers = the expression was written out at each reader (a temporary of the optimizer), not kept in a variable (`run/szocen.py` counts them).

#### 50.2.11 `mixw`: a variable read in 4 and in 8 bytes whose definitions differ in width
A web with `movsxd r64, r32` definitions AND 4-byte definitions, every 8-byte reader reached by the extensions only: one signed 4-byte variable, the extension belongs to the 8-byte readers (`(s8)v`).
Decided by the place of the definitions; the merging of the two registers: **not verified in the code**. 0x1428f4db0 61 -> 19 rows, 31 -> 10 lines.

#### 50.2.12 `dem4`: an 8-byte difference that is only read in 4 bytes
`sub rax, rcx; sar rax, 2` with every reader taking eax: SizeOpt never narrows an 8-byte shift to 4 (`SmdResizeWorthIt` 10142330, read), so `n = (u4)((P - Q) >> 2)` and an 8-byte variable converted at each reader are the same bytes.
All definitions are 8-byte operations and at least two readers take 4 bytes: the variable gets 4 bytes, the conversion stands at the definition. No trace in the bytes by itself; it is the form of the true sources of 0x1402d7870, 0x1410c4330, 0x14111dea0, 0x1408b0690.

#### 50.2.13 `cmp8`: `cmp r64, imm` of a value that was made in 4 bytes
`lea ebx, [rax + 0x19]; cmp rbx, 0x20; jb`: a conversion at the compare (`(u8)v < 32ui64`, v of 4 bytes) comes out as `cmp ebx, 0x20` (probe p10.cpp: signed and unsigned, one compare and two), so the variable itself has 8 bytes. Only for a constant (in the
instruction or in a register that holds nothing else) or `test r64, r64`; against another register the conversion leaves `mov eax, ecx` and proves nothing. An equality compare is 4 bytes wide either way (SzoResizeCmp 10142bc0, case A) and shows nothing.
0x142975590 8 -> 0. The place where the compare drops the conversion: **not verified in the code** (OptPopLengthConvert 1004bbf0, read, handles add / sub / and / or / xor and shifts, not compares).

#### 50.2.14 Addition to 2.10
Counted over 3000 random functions (seed 77, `run/szocen.py`): 64 compares are read back by `szo`; only 2 of them have a variable with two readers on the left side (0x14218e6f0, 0x1423a4700). The opposite rule is rare.

### 50.3. New alternatives

#### 50.3.1 kind `type`: the type of ONE variable or parameter changed as a whole (rctype.py)
`retype(v, T)` changes the declaration (or the head line), every definition and every use together; a use keeps the type it was read with. A wide type puts the conversion at the definition, a narrow one at each reader.
Types offered (`kinds`, at most 3 per variable): every type a definition converts FROM and every type a reader converts TO; for a variable that only takes constants and truth values also 1 byte <-> 4 bytes. Nothing for pointers, objects, variables whose address is taken.
Why only these: SizeOpt and the conversion rules of the optimizer move a conversion between the definition and the readers or drop it; a type for which no conversion stands anywhere would have left one.
Sweep over 381 missed random functions (seed 501) with ALL types for all variables, 18976 texts, 42 did not compile: 5 exact by one change (0x1403ef2e0 u8 -> s4, 0x141048ea0 s4 -> u4, 0x1426d7e50 u4 -> s1, 0x1403827f0 parameter s4 -> s8, 0x141ec2f30 s8 -> s4). The many "improvements" of pointers to 4 or 1 byte are false: the address is cut, rows fall because code disappears.

#### 50.3.2 `own` for two types of the same width
`w = f(v)`, v dead afterwards: the same variable assigned again; v may be a PARAMETER ("the new value is written into the parameter"). It gave up when the lifter had guessed `P` for one and `s8` / `u8` for the other. Now one of them takes the other's type first.

#### 50.3.3 `choice` with a constant that stands in the variable already
`v = 1; ..; if (c) v = a;` also as `v = c ? a : 1` (the front end's nameless value; `cmovcc` into the register that has the 1): used by min / max written out.

Also in `type` (later additions): "type all v..": every 8-byte variable whose definitions only extend 4-byte values narrowed TOGETHER (a source writes its indexes one way); variables written `struct { T o; } v` (alternative local) are
retyped as well; a `P` variable that only extends 4-byte values counts as an index; 1- and 2-byte variables also get the 4-byte type; `sign` (-1 as 4294967295u) also turns the variable that receives the constant unsigned.

#### 50.3.4 `behind`: one store behind both ways
`if (c) { A *p = x; } else { B *p = y; }` came from `v = x / v = y; *p = v` (the block with the store is short and is copied to both ways) or from `*p = c ? x : y`. Three shapes are recognised: if / else, `if (c) { ..; return; } ..` with the
same end, and equal last statements behind the stores. `xor eax, eax; mov [m], al` alone is read as memset; beside `mov eax, 1; mov [m], al` it is the other half of `*m = c ? 1 : 0` (an int choice: 4-byte constants, probe p3 / p4).
"store behind": 0x141361160 3 -> 0 lines, 0x14128b670 8 -> 3 rows. "store of the choice": 0x1408208d0 2 -> 0, 0x1405d70c0 2 -> 0. The routine that copies the block: **not verified in the code**.

#### 50.3.5 `choice` "truth value given": a logical value handed to a 1-byte parameter
`if (E) v = 1; else v = 0; f(v)` -> `f((u1)(E))` with the parameter u1: `mov dl, 1` / `xor edx, edx` (the 1 is a byte, the 0 is not); a u1 variable gives `mov dl, 1 / xor dl, dl`, an int one `mov edx, 1`. Probes p3, p4. 0x140ea17a0 3 -> 2 (the rest is the place of a load).
The routine that makes the two constants: **not verified in the code** (front end value of && / ||).

### 50.4. Same bytes, no trace (checked with probes)

* unsigned `(n + 4 - 1) / 4 * 4` and `n + 3 & ~3` (p5.cpp, 4 and 8 bytes; signed ones differ).
* `f(4294967295u)` and `f(-1)` as an argument: `or edx, -1` both; stores of 4 bytes both; a RETURN of 4294967295u is `mov eax, -1`, of -1 `or eax, -1`; an 8-byte 4294967295 is `mov edx, -1` (p6.cpp).
* the guard of a loop as `0 < n`, `n > 0`, `i < n` with i = 0 (p6.cpp, signed and unsigned).
* direct loads and direct call results handed to a 1-byte or a 4-byte parameter (p2.cpp).

### 50.5. Measurements

* **Vocabulary** (`run/vocab.py`, 57 functions of the list that are not exact already, the state before the options imm16, twob, cmp8 and before 3.4 for memset / implied else, 3.5): lines left 1049 -> 961, functions at 0: 0 -> 3 (0x140ba70d0 2 -> 0, 0x141361160 3 -> 0,
  0x140da46c0 3 -> 0), 18 better, 1 worse (0x14086de60 62 -> 64). Large steps: 0x141758d20 16 -> 4, 0x1428f4db0 31 -> 10, 0x1409ff5b0 53 -> 37, 0x14184e9a0 28 -> 19. Files `runs/low/typ_voc0.jsonl`, `typ_voc1.jsonl`.
* **All defaults together** (13 options = 0 against the default, first text only, `run/optcmp.py`): see the table; seed 177 found one loss (0x141f451c0, option argb), which gave the order rule in 2.3.

  | 1000 random functions | texts that change | exact with / without | fewer / more rows | newly exact | lost |
  |---|---|---|---|---|---|
  | seed 77, 24-900 B | 25 | 6 / 2 | 17 / 2 | 0x14229e150 (12 -> 0), 0x1423a99a0, 0x1421c3580, 0x1422af520 (2 -> 0) | none |
  | seed 177, 24-300 B | 12 | 7 / 0 | 11 / 0 | 0x142240730, 0x1422405e0 (7 -> 0), 0x1418d2630, 0x1422408f0 (9 -> 0), 0x1416e67e0, 0x14215fa00, 0x14219a040 (2 -> 0) | none |

  More rows at seed 77: 0x141b355a0 26 against 16 (ret1: the result type is right, the result variable of 1 byte is missing; exact with the axis exit = one), 0x140d3e270 32 against 31 (cmov1).
* **Whole reader** (20 s per function, same limit before and after, machine busy with the other lanes). 28 functions of the list: rows 578 -> 545, exact 1 -> 3; newly exact 0x1400c1310 (4 -> 0), 0x14128b670 (5 -> 0); fewer rows 0x141758d20 14 -> 1, 0x1409ff5b0 5 -> 1,
  0x1412d9230 6 -> 4, 0x14188ab20 65 -> 52; two worse, 0x1408eaae0 30 -> 32 (871 bytes) and 0x141ea4320 179 -> 185 (890 bytes): their first texts have the same rows with and without the 13 options, so the difference arises in the search (2581 texts against 3055, 1279 against 1234; more alternatives or the load of the machine, not separated); the other 20 unchanged. Outside the list, functions on which a rule had been found (chosen, no random sample): 0x140ea17a0 1 -> 0, 0x1408208d0, 0x1405d70c0, 0x14230af70 2 -> 0. 0x14209a120, 0x142975590, 0x140d74d70 and 0x140da46c0
  were exact before as well, by an alternative or an axis; now the first text is right.
  The heavy run (`typ_a0`) was ended by me after 15 of 19 functions because it passed 4 minutes; the rest by `run/few.py` (one process). Not run on the other 36 functions of the list (3 of them are exact already, next line).
* 3 functions of the list (0x141435740, 0x141436e10, 0x14144c2c0) are exact by option `rb` alone: the stored results are older than that option.

### 50.6. Tried without success

* A type of 4 or 1 byte for a pointer: rows fall because the code disappears, the text is wrong. Pointers get no type.
* A shift by 24, a bit field, a volatile byte as the origin of `movzx eax, byte; test eax, eax` (p7.cpp): all three give other bytes.
* 0x141758d20, the last row (`lea eax, [r9 + r8]` against `[r8 + r9]`): operands of the sum swapped, declarations swapped: no change. 0x1409ff5b0, the last row: `mov rax, rbx` in front of the return, no alternative changes it (177 tried).
* 0x1408b0690, 0x1410c4330: the 4-byte difference is now the default (2.12), the rows do not move (11, 2): other forms are missing beside it. 0x1402d7870: the true type of the variable is offered (`type v6 u4`), the whole reader was not run on it.
* 0x140e92750 (`base + (s8)i * 8` against an induction variable), 0x1402f2df0 (four 4-byte zeros against two 8-byte ones), 0x1408c9cb0 (compare with a variable that holds a constant; copies `w = v`): no gain.
* 0x14067cda0, 0x141720750: the pattern of 3.5 is not recognised.

### 50.7. Open

* A result variable of 1 byte with a conditional move: `xor al, al; ..; movzx eax, al; cmovge eax, ecx` (0x141b355a0, first text only; the whole reader has it with exit = one).
* The result of an inlined function of type bool: `mov ecx, 1; movzx eax, cl` (0x141720750).
* A frame cell of 2 bytes stored with one immediate = two fields of 1 byte (0x140a93040, 0x140ebc080).
* Copies `w = v` of a parameter that an inlined helper takes by value (0x1408c9cb0, 0x1412d9230, 0x140c31f90, 0x142107c80, 0x1424d4880).
* One variable for several webs together with a type (kinds `apart` / `own` + `type` as ONE change): 0x1401ac2d0.
* A narrow compare of a register with several readers = the expression written out at each reader (2 of 3000 functions, 2.14).
* Not read: GoptSingleUseCopyProp 1010c770, PpEliminateMoves, the peephole that writes a 1-byte move as movzx, the block copying behind 3.4, where a compare drops the conversion of an operand (2.13), the front end's value of && / ||.

### 50.8. Statements that were wrong or incomplete

* BRIEF: the lifter's options are `self.opts`, not `self.opt`.
* voc1 / far2 are older than option `rb` (3 functions of this list are exact by now).
* rc_passes 28.7 "`mov eax, 1` proves a variable of 4 bytes": it also comes from `E ? 1 : 0` stored in a byte variable and from an inlined function of type bool.
* The lifter took `movzx r32, m8; test r32, r32` for a volatile field: a volatile read gives `test r8, r8`; the form is a variable with a second reader (2.10).
* The class of a byte copy's movzx was carried to the readers and hid a signed byte (2.4).
* The task: `((n + 4 - 1) / 4) * 4` leaves no trace against `n + 3 & ~3` for unsigned n; the vocabulary counts such a pair and `0 < n` against `n > 0` as differences, the bytes are the same.
* The form "tags" (`mov r8b, 1; movzx edx, r8b`) also comes from two equal byte constants side by side.

### 50.9. Files

Changed: `rc/rclow.py`, `rc/rcread.py`, `rc/rcalt.py`, `run/optcmp.py` (prints "more rows by default" too). New: `rc/rcszo.py`, `rc/rctype.py`, scripts `run/` (pr = listing of a probe, exeasm = listing of a function, rr = rows of the first text, apf = every alternative on a stored text,
sbt = replacements in a stored text, fd, few = whole reader in one process, smoke, szocen, typcen, sweep, snap). `rc0 run0 rc1 run1 rc2 run2 run/few0.py` are frozen states for the measurements and can be deleted.


## 51. Conditions, joins, merged tails, loops (agent flo; merged into rc (8e66c6c))
Merged into `rc/` on 2026-12-23. Changed: rc/rclow.py (six lifter rules), rc/rcalt.py (share, call of the
new module), rc/rcread.py (LATENT), new rc/rcways.py (alternatives), run/subl.py (string.h for memcmp).
Every option: "0" = off. "Exact with / without" = first text of the lifter, no search.

### 51.1. What the late flow routines do (read; which source forms end as the same blocks)

- **FgTryTailMerge 100b6d60** (at `jmp L`, not in PGO mode 1). The stretch in front of the jump and the stretch that falls into
  L both get a dependence graph; from the end upwards ready nodes that match are paired in ANY order the dependencies allow.
  One matching instruction is enough, there is no size limit. The jump then goes to a new label in front of the merged part and
  its copy disappears. Helpers read: FgDagFindStartTuple 100b8c60 (a stretch goes back at most 30 tuples; ends at pragma-like
  tuples, a switch, a jump with flag 8; with the speed flag it may begin AT a conditional branch, not go past it),
  FgMdInstrsMatch 100b53a0 (same op, equivalent operand lists, same type bits; calls also compare one word more; jumps: same
  condition and the same or neighbouring labels; labels never).
  Forms with one result: `if (c) { A; X; } else { B; X; }`, `if (c) A; else B; X;`, `.. { A; goto L; } B; L: X;`. So a
  statement at the end of both arms and the same statement behind the if are one thing: alternatives `fork` / existing `join`.
- **FgTryCommonTailMerge 100b4d10 / FgDoCommonTailMerge 100b4e10**: all pairs of UNCONDITIONAL jumps to one label, repeated while
  something merges. Compares backwards in STRICT order (no dependence graph). With the speed flag merged only when one of the copies
  is a WHOLE block (FgTailMergeWithoutCheck 10197990: an unconditional jump or return stands in front of the common part, or a
  conditional branch round the jump) or the common part is larger than 20 bytes; for size more than 2 bytes. Three out-of-line
  pieces (1029cafe, 1029cb16, 1029cbbe) not read.
- **FgTryCommonHeadMerge 100b2a00 / FgDoCommonHeadMerge 10177ff0**: despite the name also a merge of equal code in FRONT of jumps to one
  label, for labels nothing falls into. Strict order, ONE instruction is enough, no size and no speed condition; user labels (goto of the
  source) prevent it. The common part moves in front of the label. So equal last statements of arms that all jump to a label nobody
  falls into always end as one copy: writing them once or in each arm is free, the bytes do not decide.
- **FgTryLoopInversion 100b48c0**: only when the speed flag is OFF. No meaning for /O2 functions. Dropped.
- **FgJumpInvert 10048620, FgFixInvertedBranches 100b4140**: `jcc A; jmp B; A:` becomes `jncc B; A:`; early and late version. So `if (c) goto A; goto B; A:`
  = `if (!c) goto B;`: only the condition's turn is free, nothing to add.
- **FgAdjustJumpToExitGoto 100b3fc0**: a jump to a label that leads directly to an exit becomes a copy of the exit tuple. Says nothing about the source.
- **FgCodeMotion 10048d90** (with FgCanMoveCode 10049530, FgSafeLocation 10049620): (1) `jmp L` where nothing falls into L and L lies behind
  the jump: the code between goes behind L's stretch, the jump disappears; (2) a plain jump whose target stretch (up to its own jump) is at most
  20 bytes with the speed flag (2 for size) gets a COPY of it; (3) stretches that end in a call that never returns move to the end of the function.
  (2) is what doubles small epilogues: `movzx eax, sil; mov rsi, ..; add rsp; ret` twice = one `return v`.
- **FgRemoveRedundantJcc 101c2520**: from a conditional jump on over removable labels and instructions that leave the flags alone to the next jump. Same target right behind: the
  conditional jump goes. An exit right behind: it becomes a plain jump. A conditional jump on the SAME flags: gone when the first one's fall-through makes its outcome certain (table of condition codes that follow from
  each other), or a plain jump when it is the inverse. So two source tests of one comparison (`if (a > b) .. if (a <= b) ..`) can end as one; the bytes do not show it.
- **FgRemoveChainCondUncondBranches 100b34b0**: a conditional jump directly followed by a plain jump to the same label goes, its compare stays: that is the origin of a compare or `dec reg` nobody
  reads (`dec eax; je L; jmp L`, 0x1424d4880).
- **FgCoalesceLabels 100b2c30**: labels in a row become one, a user label is the one that stays. **FgTryEpilogMerge 101c27c0**: for a label whose stretch ends at an exit (label
  used fewer than 101 times) all merges of above are tried again. **FgCheckConditionalInversion 10186020**: which single instructions have an inverse (setcc, cmovcc). None has a source form of its own.
- FgFixJccToJcc / FgCompareMerge: rc_passes 20.2.

#### Tests with a known outcome (read for rules `two`, `zero2`, `cyc`)

- **GoptConstantFoldCompareBlk 101119f0** (also called without copy propagation by GoptQuickConstantFoldCompare 101119c0): for block B with a
  conditional branch it follows each way out over at most 10 plain jumps and at most ONE assignment to the first real tuple. When that is a
  compare whose branch follows without side effects, the way is led past it if the outcome is known. Known means: (a) after copy propagation both sides
  are constants, or (b) B's own compare has the SAME two operands (also exchanged) and the condition code is the same or the exact inverse.
  Nothing else is concluded: `n != 0` says nothing about `0 < n` (unsigned), and for < > also the signedness must agree.
  Further conditions: the second compare lies LATER in block order than B; it is not in a loop that B is not in.
- **GdfInsertAssertions 100c0280 / GdfInsertAssertion 100bf0f0**: behind a compare + branch both ways get the fact as an "assertion" tuple (one opcode per
  condition code: ==, !=, and the four relations; HshGetAssertionOpcode 10164f90). NO assertion when an operand is a temporary with a known definition
  (a loaded value or a computed one that is not a variable). An assertion on `[p+m]` belongs to that operand, HshEnterAssertion 100a2cf0 hangs it on the
  kill list of its symbol. HshCompareAssertion 10164f30 looks up exactly the opcode of the later compare: again no implication between codes.
  Also a `!= 0` assertion for an address that was used to load or store.
- So a second test that STAYED in the machine code proves that the two tests ask different things: other operand (memory against
  variable), other code (`!= 0` against unsigned `0 <`), or something in between that kills the fact. The reader's default `vain` knew the first
  kind (new variable) and the third; the forms below were missing.

### 51.2. Lifter rules (defaults: the bytes decide)

#### 51.2.1 `zero2`: `if (n) { for (i = 0; i < n; i++) ..`
Routine: GoptConstantFoldCompareBlk 101119f0 (b), read. Condition: a second test `v != 0` / `v == 0` of a register whose outcome is known, whose
"go on" way leads (over blocks with effect-free assignments only) into the head of a counting loop that ends with an UNSIGNED `i < X`, X = the same variable or the
same memory. Form: the second test is written `0 < n` with the unsigned type (method `loopguard`). FgJumpInvert / the machine
lowering turn `ja` against 0 into `jne` later (seen in the bytes; the place of that change not read).
Probe: 0x140895ba0, four hand forms (inner `while (i < n)` under the outer if; `0 < n`; `i < n`; the outer if with u4): all 0 rows; `n != 0` twice: 10 rows.
Numbers (functions with a second test, 70,000 of 24-900 B looked at by disassembly, seed 77: 164 have one; sample 100 without a call in between + 58 with):
100: changed 37, exact 23 with / 0 without, fewer 34, more 3 (each by 1-2 rows), lost 0. 58: changed 2, fewer 1, more 0.
Fresh sample not looked at before (70,000 more, seed 78: 154 with a second test, 90 new): changed 28, exact 19 / 0, fewer 27, more 0, lost 0.

#### 51.2.2 `two`: `if (p->m) { w = p->m; ..call / lock.. if (w) ..`
Routines: GdfInsertAssertion 100bf0f0, HshEnterAssertion 100a2cf0 (read): the fact belongs to the operand `[p+m]`, not to w. That both loads become one (the load merge of
GlobalOptimize) is seen in the bytes, not verified in the code. Condition: the definition of v is a memory load directly in front of the first test `v cmp const`, it is the only
definition that reaches the second test, v is live in exactly one arm of the first test and that arm is entered only from there. A call inside the address is kept in front in a new
variable. `vain=two` forces it.
Probe: 0x14203d640 (3 hand forms), 0x140db4840 (2 hand forms): all 0 rows, before 2.
Numbers: 58 functions with a call / lock between the tests: changed 33, exact 15 with / 0 without, fewer 24, more 7, lost 0. 100 others: changed 13, exact 4 / 0, fewer 9, more 2, lost 0.
Fresh sample (seed 78, 90; one of them, 0x14203d640, is the function the rule was written from): changed 28, exact 9 / 0, fewer 23, more 2 (0x140f6d800, 0x140f21050), lost 0.
The "more" group: 0x140f213a0, 0x140f20f60, 0x140f21130 (4 -> 15, 15 -> 17, 16 -> 21: right structure, registers differ), 0x141cf5830 (3 -> 10, registers; with the counter's result tested directly instead of through v2 it is 0), 0x142972f90, 0x140766a10, 0x140619e70.

#### 51.2.3 `cyc`: no way from behind a test may lead back to it
Routine: GoptConstantFoldCompareBlk 101119f0, read: a way is only led past a compare that lies LATER than the branch that knows the outcome. The reader's `unthread` (inverse of that folding)
also took ways that come from behind the test, so it made a `do {..} while` nobody wrote. Condition: p (the block whose way is led back) must not be reachable from q (the test).
Probe: 0x141c6d360 (member-wise compare, two pointers: `if (a && !b || !a && b) return false; if (a && b && !a->IsEqual(b)) return false;`) 15 -> 0 with the form of the source.
Numbers (100 functions with a second test, seed 77): changed 9, exact 2 / 0, fewer 9 (all of this family), more 0. 90 fresh ones (seed 78): changed 8, exact 3 / 0, fewer 8, more 0, lost 0.

#### 51.2.4 `below`: `if (v <= 0u) X;  if (v) ..` for a value out of an inlined function
Routine: GoptConstantFoldCompareBlk 101119f0 (a), read: behind `if (v == 0) X` v is the constant 0, a following `if (v != 0)` would be led past there. When the bytes still show the second test, the value went
through an inlined function that tested and returned its OWN variable: two assignments stand in front of the test, the routine looks over one. Condition: a test `v ==/!= 0` (4 or 8 bytes, integer) whose outcome is
known from an equality `v == 0` of the only way in. Form: the first test as `v <= 0` unsigned (same code `test; jne`, and no equality is known); a real inline function gives the same bytes but the reader cannot write one.
Probe: 0x142126450 (`c = next(p)` with `if (c == 0) --p;` inside): inlined helper 0 rows, `(u4)v <= 0u` 0, `!((u4)v > 0u)` 0, one copy 6, two copies written in the caller 6 (collapsed before), `v < 1u` 4.
Numbers: 100 functions with a second test (seed 77): changed 3, exact 1 / 0, fewer 3, more 0; 58 with a call in between: 0; 90 fresh ones (seed 78): 0. Rare.

#### 51.2.5 `cont`: the test at the end of a loop behind an if
Same routine, read. `do { ..  if (!c) X;  } while (c);` ends in the bytes as `test; jne head; X; test; jne head`: the way with c != 0 was led past the last test. `unthread` left the last test of a loop out, so the
reader wrote a goto into the loop. Condition (method `goon`): both tests compare the same operands, one way leads from the first to the last, nothing sets the variable in between.
Numbers: 100 (seed 77): changed 2, exact 1 / 0 (0x142126450, together with `below`), fewer 1, more 0; 90 fresh: 0. Rare.

#### 51.2.6 `mcmp`: `memcmp(&a, &b, n) == 0`
Routine: CgiMemcmp 1014edc0, CgiBestMemcmpExpansionMethod 1014ee70, CgiMemcmpUnroll 1014f260 (read): a constant length whose result only feeds a jump or a compare with 0 and that needs fewer than 4 pieces is
unrolled: pieces of 8 / 4 / 2 / 1 bytes, the LEFT side is loaded, `cmp reg, [right]`. A plain `a == b` of two memory operands loads the RIGHT side. Condition: ==/!= of two plain memory operands
of the same size 1 / 2 / 4 / 8 (not float) where the machine loads the left one. Not read: CgiMemcmpLoop 1014f900, CgiMemcmpLoopUnroll2 1024ce70, RdrConstMemcmpIntrinsic 101a9ad0.
Probe: probes/memcmp.cpp, n = 1..9, 12, 16 (`== 0`): 3 = 2+1, 5 = 4+1, 6 = 4+2, 7 = 4+2+1, 9 = 8+1, 12 = 8+4, 16 = 8+8, left loaded each time; `==` loads the right side.
Numbers: 0x141b84d70 2 -> 0. 1,491 random functions (seed 77): left loaded in 2, right in 69. 100 of 213 functions picked by disassembly (40,000 looked at): changed 3, exact 0 / 0, fewer 3, more 0, lost 0. Rare.
A memcmp of 3, 5, 6 .. bytes comes out as several joined by &&: merging them is not written (same bytes).

### 51.3. Alternatives (the bytes do not decide)

- **retw** (rcways.retwidth): `u4 f() { return (u4)v; }` against `u1 f() { return v; }` and back, from any text the search stands on. Before, the width was only
  the lifter's axis `rb`, so a search that started on the better scored u4 text could never come to the u1 text (it lost there by 15 rows before the loop flag was found).
  Routine: the front end widens the value at the return, FgCodeMotion 10048d90 copies the epilogue only up to 20 bytes (read): with u4 the `movzx` stays with the use.
  Probe / numbers: 0x1412d9230 6 -> 0, 0x140c31f90 6 -> 0; on the 27 other stored best texts where it applies 0 better (0 errors).
- **result into V** (rcways.into): the variable one return hands over takes the other returned values too, one return at the end. 0x140226a40 3 -> 0.
- **share return** (rcalt.canshare / alike): two returns are "the same" also when they differ only in casts, and a return equals what follows the enclosing blocks.
  Inverse of FgTryTailMerge (read) / FgEarlyTailDup (not read by me) for returns. 0x140dbc9a0 2 -> 0.
- **fork** (rcways.fork): statements behind an if at the end of both arms (and the default assignment in front as else arm), arms turned or not.
  Inverse of FgTryTailMerge 100b6d60. Offered only when a variable set in an arm is used behind, at most 30 lines. 82 stored texts: 1 better = exact (0x1404cc6e0 7 -> 0).
- **dup** (rcways.dup): a `goto L` replaced by a copy of the code behind L up to where the ways meet. Inverse of FgDoCommonTailMerge / FgDoCommonHeadMerge.
  36 stored texts with goto: none better, 19 the same rows. It only takes the goto out of the text (51 of our 158 stored texts keep a goto, 6 true sources do).
- **hole** (rcways.onehole): returns that differ in one address operand -> `V = X; goto L;` per arm and one return behind. Inverse of the copying of a small end (FgCodeMotion 10048d90, at most 20 bytes, read; and
  FgEarlyTailDup, named in rcalt.result, not read by me): the source has one statement that uses a pointer each arm sets. 0x141a51c10 29 -> 0 in the whole reader (together with `unshare all`; alone 38: it needs the search).

### 51.4. Tried without success, dropped

- Switch lowered as subtractions with a dead last compare (0x1424d4880; SwMdLowerSubSwitch 10155690): 7 of 40,000 functions (0.02 %). Dropped as too rare.
- 0x141896670 `if (0 >= n) n = 0`: four ways to write the clamp, all 4 rows; the difference is the register the result is computed in, not the test.
- 0x1410c4330 `if (size) v = data; else v = 0;`: both orders of the arms, 5 and 2 rows (2 before).
- `thr=0` / `thr=1` on the second-test families: not better than the rules of 2.

- 0x14133c5b0 (outside the list, 1 row: a `je` to a block that only jumps on): the flag form of the source (`result = true; break;` .. `if (!result)`) written by hand gives the same 1 row. Not solved.
- The two copies an inlined function leaves cannot be written in the caller (`a = v; b = a;` is collapsed before the tests are looked at, probed): hence the unsigned form of 2.4.

### 51.5. What is left on the list, by cause

- Inlined Find loops with a result variable each (0x140d1f820, 0x140a60cb0, 0x140eee710, 0x140df1050): ours shares the variable.
- Kept condition `b = false; if (..) b = true; if (b)` (0x14111dea0, 0x1408b0690, 0x14127da30, 0x141c601d0, 0x141c68f80): the assertion routes above remove the second test whenever both ways know the constant,
  so where the bytes still show the test something kills the fact or the value goes through a call; no general form found.
- Range check as two signed compares `6 > x || 10 <= x` against `(u4)(x - 6) > 4` (0x141a25520).
- `for (;;) { if (lo > hi) { mid = -1; break; } ..` against `while (v >= 0)` (0x141758d20).
- Constant-left compares (`0 >= n`) and `(x >> 31) == 0`: whether they change bytes was not checked.
- The volatile stand-in of a stored flag, registers, sum order, struct parameters: themes of the other agents.

### 51.6. Results on the list (47 functions of ag_flo.json)

- Whole reader (run/few.py, 18 s per function, two texts to start from; before = far2.jsonl): exact 0 -> 7: 0x14203d640 (`two`), 0x141b84d70 and 0x1421a5930 (`mcmp`), 0x140226a40 (`result into`), 0x1404cc6e0 (`fork`),
  0x140dbc9a0 (`share return`), 0x141a51c10 (`hole`). Sum of rows 931 -> 873. The unchanged modules (base2, same time limit) give 2, 2, 14, 3, 7, 2, 33 rows on these seven, so the gain comes from the changes.
  More rows than the stored run: 0x1424d4880 1 -> 3 (the unchanged modules give 3 as well: the stored text is of an older reader), 0x14188ab20 65 -> 68 (the unchanged modules give 65 in the same
  time: a worsening of the search, first text the same 86 rows; whether time or another way is the reason was not checked). 0x14086de60 54 with the unchanged modules, 48 now; 0x1408f54c0 32 / 30.
  Outside the list: 0x1412d9230, 0x140c31f90 (`retw`), 0x140895ba0, 0x142126450, 0x141c6d360 (first text) are exact.
- Vocabulary (run/vocab.py from the stored texts, before the rules `cont` and `below`): multiset of leftover lines 984 -> 987, in order 1,396 -> 1,319; none reaches 0 (before 0), byte-exact on the walk 0 -> 4. Lower:
  0x14203d640 3 -> 2, 0x1408c9cb0 5 -> 3, 0x140226a40 7 -> 6, 0x1424d4880 8 -> 2, 0x1404cc6e0 9 -> 5, 0x140dbc9a0 11 -> 7, 0x140942b60 31 -> 30. Higher: 0x1421a5930 16 -> 18 (a memcmp of 3 bytes written as 2 + 1, byte-exact),
  the four twins of 0x140d1f820 31 -> 36 (in order 65 -> 50: the walk took another way). The alternatives reach more functions than the count shows: 7 functions went to 0 rows with 2 to 7 leftover lines, because
  different lists give the same bytes. The distance to the one true list is a poor measure for forms the late flow makes equal.
- opttest.py 3000 77 waited 22 minutes for the lock and was stopped, so there is NO number over 3,000 random functions. Instead: 100 random functions (24-900 B, seed 77): none of the six rules changes a text;
  and the picked samples of 2 (0.22 % of the functions have such a second test, about half of these change).

### 51.7. Scripts (run/)

dtest.py N SEED (functions with a second test whose outcome is known, by disassembly), optlist.py LIST MAX OPTS (opttest over a list, no lock up to 100), few.py SECS ADDR.. / wrun.sh SECS (whole reader on up to 8 / on the list),
fewbase.py (the same with the unchanged modules, base2/), altgain.py KIND FILE (each alternative once on the stored texts), subt.py / subl.py (hand forms), side.py, truth1.py, disa.py, firstrows.py, rowkinds.py, leftcen.py, leftsub.py, deadsub.py, vrun.sh, flobase.py.
Traps: a module inserts its own folder into sys.path (a copied folder silently runs the old modules until the paths inside are changed too); `print` of Python on Windows ends lines with CR LF, a shell loop then gets addresses with a CR.


## 52. Calls: arguments, merged calls, object pointers of expanded members (agent cal; merged into rc (8e66c6c))
Merged into `rc/` on 2026-12-23. New module `rc/rccall.py` (alternatives), changes in `rc/rclow.py` (defaults `vtail`, `again`), `rc/rcread.py`
(default `inner`, tests in the flat form, hook for rccall) and `rc/rcsub.py` (CRLF file; early definition). Switches: options `inner=0`,
`vtail=0`, `again=0`; environment `RC_CALLS=0` (rccall off), `RC_ARITY=0` (argument counts off), `RC_SUBTOP=0` (early definition off).
Probes: `probes/cal1.cpp`, `cal2.cpp`, `cal3.cpp` (`run/pr.py FILE`).

#### 52.1 Routines read

- `FgEarlyTailDup` 1016b3f0 (runs only when optimizing for speed). The block in front of the exit is copied behind every way that jumps
  to it, if ALL references to its label are unconditional jumps, it holds no call and none of a few special tuples, has one or two
  instructions that count, and predecessors x instructions is at most 8 (half of it for size). It gives up as a whole when a predecessor
  ends in a marked tuple or a switch. So two copies of `store; return` at the end of two ways may be ONE store behind the join.
- `FgTryTailMerge` 100b6d60: takes the block that ends in a jump and the code in front of the jump's target, builds a dependence graph
  for both and takes equal ready instructions from the end; independent instructions may stand in another order in the two copies. Equal
  means the same machine instruction with the same registers (`FgMdInstrsMatch`; never for opcode 0x577). The copy in front of the jump goes.
- `FgTryCommonTailMerge` 100b4d10 / `FgDoCommonTailMerge` 100b4e10: pairs of jumps to one label, conditional ones are left out. Strictly
  backwards, stops at the first difference; merges what is longer than 2 bytes (size) or 20 bytes (speed), or a whole block
  (`FgTailMergeWithoutCheck` 10197990). All of them run after registers are given out.
- `LoCheckCallRetToJmp` 1016cfe0 (the test `LoFinalTryCallRetToJmp` makes before a call in front of the return becomes a jump). No jump
  when: the call hands over more than 32 bytes of arguments and the caller's own parameter area is smaller, or such a stack argument is
  not a plain store in front of the call; the alias set of one of the call's operands holds a symbol of storage class 3, 4, 5 or 6 (a
  local or a parameter whose address is known); something behind the call sets anything but the move of the result between rax/xmm0 and the
  return register and back. How the end of a scope takes an object out of the alias sets: not verified in the code (probes i6..i9).
- `NColCanRecalc` 1009ae10 (most of it read): a value may be computed again at its uses when all its definitions are the same instruction, that has no side
  effect and reads only registers that are not changed while the value lives, or constants and addresses. (For §34.7; the note is right.)
- `GdfInsertAssertion` 100bf0f0 (first half read): no assertion behind a compare one of whose operands is a temporary with a definition of its own (field at
  +0x18 of its symbol set); the note 30.1 is right.
- `NColPrioritizeCandidates` 10184d70 (for `arity`; formula in section 6.3, looked up again in the code): a lifetime over several blocks adds up,
  per block, appearances x (weight - block cost) x 8 and takes off the cost of the blocks it only crosses (in functions with loops each block's part is
  shifted left by twice its loop depth); one inside a single block has the number of tuples of the function minus its length. A parameter handed on at a call has one appearance more.
- Not read: `NColMdAddToPreferences` 10069010, `MdmFlagUnsafeForStackPackParams` 10072750, `LoFinalTryCallRetToJmp` 1016cba0 itself (only its
  test, above), `AddrModes` 10062620 (for the early pointer), the inliner.

#### 52.2 Defaults (the bytes decide)

**`inner`: an object belongs to the block that uses it** (`rcread.ended`). A call in front of a return is no jump while an object with an
address is in scope. The old rule put the declarations into an inner block only when something behind the block forbade it; now also when all
statements of an INNER block use the objects and another way ends in a jump. Probes: i6 (object of the function, other arm ends in a
call) `call g; add rsp; ret`, i7 (object in its block) `jmp g`; i8 / i9 the same with the object's block in front of the call.
Seed 77, 15,945 functions of 24..900 B: 24 texts change, exact 19 with / 0 without, 22 fewer rows, 0 more, none lost.

**`again`: a place read a second time in front of a call** (`Lift.again`, between `anew` and `found` in `vain`). A test whose outcome an
earlier test of the same register gives, and between the two a call or an interlocked operation, so that the value cannot be read again AT the
second test: the source read the place again IN FRONT of that operation, into a variable of its own, and tests and uses that one:
`if (v) { w = *p; if (--v->n == 0) { if (w) del(w); } }`. This is what the pointer of an expanded release function leaves. Before, the text
got a result variable (`w = v` / `w = 0`), which the assertion sees through: the test was missing. Where the value comes out of a call's result
(`v = *f()`), that result gets a variable. Probes n1..n5: one variable: one test; read again in front of the decrement: `test rcx,rcx` twice
and ONE load; a copy: one test; the FIRST test reads again: one test when the second is nested in it (two in some game functions, not used);
read again behind the decrement: two loads.
185 of 8,000 first texts lack a test of a register against itself that the game has; the rule changes 12 of them: 7 newly exact
(0x140db4840, 0x140db7b70, 0x140f21660, 0x14203b840, 0x14203d640, 0x14277c210, 0x140c6b230), 10 fewer rows, 2 more (by 2 rows each).
Seed 77, 15,945 functions: 22 texts change, exact 3 / 0, 16 fewer, 2 more (133 against 116, 20 against 19), none lost.

**`vtail`: a constant that goes through a register into the last store** (`Lift.vtail`). `mov cl,1; mov [m],cl; ret` / `xor cl,cl; mov [m],cl;
ret`: one store behind the join of a variable set on both ways, copied by FgEarlyTailDup. Probes: s4 (two stores of constants) `mov byte
[m],1` / `mov byte [m],0`; s5 (variable, one store) `mov cl,1` / `xor cl,cl`; s6 (store of `a == 0 && b == 0`) `mov cl,1` / `xor ecx,ecx`.
s1..s3: when the store ends the function without a test around it, all three are the same bytes (constants in the stores).
Seed 77, 15,945 functions: 2 texts change, rows the same: BELOW the threshold of 0.1 %; kept because 0x14128b670 (example of the theme) needs
it and nothing is lost. Can go without harm: `differ` writes the same form as an alternative.

#### 52.3 Alternatives (the bytes do not decide, or not visibly)

`rccall.py`; kinds in brackets. "First texts": 391 missed functions with at most 12 rows, random out of 8,000 (420 drawn, 29 exact by now).
- **[join]** equal last statements of both arms stand once behind the if, also when one arm leaves by the same return, and when one of them is
  `x = v` in the arm where v is known to be 0 against `x = 0`; `join 1`: only the last one. Inverse of the tail merges. Probes j1 / j2:
  the same bytes, registers of what stands in front may differ. First texts: offered 4, exact 1 (0x142628580 9 -> 0). End texts: 0x140cb6ee0
  4 -> 0, 0x14133c5b0 19 -> 1.
- **[differ]** last statements equal but for one value: a variable set in both arms and one statement behind them, or `c ? a : b` in the
  statement; the same for `if (c) return f(a); return f(b);`. First texts: offered 49, exact 2 (0x14071a010, 0x1408597b0). End texts:
  0x14128b670 5 -> 0.
- **[twice]** `v = c ? a : b; if (f(.., v))` to a call in each arm with the result in a variable, and `S(f(c ? a : b))` to a call in each arm.
  Probes: w1 (variable) `cmovne eax,r8d; mov edx,eax; call`, w3 (choice in the argument) `cmovne edx,r8d; call`, w2 (two calls) `mov
  edx,5; jne; mov edx,9; call` (merged by FgTryTailMerge): three different texts of bytes for constants; w4 / w5 with loads: the same
  bytes. First texts: 0 of 391; 0x1404cc6e0 9 -> 0 and in the whole reader 7 -> 0.
- **[comma]** `c && f(x)` to `c && (w = x, f(w))`: a computed argument of a call that a condition guards, or in the condition of a loop:
  no statement fits in front of it. Probes: c1 c2 c3 (no other call behind it) the same bytes; c4 (as argument) against c5 (variable in the condition)
  the two saved registers change places (`rbx, rdi` / `rdi, rbx`), as in 0x140e386a0 (first text 7 -> 0). The front end's tree for it: not verified in
  the code. First texts: offered 5, exact 1 (0x141ac7ca0 2 -> 0).
- **[arity]** the last arguments of a call that no other call stands in front of: dropped when they are the function's own parameters in the
  register they came in, added when the next parameters still lie in theirs. Probes a3 / a4 (`mk(d)` / `mk(d, s)`, both used later): the
  registers of the two copies change places (`rsi, rdi` / `rdi, rsi`); a1 / a2 (one of them used later): no difference. So the count shows
  only where two or more values compete. Seen with the recorder (`run/arprio.py 0x1417338a0`): one argument: a0 rank 152, a1 136 (4
  appearances), a0 is served first; two arguments: a1 160 (5 appearances), a0 136, a1 first, as in the game (10 -> 2 rows). First texts: offered in 108 of 391 (add 78, drop 53); of 95 tried 6 have fewer rows, 1 exact
  (0x140339720 12 -> 0, one argument more), 0x1417338a0 10 -> 2. End text 0x140c8f170 10 -> 3.
  In the three examples of the brief (0x140db4840, 0x14203d640, 0x1422cade0) the arguments are NOT what is missing: the true sources keep
  0 rows without them.
- **[held]** the value of a local with an address is read once into a variable that is used behind calls. First texts: offered 10, none better;
  0x140db4840's vocabulary text 5 -> 0. The weakest of the kinds.
- **`name` / `share` / `keep` in flat tests** (`rcread.spans` knows `if (C) goto L;` and `if (C) {} else goto L;`): 0x140e386a0 7 -> 0.
- **early pointer** (`rcsub.routed(top)`, only for functions that save a register nothing names, 322 of 8,000, 179 of them missed): the
  pointer to the member object is made where its base gets its value, not in front of the first use: the `this` of an expanded member
  function whose other arguments were computed behind it. Probes cal3.cpp: made directly in front of its first use t7 u7 v7: no register;
  at the top t8 u8: `mov [rsp+8],rbx` or rdi saved and never named; x7 x8: also in front of the first use when the base is used later.
  60 missed functions with such a register: one variable makes 9 exact with it, 7 without; better in 4 (0x1421c2340 25 -> 8 rows,
  0x14128b670 3 -> 0, 0x140ae0820 11 -> 0). Time 23 s against 15 s.

#### 52.4 Measured on the list (47 functions)

**Vocabulary test** (`vocab.py`, start texts far2, against voc1.jsonl; all 47 start at the same distance): leftover lines want + have 769 -> 729,
11 functions fewer, 3 one line more (0x14228cc20 and its two twins; the reader itself has 2 rows there, before and after), functions at 0: 0 -> 2
(0x1422cade0, 0x140db4840); the end texts of the walk 1,677 -> 1,607 rows, exact 0 -> 3 (0x14203d640, 0x140cb6ee0, 0x140e386a0: exact with 2, 2 and 1
lines left over, so both lists give the same bytes). These are rows of the walk that is led by the true list, not results of the reader: 0x140cb6ee0 is
now within the vocabulary (unshare loads + loop in + join) but the search still ends at 2 rows. The steps only help together
(`run/coupled.py`): unshare alone 15 rows, loop alone 3, join is not offered without unshare; unshare + loop 4, unshare + join 5, all three 0.
Biggest gain 0x140803230 33 -> 18 (five `join`). Texts tried 17,089 -> 17,479; 516 -> 825 s with four other agents on the machine.

**First texts** (47, base against copy, `run/firstof2.py`): 3 change, rows 1,580 -> 1,571, exact 0 -> 2 (0x140db4840, 0x14203d640), 0x14128b670 8 -> 3.

**Whole reader** (`oneall.py`, 25 s, 47 functions, against the stored far2): rows 780 -> 740, exact 0 -> 5. far2 was made by an older state of the
reader, so the 10 functions of the first 32 that differ were run again with the unchanged base of this copy (`run/onebase.py`, `oneof.py`):

| function | far2 | base | now | by |
|---|---|---|---|---|
| 0x140db4840, 0x14203d640 | 2 | 2 | 0 | `again` (first text) |
| 0x140e386a0 | 2 | 2 | 0 | `comma` (+ unshare loads) |
| 0x1404cc6e0 | 7 | 7 | 0 | `twice` (+ keep) |
| 0x14128b670 | 5 | 5 | 0 | early pointer (`top`) |
| 0x140c8f170 | 10 | 10 | 3 | `arity` 2 -> 4 (+ choice at the use) |
| 0x14099cb00 | 31 | 31 | 33 | WORSE: the path to 33 has an `arity` step 2 -> 1; same in a repeat |
| 0x1401ac2d0 | 22 | 9 | 9 | not from these rules |
| 0x141a51c10 | 29 | 33 | 33 | not from these rules |
| 0x1424d4880 | 1 | 3 | 3 | not from these rules: the base reads a `switch` where far2 had tests |

Cost: 80,020 -> 96,385 texts tried over the 47 functions (+20 %), 1,130 -> 1,713 s (four other agents on the machine, so the seconds say little).
No control run: 0x14168be70 158 -> 150, 0x1410b6b90 59 -> 58, 0x14086de60 50 -> 49 (cause unknown). Functions with the same rows as far2 were not run
with the base either: a gain of the base that these rules undo would not show.

**Trap for measuring:** the modules in `base/` name `<copy>/rc` as their path. With `base/` on `sys.path` only the first module comes from there, all others
from `rc/`: the comparison "base against copy" then shows no difference at all. `run/mkbase.py` makes a folder that is true to itself.

#### 52.5 Tried without success

- `vtop`, a default that puts the pointer at the top when its base has no use of its own behind the first reference (what the probes t7 / t8 / x7
  suggest): 322 functions, 23 texts change, exact 0 with / 20 without. The constructors have the pointer in front of the first use. Taken
  out; only the search tries both.
- Argument count steered by the recorder (`rcreg.study`, as `rcread.directed` does for objects): when the lifetime the game served first is
  a parameter that a call could hand on, add the argument; when the root is one that is handed on, drop it. 95 functions with such a choice
  (`run/dirtest.py`): 41 have other instructions, so there is nothing to compare; 32 have a root; 3 proposals: 0 fewer rows, 1 more (12 -> 27),
  2 equal. Taken out. In 0x1417338a0 (10 -> 2 with the argument) the root is of the class `window`, not `order`.
- First test reads the place again, variable kept (`v = *p; if (*p) ..`): exact in 0x140db7b70, 0x14277c210, 0x140f21660, 9 rows in 0x14203b840,
  one test in the probe n3. The reading in front of the operation is right in all five.
- 0x141896670: `f(v < 0 ? 0 : v)` as in the true source: rows unchanged.
- 0x140226a40: other ways to return the result (`return 1`, a member set by the call, a separate variable): 12, 9, 16 rows against 3.
- 0x140379b50 (lock object on the stack: `if (lock.p) lock.p->Unlock()` with p = this, tested although the accesses in between prove p != 0): a
  struct with one pointer, or a copy of the parameter: test still missing. The true source has a class with constructor and destructor.
- 0x1422cade0: single moves of the stores: 5 rows each.

#### 52.6 Open

- `if ((u1)(x == y) == 0)` and `sete al; test al,al`: 0x14068f550, 0x1413a47c0, 0x142768000: an expanded `operator==` whose bool is tested, in
  the group "game has a test that ours lacks" (type agent).
- Which signature evidence proves an unused argument: `passes` / `sits` give nothing in the six functions where the count matters; the order of
  the saved registers does (one appearance more, NColPrioritizeCandidates), but only where the instructions already agree; see the failed try above.
- 0x140cb6ee0: three forms that only help together (see 52.4).
- When exactly `AddrModes` folds the pointer back in front of the allocator (t7 against x7): not read.


## 53. Float code (agent flt; NOT merged yet: the rules are in agents/flt (patch.diff); the agent was stopped before its final report)
Routines are given with their address in c2.dll 17.00.61030 (x86_amd64). "Read" = the routine was read; "probe" = a compiled test shows it.

### 53 F1. The fp mode of a function is a fact of its object file (option: environment RC_FPMODE, 0 = old guess)
The debug information of the game (`local/game/pdb_1_10_163/Fallout4.pdb`) holds the command line of 3,869 of 4,245 object files
(S_BUILDINFO -> LF_BUILDINFO, item 4 "command arguments"). `run/modflags.py` -> `data/flt_mods.json`, `run/fpruns.py` maps the code
ranges (section contributions) to the mode -> `data/flt_fpruns.json` (1,083 runs).
| units | command line | code |
| --- | --- | --- |
| game, engine, Havok | `-O2 -GF -MD -GS- -fp:fast` / `-Ox -Ob1 -Oi -Ot .. -fp:fast -fp:except-` | 268,545 contributions, 37.5 MB |
| Scaleform (149 + 44 files), 1 other | `-Ox -Ob2 -Ot -GF -MT -Zp8 -GS -Gy -fp:precise -GR-` | 42,994, 4.0 MB |
| C runtime (29) | `-O1 -Os -Oy- -GS -MT` (no fp switch = precise) | small |
| 376 without command line | umbra, BNet / Ugc SDK, png, xaudio .. | unknown |
The rule the reader had (`rcbench.flag_sets_of`: "a comis without parity jump = /fp:fast, else precise first") is wrong both ways:
- order tests (`comiss`) never have a parity jump, in precise mode either (probe `run/p/rel1.cpp`, 96 cases): precise files with an order test got
  /fp:fast (0x1428edd00);
- a function with float code but without a compare got the precise set first, though 9 of 10 files are /fp:fast (0x142aef1d0: `sqrtf(c)` is
  inline only under /fp:fast).
`fpmode(addr)` in rcbench.py now returns fast / precise from the table; "?" (no command line): an equality test without parity jump = fast, else
precise. `fpset` corrects the flags of a known source as well (a source can match under both modes).

### 53 F2. Literal or variable is settled by the public symbols
`__real@xxxxxxxx` / `__real@xxxxxxxxxxxxxxxx` / `__xmm@..` publics name every literal; any other read-only address is an object of the program.
`run/datasym.py` -> `data/flt_datasym.json` (`lit`, `sym` = name, size, type, `pub`). Of the 690 4-byte addresses 32 are objects
(368 of about 20,370 references): CombatPath::DEFAULT_RADIUS (131), CELL_WIDTH_FLOAT (48), NiQuatTransform::INVALID_SCALE (30) ..
"The lowest address of a value is the literal" fails for 4 lowest addresses that are objects and 6 later ones that are literals.
Code of a literal against a variable (probe flt1.cpp, both modes): a literal is a memory operand at every use (never a load of its own that several
uses share, except a register across a loop), the right operand of a product; a variable is loaded once for two uses, loaded again behind stores and
calls, and stands on the left of a product when written there.
Wired: option `flit` (default, "0" = off): `Lift.fload` prints a read-only float at one of these 40 addresses (`run/fvars.py` ->
`data/flt_fvars.json`, 32 of 4 and 8 of 8 bytes) as a memory place (`DAT_x`), not as a literal. A file without symbols (rcpe.EXT) has no such
table: there the evidence is only the use (a load of its own, shared by two uses inside one block and not hoisted out of a loop).
`static const float K` read directly is folded to the literal by the front end; extern const float and extern float give the same code.
Measured, 1,000 random float functions (seed 77): 9 texts change, fewer rows 7, more 1 (0x1407c1fe0 50 against 46), same 1; exact 1 with, 0
without; none lost.

### 53 F3. Order and relation of a float compare (option `fcmp`, default, "0" = off)
Routine: LoCmp 101860b0 with LoCorrectRelativeCCForNanCompare 10186360 and Tuple::SwapSrcs 10186340. Read, all branches probed (`run/p/rel1.cpp`,
6 relations x register / memory x 4 surroundings, `cm1`..`cm3.cpp`: values, pointers, literals; both modes).
- fast: the operands are exchanged (relation turned round) when the first one is read through a pointer (leaf kind 6), or when it is a float literal
  and the second one is not read through a pointer; a compare whose value is used (setcc) is exchanged for `>` / `>=` and kept for `<` / `<=`.
- precise: exchanged so that the jump is not taken on an unordered result with ja / jae or taken with jbe / jb: the greater side is always the first
  operand (`a < b` = comiss b,a; jbe). `==`, `!=` stay as written, with jp.
So the unordered bit of the branch (0x546 + 0x20, `ifN` in the lists) changes no code under /fp:fast; the brief's example "comiss b,a; jbe = a < b
also under /fp:fast" is the precise form. The writer now: register, register: as it stands; `movss r,[X]; comiss r,[Y]`: `Y OP' X`; literal first:
exchanged; precise: negated relation.
Measured, 1,500 random float functions: 31 texts change, exact 9 with / 0 without, fewer rows 24, more 2 (0x14086b250 94 against 63, 0x1428ac110
65 against 64), same 5.

### 53 F4. A float result nobody reads inside (option `fret`, default)
A value made in xmm0 for the exits alone is the result: optimized code computes nothing in vain. The old test (`leftover`) looked at rax only and made
such functions void. 1,500 functions: 4 texts change, exact 4 with / 0 without. Not verified in the code (an argument, not a routine).
Option `fcall` (default): every exit hands on the result of a call, and the lifted code of all called functions (up to 2,000 bytes) makes theirs in
xmm0: float here too, unless (both conditions were missing at first, see "Fresh samples") rax is set by a statement of this function that only the
return reads (`comiss xmm0,x; seta al`, `mov rax,rbx`: the result is there), or xmm0 is undefined on one of the ways.
1,500 functions, corrected: 29 texts change, rows differ in 4 (2 families), exact 4 with / 0 without, more rows 0. Not verified in the code.

### 53 F5. `v -= K` under /fp:fast (option `fsub`, default)
Read: Opeq 1004dde0 -> opeq_tuple 1004de80, called in dop2_PreLowerGlobalOpts 1004ef00 behind the last OptFuncExpr. An assignment whose target is a
register candidate and whose value holds the same variable as an operand becomes the two-address form `v = v op rest`; a difference counts as the sum
with `0 - K` (nop_const 1004cef0 folds the literal to -K); opeq_optimize 1004cfb0 turns `v += (0 - a)` back for variables; deep_opeq 1004e1d0 turns
`v + a + b` into `v += (a + b)` for integers only (floats need FPMOperationIsAllowed(1), false in both modes: probe oq2.cpp).
So fast: `v -= K` is `addss v,[-K]` with ONE variable on both sides (probe oq3.cpp; also `v = c ? v - K : v` and double); a `subss v,[K]` proves two
variables: `X = v` in front, `X = X - K` is wrong, `X = v - K` right. The writer: `v = v - K` in a block with one way in that ends in a branch and
one way out becomes a new variable X with a copy in front of the branch and the difference into X; all readers reached are renamed. Left alone
where a reader would see both.
1,000 random functions: 2 texts change (15 against 19 rows, 142 against 136); list: 0x140493df0 3 -> 0 rows, 0x1400fa240 6 -> 2.

### 53 F6. The type of a frame object that only float code touches (option `fobj`, default)
A frame object of 4 / 8 bytes whose accesses are all float ones is declared f4 / f8 (it was s4 read through a cast). Probe fo1.cpp: an f4 local whose
address is passed gets a constant through xmm (`movss xmm,[lit]; movss [x],xmm`), an s4 local through `mov dword ptr [x],imm`; other xmm numbers.
The routine is not named: not verified in the code. 1,000 random functions: 20 texts change, exact 4 with and without, more rows 1 (68 against 65).

### 53 F7. A float value that stays in front of a branch: member of a local struct (option `fld`, default; "all" also inside one block)
Read: GoptSingleUseCopyProp 1010c770 with GoptSingleUseCpropUse 1010d710, GoptSingleUseCpropDef 101a7ba0, GoptSingleUseCopyPropLegal 1009b880
(ItfMovableInRange). A variable with one definition and one use is put into the use, also across blocks, when its value can be moved there; definitions
and uses are counted at the BASE symbol (symbol + 0xc), so two members of one struct are never single, a struct with one member is (probe sk1.cpp:
`f4 x = a[0] + k; f4 y = ..` are computed in the later blocks, `V2 q; q.x = ..; q.y = ..` stay in front).
The writer: a float variable with one definition and one reader in another block that could have been moved (`stays_put`: no variable of the value set
again, no store that can hit its memory, no effect on the way, not into a loop) was a member; the values computed next to each other become one struct.
1,000 random functions: 45 texts change, exact 2 with / 1 without (0x1404c7810 0 against 7 rows), no more rows anywhere, same 44: scalars and
members give the same bytes most times. List: 0x140107000 8 -> 0 rows (with fobj).

### 53 F8. Operators of point and vector classes (axis `vec`, module `agents/flt/rc/rcpoint.py`, not merged): the strongest form of this theme
Why the scalars of the lifted text are wrong: `r = a + b - c` on NiPoint3 runs operator by operator, every operator returns an object, and members of one
object share a base symbol. GoptSingleUseCopyProp 1010c770 counts definitions and uses at the base symbol (F7), so a member is never put into its reader;
a scalar of its own always is. Read: the reason. The order of the operators, members and copies below comes from probes (`tbody.py` on 0x14098a4f0,
0x1409952f0, 0x1409a1b30), not from the code.
The writer looks per block for components of one form whose places lie 4 bytes apart (`Vec.vec`: memory, three variables, one shared value, or an operator on
such; the operands of + and * may be exchanged per component):
- three (four, two) float stores next to each other of one form; sums of two or three products of one form (dot, length);
- every operator below the last one becomes one struct variable, set x, y, z where the first load of its own stands;
- a loaded component with several readers is read again from memory by each of them; a component that is stored and read further on is read from the place it was
  stored in; a load made only for a store into the same object goes to that store;
- the stores into one object stand in the order of the places (suffix minimum of the old positions);
- three variables that live from block to block become the members of one struct (`variables`).
Values: "" = by the kind of the vectors (`choose`): results of one operator only -> "2", an operator that another one reads -> "1", only sums with an inner
operator -> "3"; "-" = none; "1" = one object per inner operator, the result is built in its place (`NiPoint3 p(a + b)`); "2" = the result is an object of its own
too and copied to its place afterwards (`p = a + b`); "3" = only values with several readers are objects; "0" = off.
Safety: `Does` numbers the values of a block before and after (stores with the stores in front of them that may alias, effects in order, variables read
elsewhere); a block that no longer does the same is put back. It found 4 wrong rewritings in 50 functions (objects of the frame taken for one object, a store in
front of the definition of its value); they are repaired, none is put back in the same 50 now.
Two neighbouring floats alone (13 functions of 202) prove nothing: "-" is the first value there ("" gave fewer rows in 2, more in 4).
Measured on 1,500 random float functions (seed 77): 203 have such vectors (13.5 %), 202 lifted. First text exact 4 without, 45 with the default, 46 with the best
value; fewer rows 83, more 27, same 92; sum of the rows 9,369 -> 8,135 (best value 7,703). By value alone exact: "1" 20, "2" 28, "3" 8.
READ THIS WITH IT: the 41 newly exact functions are copies of 16 forms (same mnemonics), 38 of them from one region of the game (0x140989000 - 0x1409b1000);
the 202 functions are 114 forms, 20 of them exact now, 4 before. The default was chosen on 159 of the 202, and 21 of the other 43 are copies of forms among
those 159: on the 22 that are not, exact 1 with / 0 without, rows 1,108 / 1,111. "Fresh samples" below says the same: a strong rule for this family of
templates, a small one elsewhere, and the first text is worse in some functions (axis value "-" keeps the old text).
7 of the 203 have a block that `Does` put back.
ag_flt_first (misses of the first text): 48 of 211 have vectors, 19 exact with the best value.

### 53 F9. A value on both sides of a conditional move (axis `split`: "" as cut, "1" in front, "2" in the reader)
SsaSearchCmovs turns a small branch into cmovcc, what stood in front of it and behind it is one machine block then, and the scheduler mixes both. The lifter
cuts the block at the cmov, so `len = sqrtf(x * x + y * y + z * z)` in front of `p = local ? &buf : ptr` came out as three products in front and the sum
behind, and F7 even made a struct of them (wrong: only a cmov between, now left out there). "1" puts the statement in front of the branch when it has several
readers, "2" puts a value with one reader behind the branch into that reader. Known true list: 0x1408f54c0 needs "1" (vocabulary 36 -> 29 lines).
Frequency: 16 of 100 random float functions with a cmov (246 of 1,500 have one), 12 of the 16 are copies of two templates (871 and 648 bytes: 0x1408f54c0,
0x140942b60). No function exact by it alone; rows of the first text mostly rise (60 -> 69, 42 -> 46), because the other differences of those two
templates (bit field `count : 31, flag : 1`, one variable for the re-read count) are still there. Not verified in the code beyond the lifter's own rule.

### 53 F10. Floats left in argument registers of a call (axis `xleft`: "", "1", "0")
A virtual call without a known prototype: a float in xmm0..3 counts as an argument unless something reads it (`rcdec._call_args`). xmm0 is never the first
argument of `p->f()` (default, "0" = off): the object is in rcx. "1": a float another instruction in front of the call reads is no argument.
0x140df36e0: 11 rows, with "1" and vec=3 exact. 160 vector functions: 4 texts depend on it; 0x14210cad0 is exact only with the float as an argument,
so it stays an axis.

### 53 F11. fabs in a precise file, and the mask of fabs loaded in front of a loop (option `fabs`, default, "0" = off)
Read: MscQuestionToAbs 1018ed30: a question (0x552) on `<`, `<=`, `>`, `>=` (not `==`, `!=`) against zero, one arm the negation (0x516) of the value compared, the
other the value itself, all three the same leaf: becomes the abs intrinsic of the type. Probes fa1.cpp, fa2.cpp, both modes: under /fp:precise fabsf(x), fabs(x), abs(x)
and (f4)fabs((f8)x) all give `cvtss2sd; andpd; cvtpd2ps`, only `x < 0.0f ? -x : x` of a variable gives `andps xmm,[7fffffff..]`; `if (x < 0) x = -x`, `x * -1.0f`
and the ?: on a memory place read again stay branches. Under /fp:fast all forms give andps. So in a precise file the mask on a float is written as the ?:.
Second part (an old fault of the reader that the true flags bring out): the mask loaded by `movss xmm6,[mask]` in front of a loop has no reader once its andps is
written as fabs, and `unread` took it for a volatile read (`DAT_142c48f30;`): left out now.
1,500 random float functions: 13 texts change, 11 forms, exact 2 with / 0 without (0x140d1bd20 11 -> 0, 0x1400c4eb0 9 -> 0), fewer rows 10, more 1 (0x141bee970 107
against 63: the false volatile read kept the compiler, and the reader, from putting the three fabs into one expression). 0x142397920 4 -> 0.

### 53 Fresh samples: the reader as it was copied (flt/base) against the reader now (`run/fresh.py`, each with its own flags)
First text, random float functions of 24-900 bytes behind the 1,500 of seed 77, functions of my lists left out.
| sample | functions | exact | newly exact | lost | fewer / more rows | sum of rows |
| --- | --- | --- | --- | --- | --- | --- |
| 1 (found the faults of `fcall` and `fabs`; rules corrected after it) | 433 | 153 -> 161 | 12 (8 forms) | 4 | 39 / 19 | 12,614 -> 12,229 |
| 2 (drawn after the corrections, nothing changed since) | 477 | 176 -> 191 | 16 (14 forms) | 1 | 45 / 17 | 11,865 -> 11,630 |
| 2, only forms that no list had | 320 | 72 -> 77 | 6 | 1 | 28 / 11 | 9,698 -> 9,682 |
Sample 2 by size, exact: 24-60 bytes 120 -> 121 of 128, 61-120 23 -> 25 of 59, 121-300 27 -> 39 of 130, 301-900 6 -> 6 of 160.
Lost: 0x141249b50 (0 -> 21, `vec`; exact again with vec=-). Of the 17 with more rows 14 come from `vec`, one each from fcmp (0x1400cbc10 5 -> 11), flit (0x140497320
39 -> 41) and the flag table (0x142330a60 70 -> 78, a precise file that the old guess called fast).
What sample 1 showed and the tables of single options had not: `fcall` lost three functions (0x1407c73f0, 0x140481820, 0x1427d3a10), the flag table one (0x142397920).
Tables of one option on functions the rule was built on do not show such faults; a before / after of the whole reader on functions nobody looked at does.

### 53 Forms seen, not written yet
- `return v <= 0.0f ? 0.0f : sqrtf(v);` as ?: of two values gives exactly 0x140990890 and 0x1409908c0 (two exits, no common return).
- `_mm_cvtss_f32(_mm_sqrt_ss(_mm_load_ss(&x)))`: x is written to the frame and read back by sqrtss (`movss [x],r; movss r2,[x]; sqrtss r2,r2`, or sqrtss r,[x]);
  sqrtf gives sqrtps r,r or xorps r,r + sqrtss r,x. Probes sq1.cpp, sq2.cpp. 0x14169dd70 (true source), 3 of 1,500 random functions: below 0.1 % of all.
- sqrtps against xorps + sqrtss (and cvtps2pd against cvtss2sd) depends on whether the upper part of the source is known (movss from memory: yes, a parameter: no);
  the texts agree with the game there without a rule (16 functions looked at, none differs only by it).
- `xor cl,cl; and cl,0FDh; mov [x],cl`: a flag cleared in a byte that was set to 0 before; the compiler did not fold it. Six small texts (bf1.cpp) are all folded.
  0x1409ac860, 0x140998820, 0x1409983e0, 0x1409a6050, 0x1409a6980: 32-35 rows each.
- a copy of a point through a pointer to the object (0x140ffa940, 6 rows); an argument 0.0f and a member 0.0f from one register (GrgAvoidFpConstantLoads).
- a by-value copy of the object first (0x14099cb00: 31 -> 20 rows in the whole reader).
- the 648 and the 871 byte template: about 2.5 % of the random float functions of 1,500 are copies of the two.

### 53 Tried without success
- `fld=all` (members also for values whose reader is in the same block): no change on 48 vector functions.
- `split=2` as default: rows 42 -> 53 in the 648 byte template although the text is nearer to the true one, 40 -> 56 in 0x1423fad70; 60 -> 55 in the other one.
- clamp and min / max written in five ways (?:, if, two ifs, references): one code for all but the references (lea / cmov / movss [rax]).

### 53 Routines read
- GrgAvoidFpConstantLoads 1016ad10: a move (0x159) of a float or vector constant to something that is not a register becomes an integer move of the
  bit pattern (`mov dword [m], 3f800000h`); a register destination only under a thread flag.
- CmdIdentifyImmedCandidates 10067bc0: integer constants and addresses may become register candidates; of float / vector constants only an all-zero one is
  put into a temporary (0x510), other float literals are passed over: that is why a literal has no register over several uses.
- NColMdCanReplaceCandWithMem 100cb900: a use may take the memory operand only if the symbol stands once among the sources; when it is the destination
  too it must be the first source of a commutative opcode and not float, double or a vector up to 16 bytes: the left operand of a float sum or product
  keeps its register.
- NColMdNoFoldBenefit 100cb140: partly read.


## 54. Struct and block copies, frame objects, memset (agent agg; NOT merged yet: the rules are in agents/agg (patch.diff); the agent was stopped before its final report)
Not merged: `agents/agg/rc/`, changed `rclow.py`, `rcread.py`, `rcmem.py`, `rcalt.py`, new `rcagg.py`. Probes `probe/a1.cpp .. a7.cpp`.
Own scripts in `run/`: aggcen, aggruns, agghid (censuses), aggone / aggdist / aggread / aggvar / aggopt / aggrv / aggmm (tests), ttry (edits of the TRUE source).
"read" = the routine was read in local/c2decomp; everything else says how it is known.

### 54 A. An object on the frame whose address lives on in a register (option `fvol`, "0" = old)
`c ? f() : T(1)` of a class type: one arm leaves the address of the callee's result, the other the address of an own temporary;
behind the join the object is read through the register. `Lift.framevol` (a store into the frame nobody reads = a volatile local) took the
first store of the temporary (`raw = 0`) for a volatile cell, which hid the object from the test at the end of `__init__` ("an address that lives on
in a variable: an object after all"), and `dead` dropped the second store (`code = 1`). Now a cell whose address is taken anywhere is left alone,
the restart makes it an object and every store into it stays. No decision of c2: a defect of the lifter.
Probe: the true source of 0x1414447f0 (EntryResult(1): union { u8 raw; u4 code; }). 1 -> 0 rows, same for 0x1413a9530, 0x1413d3410, 0x1414440f0, 0x141444770.
So the "constructed flag" of this family is no flag: it is the value 1 of a 4-byte member of an 8-byte result object that was set to 0 first.
Measured on the 39 functions with that pattern (agg_flag1.json): 18 texts change, exact 5 with, 0 without; fewer rows 7, more 0.

### 54 B. A class value read for nothing (option `volk`, "0" = off), default
`*f(a);` with a volatile class, or a by-value argument nobody uses, leaves one dead load. RdrAddVolatileAssignment 101a9110 (read) gives the unused
value a temporary: a struct (type class 6 / 7) becomes tuple 0x527, a number tuple 0x511. In the allocator the class temporary has the lower number
and is served first, so it gets rax; for a number the address is served first and the value finds rax not free long enough (rcx).
Condition: dead load of 4 or 8 bytes, no index, base register rax, result register rax -> `*(volatile B8*)X;` / `*(volatile B4*)X;`.
Any other base register: both forms give rax, nothing is decided, the number stays (probes a5.cpp, a6.cpp).
Census of 8,000 functions: 31 dead 8-byte loads (12 missed), 100 dead 4-byte loads (1 missed); the rule applies to three missed ones:
0x142502540 7 -> 6 rows (whole reader: exact), 0x1403919b0 3 -> 2, 0x141cb1ed0 38 -> 37.

### 54 C. An object returned by value (option / axis `rv`: "" = by the evidence below, "0" never, "1" also for a0 without a record)
Source `W f(..) { W r; r.x = ..; return r; }`. The hidden pointer is no pointer parameter for the compiler: a store through it hits nothing that is
read through a parameter or a global, so loads cross the stores and `mov rax, <pointer>` stands early. The reader wrote it as a pointer parameter that comes
back; then every store ends the values read through the other parameters (load, store, load, store one after the other).
Probe a7.cpp: POD, class with constructor, `return W(..)` and a named result give the same code; a local struct copied whole or `*p = W(..)` does not
(all loads first). In the first list the pointer is P (POD) or P0 (constructor). The routine that gives the hidden pointer its own points-to class:
NOT READ ("not verified in the code"), the behaviour is from the probe.
Lifter: `hidden`, `result`, `root`, `alias`; text: `rcagg.returned` (signature with the class, `struct Q_ { .. }` for a member function), `rcagg.lined`
(neighbouring stores into the result sorted by offset).
Evidence for the default: the debug record names a hidden result, or (a1 returned by a member function) a value was moved over a store that the old
rule would have kept in place. a0 returned without a record is almost always `this` of a constructor or operator=: only the axis.
Measured on the 137 functions of an 8,000 sample that return a1 or have the record: 47 texts change, 3 newly exact (0x1421b0770 2 -> 0, 0x1421fa680 9 -> 0,
0x141a50060 3 -> 0), none lost, 4 others better, 4 worse (0x141a07300 43 -> 84, 0x1419f4270 29 -> 38, 0x141f18300 28 -> 32, 0x140e0f130 34 -> 36; in the first two
16-byte loads change).
a0 without a record, form forced (450 of 918 functions, 419 texts change): exact 338 as pointer, 315 by value; one function only by value (0x141a1d4a0, 20 -> 0).

### 54 D. 16-byte copies: members or intrinsics (option / axis `mm`: "" by the registers, store, both, load, copy, 0)
`*(__m128*)a = *(__m128*)b` against `_mm_store_ps(a, _mm_load_ps(b))`: the same two instructions, but each intrinsic leaves a place-holder tuple behind.
NColDeterminePhysregAvail 10069570 (read): a caller-saved xmm register is handed out at once only when it was free for 3 tuples (integer registers: 1).
Between two plain copies it was free for 2, so neighbouring copies take xmm0 and xmm1 in turn; between two intrinsic copies it was free for 4, so every one takes
xmm0 (allocator record of probe a2.cpp; only when load AND store are intrinsics).
Default: neighbouring copies (at most 3 instructions apart) that all go through one register -> intrinsics. Otherwise the axis.
Measured on 165 functions with 16-byte accesses (agg_mm.json), the form forced for all of them: exact plain 17, stores by intrinsics 18, loads 17, both 11, copies 11;
fewer / more rows than plain: stores 31 / 14, loads 26 / 28, both 41 / 44, copies 7 / 14. So no form is right in general: an axis.
Newly exact by one of them: 0x141ef16f0, 0x141768ee0. The default: 0x140488200 9 -> 2 rows, with one exchange of statements 0.

### 54 E. A struct copy cut into copies of its members (alternative, kind `whole`, "fields ..", "fields f4 ..")
LoMBAssign 10045f80 (read) keeps a struct copy as ONE tuple (0x525) up to Lower and cuts it there: 1, 2, 4, 8 bytes = one plain move (LoTrulySmallMB 10046470);
16 bytes with both sides 16-aligned = one xmm move stored with movdqa (LoIsXmmMbMove 100464e0, only its first 120 lines read); otherwise the block-move
intrinsic through CgiMemcpy 10152e80 or, for size, rep movs. CgiMemcpy (read) asks CgiBestBlockIntrinExpansionMethod 101533f0 (read) for one of 7 methods
(0 unrolled moves, 1 unrolled xmm, 2 / 3 rep movs, 4 call of memcpy, 5 / 6 loops).
So the code of the copy itself is the same; members copied one by one differ in what the optimizer knows: a member read again behind the copy needs no load,
and the addresses are values of their own. The reader only had the way from members to the struct. An address that is more than a variable and an
offset gets a pointer first (`p = &a[n]; q->x = p->x; ..`): without that the list gets longer, not shorter (0x142329870 14 lines against 6).

### 54 F. 4-byte copies from place to place as floats (alternative, kind `copyf`)
A float that only goes from memory to memory moves through an integer register (probe a1.cpp: direct copies, copy constructor, operator=), so the bytes do not
say it. Runs of neighbouring copies, or all of them. The routine that turns the float move into an integer move was not found ("not verified in the code").

### 54 G. A local object built member by member and copied whole (alternative, kind `built`; "built", "built early", "built first")
`Capture c(a, b, &r); .. p->capture = c;` or `*p = T(x, y);`: the values are set into the members of a local struct, the struct is copied at the place of the last
store. The members end up in registers (each member is a variable of its own), what differs is where the values are set: "early" = in front of the call
before, "first" = as far up as their values allow, over statements and whole blocks (the null test behind an allocation).
Probe a3.cpp: with a call between building and copying, the whole copy stores in order, separate stores are reordered by the scheduler.
0x140242040 (std::function from a lambda with three captures): the list becomes the true one, the whole reader reaches 0 rows (5 before).

### 54 H. A value that stays in its variable although it is used once (alternatives, kinds `early`, `thru`, `object`)
`m.transformPosition(v, v); .. *p = v;`: GoptSingleUseCopyProp 1010c770 moves a value to its only use, across other statements too. Its candidates are collected by
GoptSingleUseCopyPropRebuildCandidateList 1009b790 (read): assignments (tuple 0x510) whose target is a symbol operand of kind 2. A variable that is set
through its address (an out parameter or `this` of an inlined function) is no candidate; that its operand has another kind there is by probe, not read.
`keep` does this for numbers (`v = v ? v : v`), for floats and vectors nothing did. Tested on 0x141e913f0: a new variable, a small struct, the value written back
into its operand: all taken back, same list; `(&v)[0] = E;` or a pointer: list right but for the order of two lines, 51 -> 27 rows.
"value first": the stored value is computed further up into such a variable; "back into v": into the variable it was computed from; "v set through its address".

### 54 I. Changes to existing alternatives
- `rcalt.values` did not see `if (c) return X;` on one line, so a function with that short form and one plain return got no `result` alternative at all.
- new `result in vN`: the variable of the last return takes the values of the other ways out too. 0x140226a40 3 -> 0 rows, with if / else instead of jumps.
- `rcread.name`: when the named expression is also the place stored to (`*p = *p - 1`), the store was renamed as well and got lost. The walk of the vocabulary
  test had used that in 0x142329870: part of its 7 leftover lines before was this wrong text.
- `rcmem.reach_`: `this` reaches what a parameter reaches.
