# c2.dll 17.00.61030 x86_amd64: register allocation, scheduling and stack slots as decision rules

Source: the Ghidra decompile in local/c2decomp/fn (public PDB names), read for this file on 2026-12-19, plus the
c2scope static maps of the same build (work/ext_repos/c2scope_src/docs/c2/ncolor.md, sched17.md, slots.md), which
were checked against the bodies named below. Tags as in gopt.md:

- [C] condition read in the 17.00 code (this pass, or the c2scope map re-checked against the body here).
- [D] from the c2scope map; the function exists in 17.00 with that role, the body was not re-read here.
- [M] measured: cppprobe families `regx`, `sched`, `slots` (data/probes.jsonl) and the c2scope tracers
  c2ncol.py (NColor: candidate, priority, register) and c2sched17.py (Schedule: per-instruction static priority,
  ready list) run on the probe sources.

One row per rule in regalloc_sched_inverse.json (observed / source_form / pass / va / tag / probe / verdict / inverse).
Rule ids (R*, X*, S*, K*) are the names used in inverse/*.json for a `regalloc` / `schedule` / `slots` explanation.

## 0. Which allocator runs at /O2 [C]

- `dop2_GlobalRegAlloc` 1016a620: with optimisation on (TLS+0xdcf4) it runs `Globregs` (candidate set-up) and then
  `NColor` 10066390, because `_UseNewColor` is 1 (`_dynamic_initializer_for__UseNewColor__` 10256d00 sets it; nothing
  clears it). `Color` 101b7c60 and its helpers (`Spillcosts`, `SpillObvious`, `OrderGlobregs`, `SpillOrDefer`,
  `HandleCurrUncolorable`, `ChoosePhysReg`) are the 14.00 allocator: **dead code on this build**.
- `dop2_CodegenUpdate` 10092120: `NColor` / `LinScanRegAlloc` 10091160 run there only when optimisation is OFF
  (`TLS+0xdcf4 == 0`), `LinScanRegAlloc` only with `_UseLinScan` and not PGO-instrumenting. **LSRA is the /Od
  allocator; the game's /O2 code never sees it.** So every register in the game, scratch registers included, is an
  NColor decision. (The brief's guess "LinScan = scratch registers" is refuted by these two bodies.)

## 1. NColor: which value is processed first (R1-R4)

- **R1** [C] `NColInitializeSyms` 1017a350: candidate index = order of first appearance in the tuple stream (each
  tuple: sources, then destinations). This index is the tie-break of R3.
- **R2** [C] `NColPrioritizeCandidates` 10184d70 (value: field +0x40 minus field +0x44 of the range, plus its number of tuples):
  - local lifetime (first and last tuple in one block): `prio = nTuples - (last - first)`: **shortest first**;
  - global lifetime: sum over the blocks of each range: `+ ((maxlive + 4) - live[b]) * k * 8 << 2*depth[b]` for a
    block with k appearances, `- live[b] << 2*depth[b]` for a block it only passes through (loop depth weight 4^d).
  - six lists, processed in this order: xmm local, xmm global, int local, int global, int local / global defined
    only from constants. `NColMdAdjustPriority` 10185150 may move the top int global to the head of int local.
- **R3** [C] `NColColPriorityCompare` 1018e350: priority descending, then candidate index ascending.
- **R4** [M] calls do not end a block for NColor: two values live across calls in a straight function are both
  local, so the shorter one is processed first (reg|base|xy, reg|order|yx_decl; c2ncol: "local: prio = N tuples -
  length"). A value copied from a parameter (or two-address-combined with one) starts at the entry copy: longest.

## 2. NColor: which register a value gets (X1-X5)

- **X1** [C] `NColMdGetPrefRegOrder` 1009e500: int order **rax rcx rdx r8 r9 r10 r11, rbx rdi rsi rbp r14 r15 r12
  r13** (a callee-saved register already used in the IL moves into the first group). xmm: numeric xmm0..xmm15
  (`NColMdGetRegOrder` 1009e410).
- **X2** [C] `NColDeterminePhysregAvail` 10069570, preferences first: registers the value is copied to / from (call
  argument set-up, return value, call result, incoming parameter; `NColDeterminePhysregUseable` 10068d50 builds the
  list from copy tuples at the last use and at defs) are tried before the order, with **no gap test**; a preference
  wins when it is free over the whole lifetime.
- **X3** [C] same function, the order walk: a register must be free over every range of the value (touching ends
  allowed). A callee-saved register that covers is taken at once. A scratch register is taken only if it has been
  free for at least 1 tuple (int; 3 for xmm) before the value's first tuple (`gap = first - availBegin`,
  `(class not int)*2 + 1 <= gap`); otherwise the scratch register with the largest gap is the fallback. So a value
  does **not** take the register that its own defining instruction frees, when another scratch register was free
  for longer.
- **X4** [C] preference windows (`NColAddRegPrefRange` 101850c0, test in 10069570): a lifetime copied from / to a
  physical register (a parameter, a value passed to a call) reserves that register over its range touching the copy,
  clipped to 15 tuples; another value whose first range overlaps it strictly gets that register only as fallback B
  (after every free register). A window that only shares an end tuple does not block.
- **X5** [C] no full cover: `NColBestCoverage` 1006a030 splits the value (best benefit - cost, ties to the earlier
  register of the order); a region with no register is folded / rematerialised / used from memory, never "spilled"
  as in Color. After all candidates `NColPostspill` 1006cfa0 gives back callee-saved registers that do not pay for
  their save [D].

## 3. Schedule: the order inside a block (S0-S7)

- **S0** [C] `Schedule` 100bf7e0 runs once, after register allocation (dop2_PreEncode), K8 model at /O2. Regions:
  at most 81 tuples, ending at a branch / label (`SchBlockTail` 10188910); calls and the other control points are
  walls. Not run for a function with the FUNC+0xe4 bit 0x4000000 (EH set-up) [C gate, meaning I].
- **S1** [C] `SchComputeStaticPriority` 100e65c0, read here:
  `static = B<<23 + L<<15 + nsucc<<10 + height<<5 + C<<1 (+ S for a float store)`, B = sets the region's final jcc
  flags, L = reads memory, nsucc = out-edges (true, anti, output, memory), height = longest latency path to the exit
  (every true edge >= 2), C = on the critical path. One extra successor outweighs 31 levels of height; a load
  outweighs 31 successors.
- **S2** [C] `SchAddToReadyList` 100e5ea0, read here: ready list by priority descending, **equal priority: lower
  lexical index (the IL order) first**. Three issues per cycle; a dynamic +8 for a decoder pair
  (`SchmdComputeDynamicPriority` 100e5be0) [C in c2scope].
- **S3** [C] `SchmdShouldDelayForMacroFusion` 100e5a30: a cmp / test (register operand) or add / sub / and / inc /
  dec whose only successor is the region's jcc is held until it is the jcc's last unissued predecessor: it comes out
  **immediately before the jcc**. A compare with a memory operand and an immediate is not fusible and, with its
  B bonus, goes **first**.
- **S4** [M] a flag-producing compare cannot move above an earlier flag-writing ALU instruction of the same region
  (c2sched17 trace: the cmp entered the ready list only after the xor before it issued). Non-flag instructions
  (mov, lea, loads, stores) can pass it.
- **S5** [M] register reuse made by NColor adds anti / output edges that count in nsucc and order the instructions:
  the value whose register is later overwritten in place (a two-address result) gets an extra successor and goes
  first (trace sched|twice: xor ns 3 vs and ns 2).
- **S6** [M] memory: no type-based alias analysis; a load and a store through different pointers keep their source
  order; stores to one base at disjoint constant offsets can swap by priority.
- **S7** [M] the IL order the tie-break sees is not the declaration order of single-use locals: the optimizer
  substitutes a local used once into its use (sched|tie|xy = yx, sched|wall|call computes `a ^ 7` after the call
  although it is written before it).

## 4. Stack slots (K1-K4)

- **K1** [C] `StackPack::AddStackElement` 10091770, read here: elements kept sorted by size ascending; each counted
  reference moves an element back past same-size elements with strictly fewer references. Visiting order: **size
  ascending, then references descending, then the one that reached its count first**.
- **K2** [C in c2scope, `StackPack::ColorStackElements` 100e1b40 / `colorElemental` 10052ec0]: parameter colours
  first (x64: the four home slots, dummies for missing parameters), a local tries them in visiting order; then the
  local colours **newest first**; a new colour when none fits (size <= 2 * colour size, no conflict).
- **K3** [D] `StackPack::QSortColors` 101884a0: colours keep creation order unless the frame is over 128 bytes or has
  a /GS cookie; then by 1000 * uses / size descending.
- **K4** [D] offsets ascend from the outgoing-argument area in colour order; the elements are counted before the late
  flow passes merge identical arms (slots.md rule 3).

## 5. Probes and verdicts

| rule | probes / trace | verdict |
|---|---|---|
| R2, R3 | regx tie ab_store / ba_store / ba_def; regx three abc / cba_decl; reg base / yx_decl; c2ncol t.cpp | confirmed: eax goes to the value whose last use comes first; later definitions get earlier registers |
| R4 | reg three xyz / zyx_decl (z combined with parameter c: rsi, last) | confirmed |
| X1 | regx order one, three; reg * | confirmed |
| X2 | regx pref arg1, arg1_late (imul ecx, edx), gap after_call_ret (lea eax, [rax+rax*2]) | confirmed |
| X3 | regx gap after_call / after_call_used (b in edx, not the freed rax); c2ncol t2.cpp | confirmed |
| X4 | c2ncol t.cpp (b in r8: rdx blocked by q's window, r's window ended at b's start); t2.cpp (rcx blocked by q's window although q lives in rbx) | confirmed |
| X1 xmm | regx float ab / ba_decl | not testable here (temps forwarded) |
| S1 L | sched load alu_first2 = load_first2 (load first); c2sched17 H | confirmed |
| S1 nsucc | sched succ xy (y, 2 stores, first) vs xy_one (x first) | confirmed |
| S3 | sched fuse cmp_early = cmp_late, test, flags reg_cmp_lea | confirmed |
| S1 B | sched flags mem_cmp_lea = mem_cmp_lea_late (cmp [rcx], 5 before the lea) | confirmed |
| S4 | sched fuse cmp_imm_mem, cmp_global (cmp after the xor); c2sched17 F / G | confirmed |
| S5 | c2sched17 sched twice | confirmed |
| S6 | sched store xy / yx (source order), twice lea_xy (p[1] stored before p[0]) | confirmed |
| S2 tie | sched tie xy / yx, twice xy / yx: lexical order follows the source (trace) but priorities differ | read, not isolated by a probe |
| S7 | sched tie, wall call; regx short ab / ba_decl | confirmed |
| K1 | slots uses b_more, size i64_int / char_int, order ab / ba_decl / ba_init, struct two / two_swap | confirmed (declaration and init order are not levers: the first `gp(&x)` decides) |
| K2 | slots scope blocks (one slot) vs function (two); big sorted / sorted_a (more uses: the first home) | confirmed |
| K3 | slots big (the int locals went into homes) | not testable here |

The prediction "swapping two declarations flips the scratch registers" (regx short) was wrong: the rules predict the
measured result once the forwarding of single-use locals (S7) and the two-address combining of `a - b` into a are
applied. No rule was contradicted.

## 6. Inverse rules (the game's code shows X -> the source had Y)

- **I-R** (R2/R3/X1): the value in rax (else the first free of rcx rdx r8 r9 r10 r11) is the one processed first:
  the **shortest-lived**; across calls the same holds for rbx, then rdi, rsi, rbp, r14, r15, r12, r13. Game has value
  A in the earlier register, ours has B -> in the source A's last use comes earlier or A is defined later (move A's
  defining statement down / its last use up), or B lives longer (B is a parameter copy or used again later).
- **I-X2**: the game computes a value straight into ecx / edx / r8d / r9d / eax with no copy -> the expression was the
  call argument / return value / call result itself, or a local whose last use is that call (not a local used again
  after it).
- **I-X3**: the game puts a new value in a different register than the one its operand just freed (`lea edx,
  [rax+rax*2]` after a call) -> normal (gap rule), not a source difference; when the game reuses it (`mov r8d,
  [r8]`) the other scratch registers were busy or reserved (I-X4).
- **I-X4**: the game skips a free rcx / rdx / r8 / r9 -> a parameter that arrived in it is still live over the value
  (the parameter is used later in the game's source than in ours, or kept as itself rather than copied).
- **I-S1**: a load the game issues earlier: no store that may alias precedes it in the source; a separate load in the
  game where we fold it into an ALU op (or the reverse): the value is a local read twice (separate load) vs read once.
- **I-S3**: a cmp / test right before the jcc says nothing about where the condition was written; a `cmp [mem], imm`
  at the top of the block is the same; a compare BELOW a flag-writing instruction (add / sub / and / xor / shift /
  inc / dec) means that computation came before the if in the source.
- **I-S5**: among independent ALU instructions the one with more consumers goes first; a different order with the same
  instructions usually means a different register assignment (anti edges) - fix the registers first, the order
  follows; only on exact ties does the statement order decide.
- **I-K1**: the lowest stack slot is the smallest local; equal sizes: the one with more references; equal counts:
  the one whose last reference comes first. Declaration order is not a lever.
- **I-K2**: two locals at one offset = disjoint { } scopes; a local at a parameter home = visited first while that
  home was free.

## 7. Not read / open

- The DagBuildGraph condition-code edges (S4 is measured, the code path in the 5.8 KB body is not located).
- NColCombineLifetimes 101475b0 / NColSubsumption 1009ab40: which copies and two-address pairs are combined (the
  rule "a - b's result combines with a" is measured only).
- NColPostspill's threshold, NColTryToImproveAllocation / NColSearchForRegionWithGap bodies, the xmm gap rule (no
  probe isolated it), QSortColors' trigger on x64 (K3).
