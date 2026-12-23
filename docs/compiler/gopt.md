# c2.dll 17.00.61030 x86_amd64: the global optimizer as decision rules (stage 3c)

Source: the Ghidra decompile in local/c2decomp/fn (public PDB names), read by hand. Prior art for the 14.00 x86 build
(work/ext_repos/c2scope_src/docs/c2/opt.md, loadcse.md, il_fg.md, loopopt.md, inline.md, icount.md, invert.md,
port-1700.md) is used to name things; every rule carries a tag:

- [C] condition read in the 17.00 code (this pass of reading).
- [D] taken from the c2scope doc; the function exists in 17.00 with that role (checked in functions.tsv), the
  condition itself was not re-read.
- [I] inferred from the function name, callees or neighbouring code.

The same rules, one per row, are in gopt_inverse.json (observed / source_form / pass / va / tag).

## 0. Notation and global state (17.00 x64)

Tuple fields as the decompile shows them: +8 opcode (0x510 OPASSIGN, 0x512 OPLOAD, 0x513 OPSTORE, 0x514 OPCONVERT,
0x517 OPPAREN, 0x52c OPADD, 0x52d OPSUB, 0x52e OPMUL, 0x530 OPSHL, 0x531 OPAND, 0x532 OPOR, 0x533 OPXOR, 0x534 OPDIV,
0x535 OPREM, 0x537 OPSHR, 0x53d OPCMP, 0x545 OPCALL, 0x546 OPBRANCH, 0x547 OPGOTO, 0x550 OPSWITCH, 0x552 OPQUESTION,
0x553 OPINTRINSIC, 0x529 OPPHI; names from data/opnames.json); +0xc tuple kind (0x11 conditional
branch, 0x1a label, 0x19 exit, 0x12/0x10 call/block-move style roots); +0x30 dst list, +0x34 first src, +0x38 second
src; leaf kind +0xc: 1 constant-with-symbol, 2 variable (symbol), 6 symbol reference / memory, 7 integer constant,
8 float constant; `(1<<kind)&6` = "leaf is a symbol". Type word at +0x10: bits 12..16 = class (2 int, 3 ?, 5 float),
low 12 bits = size.

Per-thread (TLS) switches that decide whether a rule fires (all [C]):

| TLS offset | meaning | evidence |
|---|---|---|
| 0xdcf4 | global optimization on (/Og: /O1, /O2, /Ox) | gates Inline, FgSimpleFoldCmps, ItfBuildInterference, FgEliminateTailRecursions, InlCollectInfo, FgReturnValueMerge |
| 0x123f4 | managed (WVM / MSIL) compilation; every rule below marked "native" runs only when it is 0 | GlobalOptimize, PreLower, GoptSingleUseCopyPropLegal use GoptWvm* instead |
| 0x1073c | PGO mode: 1 = instrumented build, 2 = optimizing with profile data | RangeCmpFold, LurWorthIt, FgTryLoopInversion, FgEliminateTailRecursions, InvariantCodeMotion refuse at 1; PogoFix* calls at 2 |
| 0xde48 | GlobalOptimize phase: 0 setup, 1 sweep 1, 2 loop phase, 3 sweep 2 | set in GlobalOptimize |
| 0xde58 / 0xde59 | CSE on / compare-only CSE | sweep 1 sets 0xde58=0, 0xde59=1; sweep 2 sets 0xde58=1 |
| 0xde5d | fold compares per block (GoptConstantFoldCompareBlk) | 1 unless GoptFuncIsHuge |
| 0xde5e | constant-return folding (GoptConstantReturnBlk) | cleared in sweeps for functions with a return-value symbol of kind != 7 |
| 0x850+0x394 bit 30 | disables unrolling (LurWorthIt) | LurWorthIt returns 0 |
| func+0xe4 bit 0x4000000 | function has C++ EH | SSA with EH write-through set-up in GlobalOptimize; tail recursion refused |
| GoptFuncIsHuge | 10,000 or more basic blocks (TLS 0xdc50 = block count from FgNumberBlocksDFO; corrected by the MSVC-2012-Decomp maintainer 2026-12-19, was misread as a 9999-tuple limit) | skips the whole second half of GlobalOptimize |

## 1. Pass order on 17.00 x64 (one function)

Drivers (pipeline.md): ReadFunction 10094830 -> ProcessFunction 10095cf0 -> EmitFunction 10093810. Only passes that
rewrite the program are listed; each is `function VA`.

### 1.1 dop2_InitialOptsAndSetup 100961b0 (front-end IL, per function)

1. GSOpt 1005f3f0 (/GS buffer reorder), PogoDecorateFG 10203650 (profile annotation, only with profile data)
2. RdrUntangleExpressions 101a5670 (managed only), Inline 100969c0 (inliner; deciders InlCallGraphDecision 1010af70,
   InlBenefit 10109c00, InlineeIsTooBig 101980b0, InlineInlinee 100ba7b0; only with 0xdcf4)
3. FgSimpleFoldCmps 100b31b0, ItfBuildInterference (alias sets), MscRemoveDeadArguments, FgEliminateTailRecursions 10189220,
   FgDFOReorderLoopRecogEx 10107f20 (depth-first order, loop recognition) - all gated by 0xdcf4
4. MscRemoveAcyclicScopeEntryKills 100822e0, SymGarbageCollection 10090610

### 1.2 dop2_PreLowerGlobalOpts 1004ef00 (the optimizer proper)

1. RefOptimizeLifetimes 1004e810
2. GlobalOptimize 1009c270 (section 1.3)
3. SymGarbageCollection 10090610, OpeqBitAssigns 1009a970 (bit-assign rewrite, MscAvoidGlobalRefetching 1009b080)
4. OptFuncExpr 100a74b0 (mode 2: expression trees, OptPeeps)
5. PogoOptimizeValueProbes (PGO 2 only), MscGlobalCtorOpt 100f3900 (merges dynamic initializers; only
   MscInitializerOptsAreAllowed), RdrConstantVectorInitToIntrin
6. ItfFuncInterf2 (alias sets again), GrgIdentifyCandidates, Opeq 1004dde0 (x = x op y into op-equals),
   SizeOpt 10143160, Mul2Shift 1004dc70 (lower.md), dop2_InsertProfileProbes, MscConvertVolatileOps 100974a0
7. AddrModes 10062620 (address-mode folding; `[base+index*scale+disp]`, lea shapes)
8. FgDoEarlyLateFlowOptsOnce 100b2f40, repeated until it returns 0 (label coalescing, jump-to-next removal,
   inverted branches)
9. MscBuildQuestion 1004e330 (builds OPQUESTION from branchy diamonds, unless PGO 1)

dop2_Codegen 100971a0 (before Lower): BGIInsertChecks, MscConvertVolatileOps + AddrModes (only without /Og or WVM-safe),
InlCollectInfo, FgReturnValueMerge 1019d8f0 (one return block), VECT_CgTranslateToMachineDependent,
MscPreLowerPeeps 10097a90, FgInsertPragmas, Lower 10144c70 (lower.md).

### 1.3 GlobalOptimize 1009c270, step by step (read in code order)

| # | step | VA | note |
|---|---|---|---|
| 1 | GoptInitFunc, GoptSimpleConstantFoldFunc, GoptCanonicalize(f,1) | 10187d50, 10061080, 10110030 | canonical forms, float DIV by constant -> MUL, per-symbol def tracking |
| 2 | GoptSingleUseCopyPropRebuildCandidateList | 1009b790 | |
| 3 | EH functions only (func flag 0x4000000): SsaOptimize + SsaPrunePhis + RgnPropagateRegions + SsaDeriveEHWriteThroughScalars + SsaOptimizeEnd | 10065b40, 1007b2e0, 101e4fc0, 10065d10 | an OPPUSHSTATE-like pseudo use of every local keeps EH-visible variables alive |
| 4 | GoptReverseCopyProp | 1015dd70 | `t = e; x = t` -> `x = e` |
| 5 | HshInit, GdfInitFlowGraph(1), GoptDeadStores, GoptSingleUseCopyProp | 101268a0, 1009cb80, 1010c770 | |
| 6 | if GoptFuncIsHuge: Vectorize_Finish and stop | 1009c250 | functions with 10,000 or more basic blocks get no sweep, no CSE, no loops |
| 7 | decisions: LurWorthIt, WpaWorthGlobOpt, SsaSearchCmovs, VectWorthIt | 1009b6f0, 1019c000, 1009bd50, 101a2980 | |
| 8 | SSA step: GoptCanonicalizeMinMaxOpquestion, SsaOptimize(...cmov flag...), SsaPrunePhis, SsaPruneAliasedPhis, Vectorize (auto-vectorizer), SsaOptimizeEnd, GoptRevertMinMaxOpquestion, LgBuildLoopGraph, SsaOptimize again | 1018af30, 101637f0, 1018eb30, 100b63f0 | the SSA passes of 17.00 (SsaGopt*) do copy/constant propagation and cmov formation; the old 14.00 text does not know them |
| 9 | WpaGlobOpt, LurUnroll | 101b3a80, 100866b0 | unrolling happens before the sweeps |
| 10 | MscAvoidStoreForwardStalls | 10179940 | native only |
| 11 | HshInit, DeadStores, SingleUseCopyProp, GoptQuickConstantFoldCompare, GoptRebuildFlowGraph | 101119c0, 10164e90 | |
| 12 | GdfInitFlowGraph(5), GoptDeadStores, region constants (GdfMarkRegionConstants, GoptSortRegionConstants), GCPropogateGCRefs | 100861a0, 10185ba0 | |
| 13 | HshBuildTable (value numbering), GdfInsertArtificialAssigns, GdfInsertAssertions | 100a4b80, 10060140, 100c0280 | |
| 14 | SsaOptimize(range) + WpaRangeGlobopt + SsaOptimizeEnd | 1012d5b0 | value-range facts (x is in [a,b]) feed later compare folds; skipped when huge |
| 15 | sweep 1 (phase 1): GoptOptimizeBlock per block, CSE only for compares | 1005a0d0 | RangeCmpFold lives here |
| 16 | GdfRemove*, GoptRebuildFlowGraph, GoptRemoveAssumes, GoptDeadStores, GoptRebuildSdsu, GoptRebuildHashTable | 10155fc0, 1009b970, 100a6240 | |
| 17 | loop phase (phase 2): GdfAvailableExpressions, LoptInitFunc, GoptOptimizeLoop per loop (inner first), LoptTermFunc | 10057fc0, 101887e0, 1015c3a0, 1019a750 | invariant code motion, strength reduction, scalar replacement, block moves |
| 18 | sweep 2 (phase 3): GdfInsertAssertions, GdfAvailableExpressions, GoptOptimizeBlock per block with full CSE, GoptLimitCsesFromLoop at loop ends | 1015c2f0 | |
| 19 | GdfRemove*, GoptDeadStores (twice if anything changed), btopt (not PGO 1, native only) | 10102b70 | btopt = bit-test group optimizer (BtIdentifyGroup, BTComputeSATs, BtCodeGen) |
| 20 | GoptRebuildSdsu, GoptLocalCopyPropagation, GoptCleanUp, GoptTermFunc, GCPropogateGCRefs | 100623b0, 100a3260 | hash temps with one def/one use turn back into expression trees |

### 1.4 After lowering (post-Lower, x64 machine IL)

1. dop2_PostLowerPreRegAllocGlobalOpts 10081d70: Peeps 100805c0 (PpGatherInfo, PpGenBitTest, PpExtraCompare,
   PpAddrFold x2, PpCreateSegOff, PpExpandAddrMov, PpLengthenImmeds, PpEliminateMoves, PpZeroExtendPeep,
   PpCommutativePeep, PpOptimizeGlobalAddrs, PpLocalCSE), FgBuildFlowGraph, FgLoopRecog
2. dop2_GlobalRegAlloc 1016a620: FgEarlyTailDup, Globregs (candidates, enterloads, lifetimes, RewriteAsGlobregs),
   Color, NColor 10066390 (registers), FgThreadDFOAndFreeDeadCode
3. dop2_CodegenUpdate 10092120: RegSimpleAssignBody, LinScanRegAlloc (second allocator), frame layout
4. dop2_PostCodegenFlowOpts 10091c10: FgSimpleBranchPredict 1018e9a0, FgDoLateFlowOpts 100b3550
5. dop2_CodegenFinish 10091c90: LoFinalLower, **LateGlobalOptimize 1007bac0** (LgoTrackZero, SsaOptimize on machine IL,
   SsaPeeps -> SsaPeepIterations 10076bf0 with the PpSsa* peepholes, LgoDeadCode)
6. dop2_FinalFlowOpts 100486d0: FgDoLateFlowOpts, PogoOptCodeMotion, FgCodeMotion 10048d90, FgCoalesceLabels
7. dop2_PreEncode 10092050: Schedule (instruction scheduler), LoFinalRunAtEnd

Phase 1.1-1.3 decides the IL shape (what is computed, how often, where); 1.4 decides instruction forms and
order. This document covers 1.1-1.3 and the machine-IL peepholes of 1.4 as far as they change what the source
looks like.

## 2. Per-instruction order inside a sweep (GoptOptimizeInstr 1005a7a0) [C]

For every tuple of a block, in code order:

1. if CSE is on for this sweep (or sweep 1 and the tuple is OPCMP): GoptCommonSubExpression; a tuple found
   redundant is deleted here (returns 0). Then GoptRehashValue.
2. OPCMP: GoptConstantFold; then, only in sweep 1 and not for managed code: **GoptRangeCmpFold** (section 3.7).
3. GoptCopyPropagation (replace a use by the single value known to reach it; section 3.4); if something changed:
   GoptConstantFold again, rehash, CSE again.
4. OPSWITCH: GoptConstantFold (a switch on a known value becomes a goto).
5. for every source leaf that is a symbol and not available in the block's current set: try to substitute an
   equivalent alias symbol (alias class move) when the alias's live range is at most 31 symbols longer
   (SbvCount difference < 0x1f) - the "same value, pick the shorter-lived name" rule.
6. GoptUpdateAvail: record the expression as available, kill what the instruction writes.
After the last instruction of a block: GoptConstantFoldCompareBlk (if 0xde5d), GoptConstantReturnBlk (if 0xde5e).

Consequence for decompilation: in sweep 1 only compares are shared; every other duplicate expression survives until
sweep 2. Loop optimization runs between them, so anything the loop phase hoists or strength-reduces is what the
CSE of sweep 2 sees.

## 3. Pass sections

Each rule: condition -> rewrite -> effect on the output; then the inverse line.

### 3.1 GoptCanonicalize 10110030 [C]

- Float divide by a constant when the reciprocal flag (TLS 0xf5b4) is set and the divide is not restricted by
  /fp: `x / c` where c is a float constant and FPMOperationIsAllowed(7) and c is a power of two (FPMIsPowTwo), or
  FPMOperationIsAllowed(6): the divide becomes `x * (1.0 / c)`, the reciprocal folded to a constant for a pow2 and
  kept as a separate OPDIV (hoistable, CSE-able) otherwise. Only /fp:fast; under /fp:precise the divide stays.
  Inverse: a `mulss/mulsd` by a constant that is exactly 1/c with a divide in the source (or a `divss` of 1.0 by a
  loop-invariant hoisted out of a loop) means the source divided, and the build is /fp:fast.
- Every leaf that is a symbol reference of an address-taken local gets its `initializer referenced` and
  `single def` data (symbol +0x3c / +0x40 and flag bit 4 = "defined in more than one tuple"): this is what makes a
  variable "single-def" for copy propagation (3.4).
- Integer divide: MsIntConsiderDiv, our_abs64 helpers -> the divisor magic is not decided here (lower.md Mul2Shift).

### 3.2 GoptReverseCopyProp 1015dd70 [I] (name, callees GoptQuickInstrPostDominates, GoptEquivable, ReplaceDst)

`t = expr; x = t;` with t dead after -> `x = expr`. The temporary disappears; the destination keeps the expression's
type unless a widening/narrowing OPCONVERT must be re-inserted (MdmPutShorteningConverts, RdrAddCvts).
Inverse: a single-assignment local that holds an intermediate and is copied to a differently named variable in the
source leaves only the second name's register; see opt.md 3.

### 3.3 GoptSingleUseCopyProp 1010c770 / GoptSingleUseCopyPropLegal 1009b880 [C for Legal]

A definition `t = e` with exactly one use is substituted into that use when (Legal):
- the expression summary of the definition (GoptSummarizeExpression: what it reads) can be moved to the use point,
  i.e. nothing it reads is written between (ItfMovableInRange for the def tree and for the tuples between def and
  use), and the use's tree top summary does not conflict;
- managed code additionally needs GoptWvmCanCopyProp / Value / Into.
- Result: `int t = p->m; return t + 1;` leaves no `t`; with a call argument as the use it stays (the call tree top
  is a separate root; opt.md 0.2 [D]).
- Single-use with a too-cheap expression guard: GoptCheckTooCheapCse decides whether the resulting temp may later
  be shared (3.5).
Inverse: a named local with one use that is NOT visible as a register/stack slot in the game's code was inlined into
its use; a local that stays visible (extra mov, spill) has two uses or sits across a call/EH region.

### 3.4 GoptCopyPropagation 1005aca0 and the sweeps [D/I]

`x = y` (single reaching def, non-address-taken) -> uses read y; `x = const` -> uses read the constant, then
GoptConstantFold. Region constants (GdfMarkRegionConstants) give loop-invariant knowledge. [D] opt.md 3.
Inverse: constants re-materialised in several places in the game's code come from a variable the source assigned
the constant once; the compare/jump that disappeared is a branch folded by the known value.

### 3.5 CSE: GoptCommonSubExpression 101565b0, GoptCheckTooCheapCse 10111310 [C]

- Candidates: an expression tuple whose value number is available on every path to this point
  (GdfAvailableExpressions / HshBuildTable); `GoptIsSymAvail` for the hash temp.
- OPASSIGN of a load from a symbol the table says holds the same value (opcode 0x510 with source 0x512 whose
  address leaf equals the available one) -> the second load is removed (GoptRemove) unless QuerySideEffectHelper says
  the tuple has side effects (volatile, call).
- Float tuples: skipped completely when /fp:precise forbids it (FPMOperationIsAllowed(0xd) false for float class 5).
- Too cheap to share (GoptCheckTooCheapCse sets tuple byte +0x25 = 3, "do not CSE"): OPASSIGN/OPPAREN copies
  (0x510, 0x517); OPCONVERT between two floats where the source is not wider (`float` to `double` widening is
  shared, narrowing is not), and, native code, an OPCONVERT whose source is a constant-address symbol with an
  immediate; an integer convert from a smaller to 4/8-byte class when the source tuple's
  class bits satisfy mask 0x1e and size <= 3 (x64: `movzx`/`movsxd` is cheaper than holding a register); interior GC
  pointers (GCAddIsInteriorPointer); pointer ADD (0x52c) into an address that an addressing mode will absorb. 
- Consequence: `(a+b)` computed twice with the result used in an address stays two `lea`/add; `(int)c` computed
  twice is two `movzx`; but two `a*b` stay one.
- Result tuples of a CSE are hash temps (>=128); GoptCleanUp (3.12) turns single-def single-use hash temps back into
  trees.
Inverse: an expression computed twice in the game's code although the source (or its inlines) has it once means the
tuple is on the too-cheap list (convert, copy, narrow convert, address add); an expression computed once that the
source computes twice means CSE found it available on all paths with no kill between (calls, stores through
pointers, volatile) - see opt.md 4-5 [D] for the kill rules.

### 3.6 GoptCompareSpecialCase 10061da0 [C]

Constant compare results that need no operand values:
- `x cmp x` (same leaf, CmpLeafs equal), non-float or float without NaN risk (/fp:fast: bit 0x80000000 of
  fp-flags): EQ, LE, GE true; NE, LT, GT false. For float under /fp:precise it is not folded (NaN).
- two addresses of the same object with different constant offsets that do not overlap (symbol +0x24..+0x28 ranges
  tested against each other, equal start not allowed): `&a[i] == &a[j]` known unequal -> EQ/NE folded.
- address of a local/global compared with 0 (`&x != 0`, kind 3 leaf vs constant 0, class 2): folded.
- unsigned compare with 0: `u < 0` false, `u >= 0` true (class 2 with unsigned condition code 3/4/5/6 and src2 const 0).
Inverse: a `if (u >= 0)`, `if (&x)`, `if (p == p)` in the source leaves no cmp and no branch; whenever a source
condition vanished from the game's code look for these forms.

### 3.7 GoptRangeCmpFold 10155b40 (17.00 only) [C]

Sweep 1 only (CSE off, not managed, not PGO 1). Two consecutive compares of the same leaf against integer constants
whose branches go to the same target (both `cmp x, K` with a signed/unsigned cc, the second's operands equal by
CmpLeafs, nothing between kills x: ItfKilledInRange) are merged into one range check:
`x >= lo && x <= hi` -> `(x - lo) <= (hi - lo)` unsigned: the first compare's constant becomes `hi-lo` (or +/-1
adjusted by cc 3/4/5/6 = LT/GT/GE/LE), its source becomes OPADD(x, -lo) (MakeTmpBinary 0x52d), its cc is forced
to the unsigned-compare code 4, the second compare, its branch and the flow arc are deleted (GoptDeleteFlowArc,
RemoveBranch). Condition: the merged range must not wrap (`hi >= lo` after the +/-1 adjustment) and both branches
must share the same taken target (the two target blocks are compared).
Inverse: `lea eax,[rcx-lo] / cmp eax, hi-lo / jbe` (or `sub; cmp; ja`) = two source compares `x >= lo && x <= hi`
(or `x < lo || x > hi` with inverted target). A `cmp x, hi / jg` followed by `cmp x, lo / jl` to the same label in
the game's code means the source tests were separate blocks the optimizer could not merge (different targets, side
effect between, the fold ran on managed code, or `volatile`).

### 3.8 GoptRemoveRedundantCmp 10156da0, GoptRedirectConstantCompareJump 10162520, GoptConstantFoldCompareBlk 101119f0 [C]

- A compare whose outcome follows from a dominating compare/branch of the same operands (GoptDetermineCondition on
  the block's assertion set: GdfInsertAssertions records `x == K`, `x < K` on branch arms): the second compare and
  its branch are removed. If the branch tuple also computes a value (an OPCMP used by a setcc style OPASSIGN) a
  constant assign is made instead (MakeUnary 0x510).
- Branch to a block that immediately re-tests the same condition on the same operands: the first branch is
  redirected past the second test (jump threading, GoptRedirectConstantCompareJump; for PGO 2 the branch counts are
  fixed: PogoFgFixRedirectedCompare). A new label is created when the target is not already a label.
- GoptConstantFoldCompareBlk: folds the block's final branch when the compare operands are constants/known
  (GoptIntCmpEval), including a compare against a value the same block just stored (GoptSideEffectsInRange guards).
Inverse: a source `if (x == 3) { ... if (x == 3) ... }` or `if (!p) return; ... if (p) use` has exactly one test in the
game's code. Two tests of the same variable that survive mean something killed the knowledge between them (call,
store through pointer, volatile, address-taken x). A second test of the same flags that the source wrote separately
(`if (a) A; if (a) B;`) is threaded into one when no store between can change `a`.

### 3.9 GoptConstantReturnBlk 101c3140 [I/C partial]

A return block whose only effect is returning a constant that an assignment in the block's single predecessor
established: the constant is copied (GoptCopyPropagation) into the return value. Only when the function's return
symbol is a register-class value (TLS 0xde5e). Inverse: `xor eax,eax / ret` in several places rather than a
shared `mov result,0` tail = constant returns duplicated per path; one shared `ret` with `mov eax,[rsp+x]` = a
real variable assigned on several paths.

### 3.10 Loops: GoptOptimizeLoop 1015c3a0 / Helper 1015c4c0 and the Lopt* family [D, order C]

Order per loop (C): GoptCheckLoop, GoptCalcLoopDataFlow, LoptOptimizeBlocks (strength reduction candidates
LoptFindCandidates, LoptFindInductionVariables, LoptStrengthReduce 1015e900), LoptDeadStores,
LoptUpdateLoopAltered, GoptCodeMotionBlock 1015c650 (invariant code via GoptInvariantCodeMotion 1015c7c0),
LoptOptimizeLoop (counted loops LoptCountedLoop, LFTR LoptLinearFunctionTestReplace, scalar replacement
LoptScalarReplace 1015a0d0, block-move init LoptBlockMoveInit 10158ea0, hoisting final values
LoptHoistFinalValues 10157220, clean-up LoptCleanUpLoop 10102030). Rules as in opt.md 8 [D], with these 17.00
conditions [C]:
- Invariant code motion (GoptInvariantCodeMotion) hoists a tuple whose result symbol is live-in-available
  (region constant bit sets 0xde28/0xde30/0xde2c), whose operands are all loop-invariant (GoptInvariantCodeMotionOk
  per symbol operand), that has no side effect, and that is not a copy/PAREN shuffle
  (`t = a; a + t` patterns excluded). Intrinsics are hoisted only if Intrin_attrs bit 0x40 or MscCanCSEIntrin says
  pure and MscWantToCSEIntrin; under PGO 1 the same function returns early. Loads from memory also need the
  alias-set bits (no store/call in the loop that may alias).
- Rotation is already done before the optimizer sees the loop (LgZtripTest1 100496c0, landing pad LgMakeLandingPad1
  10106440): see 3.14.
Inverse: [D] opt.md 8 - a loop whose test is at the bottom with the guard duplicated at the top came from for/while;
hoisted address arithmetic in the preheader = invariant `p + off` / `a * b`; down-counter with `sub reg,1; jne` =
index used only for iteration count (LFTR); `rep stos/movs` = loop copy/fill with provably non-overlapping arrays.

### 3.11 Unrolling: LurWorthIt 1009b6f0, LurUnroll 100866b0 [C gate, D rules]

Gate [C]: not when the function flags bit (+0x850+0x394 bit 30, set by /O1 or /Os style) is on, not under PGO 1,
and only if the loop tree exists. Then all unroll switches are reset to "allowed" (0xef7c..0xefb4). Rules as
opt.md 8.7 [D]: innermost counted loops without calls; complete unroll for constant trip counts of 10 or less;
factor from 6 down to 2 dividing the trip count; float loops by 4 or 8 with remainder; 15.00+ unrolls integer
reductions by 2 with two accumulators. Runs before the sweeps, so each unrolled copy is optimized (CSE, constants)
as hand-written code. Inverse: repeated bodies with advancing constant offsets = small constant-trip `for`; the
absence of unrolling on a visible counted loop = /O1-/Os, a call in the body, EH, or a loop with an early exit.

### 3.12 GoptCleanUp 100a3260 [I]

Last step of GlobalOptimize: hash temps with one def and one use go back to expression trees; trivial identity
OPASSIGN removed (CmpLeafs dst/src equal); shift ivals fixed (IsShiftOp, FixIval); shortening converts re-inserted
(MdmPutShorteningConverts); block-move leftovers removed (LoptRemoveBlockMoveInitType, MscHandleBlockIntrinsic).

### 3.13 SSA passes on the tuple IL (SsaOptimize 10065b40 family) [I]

17.00 builds SSA twice in GlobalOptimize (before sweeps and for range info) and again on machine IL in
LateGlobalOptimize. SsaGopt* rename, SsaGoptPageInPhis build phis, SsaPrunePhis / SsaPruneAliasedPhis drop dead ones,
SsaSearchCmovs and SsaValidateCmovBlock mark cmov candidates (3.15). Effect on the output: copy/constant
propagation across joins the 14.00 sweeps could not do; a value assigned on every path and merged is a single
register without extra mov.

### 3.14 Loop rotation LgZtripTest1 100496c0, LgBuildLoopGraph 100b63f0 [D, name C]

17.00 keeps the 14.00 rule: while/for loops are rotated (guard at top, test at the bottom; the guard is a
duplicated copy of the test block); LgUsefulZtripTest 10102a90 / LgDontDupLoopTest 100483b0 decide not to
duplicate, LgReexamineZtripTestFlags 1004a540 re-checks after SSA. Inverse: bottom-tested loop + a separate top
guard = while/for with unknown trip count; a single bottom test without guard = do-while or a loop with a
provably non-zero first trip.

### 3.15 Cmov formation: SsaSearchCmovs 1009bd50, SsaValidateCmovBlock 1009bef0, GoptCanonicalizeMinMaxOpquestion 1018af30 [C partial]

Shape searched [C]: block B ends in a conditional branch (OPCMP + kind 0x11) with exactly two successors X, Y where
one successor (the "side") has one predecessor and flows into the other (the join): a triangle
`if (c) t = a; join:`; side block validated by SsaValidateCmovBlock (single OPASSIGN of cheap expression; no
calls/loads that might fault, found through SsaSearchCmovIndirs which records the two assigned operands). The
SsaOptimize flag then turns the join phi into OPQUESTION (select) and the machine code selects with cmov.
GoptCanonicalizeMinMaxOpquestion rewrites an OPLOAD from an OPQUESTION of two address leaves into an extract of the
select (min/max of two loaded values, vector min/max).
Inverse: `cmovcc` = `x = c ? a : b` or `if (c) x = a;` with both a and b already computed (no side effect, no
memory read in the arm that could fault); a branch where the source had a conditional assignment means the arm had a
call, a possibly-faulting load, or more than one tuple.

### 3.16 MscAvoidStoreForwardStalls 10179940 [C]

Native only. Scans a function's tuples for a store of a wide value to a symbol followed by a read of a narrower
(power-of-two size < 8) piece of an overlapping equivalence-class symbol (struct/union/array local accessed at two
widths, `SymMakeEquiv`) later in the same region with no call between (a counter holds the last call/exit position).
Rewrites the reader to take the piece from the stored register: `OPSHR(stored, offset*8)` of the original value, then
a register retype (MakeReg 0x4fb). Pieces larger than 8 are cut into 8/4/2/1 pieces. Skipped for 16-byte
types above the vector limit. Effect: `union { int i; char c[4]; } u; u.i = v; use(u.c[1]);` becomes a shift of v, no
store/load round trip, and the local is not materialised.
Inverse: `shr reg, 8*n; movzx` of a register that was stored to a stack slot earlier = a union/struct/array type pun
or `((char*)&x)[n]` of a recent store; the matching stack store is still there only if the symbol is also read
whole.

### 3.17 Opeq 1004dde0, OpeqBitAssigns 1009a970, OpeqTryBitAssignRewrite 101a45b0 [C partial]

OpeqTryBitAssignRewrite: `x = (x & K) | y` style bit-field assignment: finds the OPAND of the destination operand
(OpeqSearchForAndOfOpr) and a following OPOR 0x532 on the same symbol (CmpLeafs dst == src), checks that nothing
between partially interferes with the memory operand (ItfPartialInterf), then rewrites the load and store operands to
memory-operand form (ReplaceSrcMemOpt / ReplaceDstMemOpt): the read-modify-write becomes `and [mem], K` / `or
[mem], y`. Opeq converts `x = x op y` for a symbol x into the two-operand form. Inverse: `or [mem], r` / `and [mem],
imm` on a field = `s.f |= v` or `s.f = (s.f & ~m) | v` with s.f not otherwise cached in a register in between.

### 3.18 OptFuncExpr 100a74b0 / OptExpr 100a76a0 / OptPeeps 100aca70 (expression trees) [D rules, structure C]

OptExpr walks a statement's tree bottom-up and applies OptPeeps per node; run in InitialOpts and again after
GlobalOptimize (mode 2). Opcode cases read in OptPeeps [C]: OPCONVERT (0x514: float constant narrowing
OptDoubleConstMakeSingle when only used in float arithmetic: `x * 2.0` with float x becomes float multiply under
/fp:fast), OPNOT (0x515: double not removed), OPNEG (0x516: OptTryNeg: `a + -b` -> `a - b`, `-(-a)` -> a),
OPADD/OPSUB (0x52c/0x52d: x-x -> 0 for ints, hoists out side effects first OptHoistOutSideEffect, `a+(-b)`),
OPMUL (0x52e: `x*2^k` / `(x<<k)*c` OptShlToMul, shift-of-mul folding), OPDIV (0x534: float divide by pow2 -> mul under
/fp:fast; int divide checks), OPREM (0x535 -> OPAND 0x531 when the divisor is a power of two and the dividend known
non-negative, OptIsPositive), OPSHL/OPSHR (OptFoldShifts: `(x << a) << b`, `(x >> a) >> b` with constants),
OPAND (OptPushCstMask, OptAndMask: constant masks pushed through shifts/converts), OPOR (OptRotatePeep with
rotates 0x9f/0xa0: `(x << n) | (x >> (32-n))` -> rotate), OPXOR (`x ^ -1` -> OPNOT). Remaining rules in opt.md 2 [D]:
reassociation (`(a+b)+c` flattening, which stops `h(a+b)+(a+b)` from sharing), distribution (OptDistrib 1004ca30
`a*(b+c)`), constant folding (OptConstFold). Inverse: [D] opt.md 2 and invert.md.

### 3.19 Peepholes on x64 machine IL (Peeps 100805c0, PpSsa* via SsaPeepIterations) [C names, bodies partly read]

- PpGenBitTest 10080fb0 [C]: `if (x & (1 << n))` / `(x >> n) & 1` tested against 0 with EQ/NE (cc 1/2): the OPAND
  with a `1 << n` operand (PpIs1ShiftLeft on either source) whose other operand is a register or symbol, non-managed
  and not _FWvmSafe, becomes a bit test (0x13b/0x160/0x161 = `bt`), cc changed to carry (jc/jnc: 0x0a / 0x07).
  Inverse: `bt reg, reg` + `jc/jnc` = `x & (1 << n)` against 0 (or `(x >> n) & 1`); a plain `test` with a constant
  mask came from a constant bit.
- PpZeroExtendPeep 1019bd80 [C]: `movzx t, r` that follows a narrow store/def of the same register chain with no
  killing instruction in between is folded into the producer (the producer is retyped/copied, opcode via
  PpZeroExtendPeepGetOpCode), eliminating a separate zero-extend. Inverse: a `movzx` that disappears after an `and`
  with a narrow mask or after a `movzx` load = conversions of already-extended values.
- PpExtraCompare / PpSsaExtraCompare [I]: drops a compare whose flags are already set by the previous ALU
  instruction (`add/sub/and ... ; test r,r` -> flags of the ALU op) when the condition is EQ/NE/sign-based.
  Inverse: a `jz/js` that follows an arithmetic instruction with no `test` = `if (a - b == 0)`, `if (x &= m)`,
  `if ((r = f()) ...)` forms; where the source compared separately and the game shows the extra `test`, the flags
  were clobbered in between or the condition is signed-greater/less (needs OF).
- PpEliminateMoves / PpSsaTryRemoveMOV / PpSsaRegCopy [I]: register-to-register copies are propagated and removed when
  the source is not redefined; PpCommutativePeep swaps commutative operands to remove a mov; PpLocalCSE shares
  identical loads/computations inside one machine block; PpAddrFold / PpOptimizeGlobalAddrs fold constant offsets into
  addressing modes and share a base address of a global array.
- PpSsaLea / PpSsaMovAddToLea / PpSsaALUToLea / PpSsaSplitComplexLea [I]: `mov; add` and `add r, r2` shapes become
  `lea`. Inverse: `lea eax,[rcx+rdx]` = plain add when the sources must survive (non-destructive add).
- PpSsaFoldShl / PpSsaShl / PpSsaSar / PpSsaXOR / PpSsaMovZero [I]: shifts combine; `mov r,0` becomes `xor r,r`.

### 3.20 Branch prediction and flow clean-up [C where read]

- FgSimpleBranchPredict 1018e9a0 [C]: for a block ending in two consecutive conditional branches, compares the loop
  nesting/weight value of the two targets (block +0xb8) with the current block's (+0xb8); when the
  target of the first branch sits in a deeper/equal region and the second would stay in a shallower one it inverts
  and swaps the pair (FgInvertAndSwapBranches). Effect: the more frequently executed (deeper loop) path is the
  fall-through. Inverse: which arm of an if/else is physically first depends on loop depth of the targets, not
  on source order; if the source order is the opposite, one of the arms leaves the loop (break/continue/return).
- FgEliminateTailRecursions 10189220 [C]: a self call in tail position becomes a jump to the entry when the function
  has no EH (flag 0x4000000 off), is not marked noinline/CRT-special (flags 0x800 and 0x800000/0x20 tests) and PGO is
  not 1. Inverse: a `jmp` back to the function top where the source calls itself with `return f(...)`; a real
  recursive `call` in the game means EH, address-taken args, a non-tail use of the result, or a mismatching
  calling convention/parameter size.
- FgReturnValueMerge 1019d8f0 [I]: all returns of a function with the same return operand share one return block.
- FgTryLoopInversion 100b48c0 [C]: not under PGO 1 or inside a try: the block after a conditional jump to an
  exit/inverted compare is scheduled with a DAG pass (FgDag*) so a loop's test duplicate is pulled below: used for
  `while` loops whose test block follows. Inverse: duplicated test code at loop top and bottom.
- FgCrossJumpRemove 100b58e0, FgTryTailMerge 100b6d60, FgTryHeadMerge 100b4540, FgDoCommonTailMerge 100b4e10 [D]:
  identical instruction tails/heads of two blocks merge (tailmerge.md in c2scope). Inverse: two source arms ending in
  the same statements share one copy with a jump; two returns of the same value become one `ret`.
- FgCompareMerge 100b4910 [D]: a compare repeated in the two arms of a branch merged. FgRemoveRedundantJcc 101c2520,
  FgFixInvertedBranches, FgFixJccToJcc, FgRemoveJumpToNextInstr [I]: jumps to the next instruction vanish,
  `jcc L1; jmp L2; L1:` becomes `jncc L2`, a conditional jump to a conditional jump retargets.

### 3.21 Inlining: Inline 100969c0, InlCallGraphDecision 1010af70, InlineeIsTooBig 101980b0 [C partial, D]

Cost model read in InlineeIsTooBig [C]: volume = (number of actual arguments that come from a defined temporary +
2) * `_InliningVolume`, plus one more unit when TLS 0xdd08 (an EH / catch scope) is set, plus two units when the
callee has the flag pair (0x200000 or 0x800000) with 0x20 (e.g. __forceinline-like attributes) - those two units
are refunded when a block ending OPENTER/OPEXIT-like tuple kind 0xe shows up. Then each tuple of the callee body
is counted (kind 0xc operations +1, calls/kind 0x12 +2) and the callee is too big when the sum exceeds the volume.
A call whose argument list is a compare against a parameter-dependent constant (InlBenefitForScope, GoptIntCmpEval
on actual constants) gets a benefit: branches folded by the known argument count as removed code (parameter
comparison tables InlNewParamCmpTable). The rest of the decision (call-site hotness, /Ob levels, `inline` keyword,
recursion, EH, alloca, setjmp, varargs) is in inline.md [D].
Inverse: a call that exists in the game's code although the callee is small = callee was defined later in the TU
(not yet compiled), is in a different TU without /LTCG, has varargs/alloca/EH/a loop with too much code, or the call
site passes non-constant arguments to a callee whose benefit came from constant arguments; a function body that
is fully inlined = small callee with constant arguments that fold branches (benefit).

## 4. What is new in 17.00 compared with the 14.00 text (opt.md / port-1700.md)

1. Sweep 1 is not "CSE off": compares are CSE'd in sweep 1 (0xde59), full CSE in sweep 2 only [C].
2. GoptRangeCmpFold (two compares of one variable become a biased unsigned compare) [C].
3. GoptRedirectConstantCompareJump (jump threading on repeated compares), GoptConstantReturnBlk, GoptRemoveRedundantCmp
   with dominator assertions (GdfInsertAssertions + WpaRangeGlobopt value ranges) [C].
4. SSA copy/constant propagation (SsaOptimize x4 in GlobalOptimize) and cmov selection (SsaSearchCmovs) [C order].
5. Auto-vectorizer (Vectorize 101637f0, VectWorthIt) and SSA vector peepholes (PpSsaBlockSIMD, PpSsaBroadcast...) [C order].
6. btopt 10102b70: bit-test group optimizer after the sweeps [C order].
7. GoptFoldRotate 101adad0 / GoptFoldByteSwap 101c3410: constant fold of rotates and byte-swap intrinsics [I].
8. MscAvoidStoreForwardStalls (union / punned reads from a recent wider store) [C].
9. LateGlobalOptimize on machine IL (zero tracking LgoTrackZero/LgoEvaluateZero 8 KB, dead code LgoDeadCode, SSA
   peepholes) [C order]; LgoTrackZero knows which register halves are zero, so `mov r32,r32` zero-extensions and
   `xor` zeroing disappear after earlier 32-bit writes (x64: a 32-bit write clears the upper 32 bits).

## 5. Coverage and what is left

Read in code: GlobalOptimize and PreLower order, GoptOptimizeInstr, CSE and too-cheap list, CompareSpecialCase,
RangeCmpFold, RemoveRedundantCmp, RedirectConstantCompareJump (outline), canonicalize (divide), cmov search,
store-forward stalls, bit-assign rewrite, PpGenBitTest, PpZeroExtendPeep, branch prediction, tail recursion,
LurWorthIt, inlinee size, invariant code motion (first half).
Part 2 (section 6) and part 3 (section 7, 2026-12-19) read most of the list below; section 7.7 has what is left.
Not read in part 1 (named only): HshBuildTable value numbering details, GdfRemoveDeadStores (6.7 KB), GoptCopyPropagation
(1.7 KB), LoptScalarReplace / LoptStrengthReduce bodies, LgoEvaluateZero, Vectorize*, Fg tail merge details,
PpExtraCompare (3.3 KB), SsaPeepIterations bodies, OptPeeps arms other than the headers listed. For those, opt.md /
loopopt.md / invert.md (14.00) remain the reference; stage 3c follow-up should re-read them against the 17.00 code
one function at a time (the VAs are in this file and in gopt_inverse.json).


## 6. Stage 3c part 2: bodies read (hash/CSE, copy propagation, dead stores, loop strength reduction, peeps)

Tags as above. Rows are in gopt_inverse.json (indices 0-77 are part 1, with the edits listed in 6.9; 78-112 are new).

### 6.1 HshBuildTable 100a4b80, HshFindEntry 100a1f20, HshGetKey 100a57e0 [C]

What is hashed. HshBuildTable walks every tuple. Tuples of kind 0xc (expression) other than OPASSIGN/OPCOMPARE get a hash
entry unless QuerySideEffectHelper is true (volatile, calls inside). Opcodes 0x53f-0x544 (assertion forms) go to
HshEnterAssertion instead. OPCMP goes to HshCompareAssertion. Kind 0x10 (question-mark form) is entered as 0x552 with its
three operands. Kind 0x12 (intrinsic call) is entered only when Intrin_attrs bit 0x40 or MscCanCSEIntrin allows it,
MscWantToCSEIntrin agrees, and the destination has no side effect. Kinds 0xd/0xe (calls) are never entered; they only get
their destination marked SDSU->SDMU when the destination symbol has a defining tuple.

Canonical form before hashing: a signed-integer OPSUB (type class bits 0x1000) with a constant right operand becomes OPADD
of the negated constant. Unsigned subtraction is left alone.

Key: `((type & 0xfff) + opcode + sum of HshGetLeafVal(operand)) % 101` (0x65). HshGetLeafVal is the symbol key for symbols,
the low byte of an integer constant, the symbol offset for address leaves.

Match (HshFindEntry): same opcode, and
- default opcodes (add, mul, load, ...): type word identical, OR both types integer-class (mask 0x1e = signed, unsigned,
  pointer) with equal size, OR both vector/aggregate class 6/7 with equal size when the type can be enregistered (not managed),
  OR float types only when they are the same float type; then all operand leaves equal (CmpLeafs); commutative opcodes also
  match with operands swapped (IsOpcodeCommutative);
- OPCONVERT, DIV/REM/SHR, compares: the stricter path (IsCompatibleWith plus EquivType of the operand, and a sign-class
  equality check for the 0x1000 class).
Consequences: `a+b` and `b+a` share; a load of the same address viewed as int and as pointer shares, as float and int does
not; signed `a-5` and `a+(-5)` share, unsigned do not.

### 6.2 What kills an available expression: GoptUpdateAvail 10059380, GoptKillExpr 10055e90, GoptKillAliasesSym 1018ffa0 [C]

For every destination of a tuple (calls are skipped entirely: kind 0x12 returns at once, i.e. intrinsic calls do not kill):
- destination symbol with no alias class (sym+0x1c == 0), or flag +0x3a bit 0, or the tuple is a call result (kind 0xe), or
  GoptIsCompromisedExpression: remove from the available set (0xde08) every expression that reads the symbol (vector +0x48),
  and run GoptKillExpr on every sibling symbol of the same parent whose byte range [off, off+size) overlaps; GoptKillExpr
  recurses over overlaps. Non-overlapping fields of one object do NOT kill each other.
- otherwise (aliased symbol that is a plain copy target): only the recorded copies (+0x4c) are killed, siblings via
  GoptKillAssigns.
- destination of kind 7 or 8 (global/static) or symbol flag +9 bit 1 (address taken): GoptKillAliasesSym also removes the
  symbol's whole alias-class vector (TLS 0xe294 table).
- sweep-2 only (TLS 0xde58): copies of the destination are dropped from the copy set 0xde10 and the tuple becomes the
  new copy source.
Not read: the jump table for writes through memory references (kind 6 destinations); loads through pointers are killed by
the hash-entry kill lists built by HshBuildKillLists (HshInsertKill, HshUpdateKillVectors are bit-vector plumbing only).
Rules 13 and 14 of part 1 stay valid for symbols; for pointer-based loads only the general statement (no type-based alias
analysis was found in these bodies) is supported.

### 6.3 The null-test-then-dereference double load: REJECTED as a rule, replaced [C]

Part 1 (row 60, 14.00 text): `if (p) p->m` loads p twice because the compare reads the pointer with a different IL type.
On 17.00 HshFindEntry treats signed, unsigned and pointer types of equal size as one class, and the CSE in sweep 2
(GoptCommonSubExpression 101565b0) removes the second load whenever its hash temp is available. So a source
`if (o->p) use(o->p->m)` gives ONE load of o->p. When the game's code loads twice, one of these holds: a kill between (store
through a possibly aliasing pointer, call, write to an overlapping symbol); a volatile access; the two accesses have
float vs integer class; the second sits where the first is not available on every path; the function has 10,000 or more basic blocks
(no sweeps). Row 60 now says this. No type-mismatch rule survives.

### 6.4 GoptCopyPropagation 1005aca0, GoptFindCopyValue 1005b2e0, GoptCanCopyValue 1010f280, GoptLocalCopyPropagation 100623b0 [C]

GoptFindCopyValue gives the single reaching copy value for a use leaf. It refuses when the instruction is 0x577 (exception
marker), the leaf has side effects, the use is flagged +0xd bit 3, or (managed) GoptWvmCanCopyProp says no. It looks through
the symbol's overlapping siblings' copy lists; for every candidate in the available-copy set the value must not be killed
by a side-effect source or by an overlapping non-identical symbol (then none), otherwise GoptCanCopyValue decides.

GoptCanCopyValue refusals:
- loop phase (0xde5f): value is an induction variable and LoptCantCopyPropVariable says keep the variable; or the IV has
  no landing-pad value;
- PGO instrumented (0x1073c == 1) call whose first operand would become a procedure address;
- types: integer-class copy narrower than the use ((copy&0xfff) < (use&0xfff)); constants of class float wider than 4
  bytes into a float use; any class 6/7 (aggregate/vector) constant;
- constants (leaf kinds 7/8) and procedure addresses (kind 4) into a memory-address operand (+0x1c bit 0x80);
- compare operands: a copy that is already one side of the compare, or a compare that GoptDetermineCondition cannot decide
  after the substitution (the assertion table is consulted: HshGetAssertionOpcode / HshFindEntry);
- managed code: intrinsics 0xba5/0xba6.
GoptCopyPropagation itself adds: with function flag 0x4000 (MscAvoidGlobalRefetching) a copy whose value is a global
symbol (kind 7, not an SSE mask constant) is not propagated; with flags 0x78000000 an import call target is replaced by
get_import_helper; after substitution an OPLOAD whose operand became a register/constant is turned into OPASSIGN (0x510);
a compare that changed is re-hashed; `x - const` with an unsigned-class size-4 compare operand is re-canonicalised
(GoptRehashLexicalHelper).

GoptLocalCopyPropagation (last step of GlobalOptimize) turns 0x512 into 0x510 (0x511 when a destination is volatile), OPPAREN
between defined symbols into 0x510, then merges `t = e; x = t` into `x = e` (Forward) when t's first use is that copy, t is a
plain local and the copy is the next side-effecting tuple, else the Reverse direction. Rows 18 and 19 of part 1 upgraded to [C]
with these conditions.

### 6.5 Dead stores: GdfRemoveDeadStores 1009ea20, GdfInstrLiveDead 100a0490, Tuple::QuerySideEffectForDeadStore 101e7830 [C partial]

GdfRemoveDeadStores is bit-vector driving (live-out per block, loop fix-point; blocks in loops are iterated from the loop
start, flag 0xdd85 marks "inside a loop"). The decisions are in GdfInstrLiveDead, per tuple, backwards:
- tuples marked 0x25 == 1 or 2 are skipped;
- `x = x` with no side effect: deleted;
- destination a symbol (kind 1/2): dead if not live after, none of its overlapping equivalents live (parent's member list,
  overlap by offset ranges), no side effect; symbols with a defining tuple use their per-symbol flag bytes (+0x38 live, +0x39
  dead). GdfNoteDeadStore records the change (and a loop-changed flag);
- destination a memory reference: when the base is a pointer symbol with a single known target (type 1, attribute bits
  (+0x3f>>1&7)==1, no offset, +0x40 bit 1) it is analysed as a store to that target. Other pointer stores are deleted only
  when a later tuple stores to the same address expression with no use in range (ItfUseInRange == 0) and no side effect;
- calls (kind 0xe): kept unless the callee has IPA flag bit 4 of +0x3f (side-effect-free, TLS 0xdd2c == 0); noreturn
  callees (+0x20 bit 0x80, or ipIsNoReturn) are always kept; a dead result of a call/volatile load that must stay is
  redirected to a temp register;
- intrinsics 0x553 with id 0xdf/0xde (the pair used for scoped temporaries with an address) are rebuilt with a fresh
  user variable when the store is dead.
Not read: GdfCalcLiveDead (live-out construction). Part 1 rows 57-59 keep tag D; new rows 78+ carry the [C] parts.

### 6.6 Strength reduction: LoptStrengthReduce 1015e900, LoptFindCandidates 1010e7f0, LoptBuildAddressModes 10161000 [C]

LoptStrengthReduce repeats up to 32 rounds: find candidates (mode 1), make an IV or region-constant for each
(LoptMakeIVorRC), insert `t = new` after the candidate, put the update in the loop (LoptInsertIVUpdates), delete the original
expression, re-run block optimization and dead stores, re-find IVs. Nested reductions (IV of an IV) fall out of the rounds.
Candidates in mode 1 (integer class only, mask 0x1e, tuples not marked 0x25 in {1,2}, not already an IV update):
- OPADD IV + region constant (either order, swapped when needed) when the IV has a basic increment, is loop live-in, types
  compatible and the add is not an interior GC pointer; OPSUB likewise (the sub form with a "lengthened" operand has an extra
  range test);
- OPMUL IV * region constant when LoptSymIsBadSRCandidateMul / LoptSrcIsBadSRCandidateMul say the multiplier is fine and
  neither operand symbol is in the 0xde1c set;
- OPCONVERT to 8 bytes of a safe IV that LoptCanWidenInductionVariable accepts (this is the int->int64 index promotion);
- mode 2: compares of an IV with a region constant (LFTR); mode 3: loads/stores through an IV address; mode 6 (address
  modes): see below.
Float IVs are never candidates.
LoptBuildAddressModes then walks candidates from mode 6 and rebuilds `[base + index*scale]` when the canonical IV's multiplier
is the constant 1, 2, 4 or 8 and its base is loop live-in; compares of the pointer IV against a region constant are rewritten
to index compares (LoptCompareFoldable / LoptRewriteUnfoldableCmp). So a moving pointer in the game's code means element
size outside {1,2,4,8}, a second non-compare use of the pointer IV, or a non-basic increment. Rows 28 and 29 of part 1 are
corrected (LFTR keeps the compare direction; the 14.00 displacement conditions are absent).

### 6.7 LoptScalarReplace 1015a0d0 [C]

Candidate: an OPASSIGN with a memory-reference source or an OPLOAD with a memory-reference operand whose base pointer's
defining leaf is a region constant (loop invariant) and whose type can be enregistered (TupleType::CanEnreg). The location
is promoted to a fresh temp (symbol flag +0x3a bit 0x80) if no other tuple of the loop refers to the underlying symbol or
any member of its equivalence list directly (kind < 3 leaf without the memref flag), and every memory-ref use is a plain
side-effect-free OPLOAD (source side) or OPASSIGN (destination side). Volatile or otherwise non-plain accesses cancel it.
Loads: one hoisted load in the landing pad (only if the loop reads it); stores: one store in the exit pad (LoptOptimizeSinkPad)
(only if the loop writes it). A store that dominates all loads skips the pre-load. LoptSymHasSRBlockingHshDefs refuses
symbols whose hash def is an add/sub/mul-class tuple (0x52c-0x52d, 0x53a) that is not an IV.
Inverse: an object field read/written every iteration but kept in a register for the whole loop = base pointer not
modified in the loop and no call/alias access in between; a field that is reloaded each iteration = aliasing access, call
or volatile in the loop, or a loop-varying base.

### 6.8 Expression peeps and SSA machine peeps [C]

OptRotatePeep 10170250 (native, size <= 8, unsigned type): `(x << a) | (x >> b)` over equal trees with constants summing to
the bit width, or counts `n` and `W + (-n)`, becomes the rotate intrinsic by size (0x9f/0xa0 for 32 bit, 64-bit ids
0x32d/0x32e, 8/16-bit ids 0x5f5-0x5f8); signed source or non-equal / side-effecting trees stay shifts.
OptDistrib 1004ca30 + OptIsLegalDistrib 1004cd70: constant multiply or left shift over an OPADD with a constant operand
distributes when the product does not overflow (checked by FixIval round trip); callers OptTdCanonTree, OptPureExpr,
Factoring, OptCleanupHelper. OptIdentityCst 1004d4d0: identity constants (0 for add sub shl shr or xor, 1 for mul div,
all-ones for and; float 0.0 only if FPMOperationIsAllowed(3)). OptPopCvt 1004c100: narrow arithmetic by pushing the convert
down. OptTryNeg 100747c0: negation pushed through neg/sub/add/convert/constants (body partly garbled in the decompile; the
opcode set is [C], the mode semantics [I]). OptPeeps call sites of these: OptTryNeg at lines of the OPADD/OPSUB arms,
OptRotatePeep from the OPOR arm (both rotate directions).
SsaPeepIterations 10076bf0 is a fix-point driver over the PpSsa* peepholes listed in the row for it. Read bodies:
PpSsaMovZero (mov r,0 -> xor only with flags dead), PpSsaMovMinusOne (mov r,-1 -> or r,-1 with flags dead), PpSsaSubToCmp
(sub with dead result -> cmp), PpSsaLengthenCompare (16-bit compare against immediate -> 32-bit compare of the extended
register). PpSsaXOR and PpSsaTest/SrcTest/Cmp are garbled in the decompile and stay [I].

### 6.9 Changes to part 1 rows

| row | pass | change |
|---|---|---|
| 13 | GoptCommonSubExpression | D -> C for symbol-based constant offsets (overlap test of GoptKillExpr); pointer-based form unchanged |
| 14 | GoptKillExpr | text extended: aliased/global writes run GoptKillAliasesSym |
| 18, 19 | GoptCopyPropagation | D -> C with refusal conditions |
| 28 | LoptLinearFunctionTestReplace | CORRECTED: LFTR keeps the compare direction; no down-counting rewrite |
| 29 | LoptStrengthReduce | CORRECTED: moving pointer iff scale not 1/2/4/8 (or extra IV uses); 14.00 displacement conditions absent |
| 60 | GoptCommonSubExpression | CORRECTED: 14.00 type-mismatch double load rule rejected on 17.00 |
| 57-59, 61 | dead stores, single-use copy | unchanged (D) |

Not covered, still open: GdfCalcLiveDead, HshEnterAssign (39 KB, assignment entries and copy lists), the kill-list builders
beyond HshInsertKill, LoptOptimizeBlocks internals, LoptFindInductionVariables, the OPOR/OPAND arms of OptPeeps beyond the
rotate call, PpSsaTest/SrcTest/Cmp/IndirLoad/IndirStore bodies.


## 7. Stage 3c part 3 (2026-12-19): decisions across statements, read in code and checked by probes

Every rule here was read in the code [C] and then measured with `python rc/cppprobe.py run --families optc`
(probes `opt|licm|*`, `opt|ldre|*`, `opt|fwd|*`, `opt|dead|ptr_*`, `opt|tail|*`, `opt|ppcmp|*` in data/probes.jsonl).
Rows 113-124 of gopt_inverse.json carry the new rules with `probe`, `verdict` and `inverse` fields; rows 13, 14, 26, 27,
44, 48, 58, 59 got a `probe` / `verdict` (44, 48, 58 upgraded to [C]).

### 7.0 Corrections to the part-1 probe summary (c2_inverse_plan 2026-12-19 00:10)

- "A store to another field forces the reload": WRONG for the same base. `opt|cse|load_store_otherfield` gives ONE load.
  The disambiguation is on machine SSA (7.2): same base register, disjoint byte ranges = no alias.
- "A loop-invariant member load is NOT hoisted": WRONG. `opt|licm|invariant_load` is vectorized; the load is hoisted once
  per loop copy (vector pre-header, unrolled scalar pre-header, remainder folds it into `imul r, [mem]`). The 77 vs 74
  instruction difference is the per-copy load, not a missing hoist. List-walk loops (never vectorized) show one hoist.
- "Identical tails are NOT merged": WRONG. `opt|tail|same_call` IS tail merged (one `call g1`, one `jmp g0`); it differs
  from `merged` only in how the argument is selected (`mov ecx,1; jne; mov ecx,2` vs `neg; sbb; add` for `?:`).

### 7.1 Invariant code motion: GoptCodeMotionBlock 1015c650, GoptInvariantCodeMotion 1015c7c0, GoptInvariantCodeMotionOk 1015b830 [C]

GoptCodeMotionBlock sets the available set of a loop block to the AND of its in-loop predecessors' out sets, computes
`dom = LoptBlockDominatesAllExits(block, loop)` and calls GoptInvariantCodeMotion on every instruction tuple.
A tuple is hoisted to the landing pad (TLS 0xde54) when all hold:
1. its result hash temp is in the available set (sparse bit vector 0xde08) - nothing in the loop killed it (a store through
   any may-aliasing pointer, a call, a write to an overlapping symbol);
2. `(dom and bit in 0xde30) or bit in 0xde28 or bit in 0xde2c` for the result symbol: a block that does not dominate every
   loop exit hoists only results that are already region constants - loads are never speculated;
3. no side effect (Tuple::QuerySideEffectHelper(t, 1)): volatile and calls stay;
4. intrinsics only when pure (Intrin_attrs 0x40 or MscCanCSEIntrin, and MscWantToCSEIntrin); under PGO 1 they leave early;
5. not a copy shuffle (`t = a; a + t` forms with OPADD/OPSUB 0x52c/0x52d whose operands are the copy's own leaves);
6. every symbol operand passes GoptInvariantCodeMotionOk (bit in 0xde28 and (bit in 0xde1c or not in 0xde14));
7. a memory operand whose base pointer symbol is defined in any block of the loop (block bit set +0x4c) blocks the hoist
   when (2) did not already make the result a region constant.
After the move the result joins 0xde28 / 0xde1c and the loop's set, so chains (`p->p->i`) hoist one link per tuple.
Placement: the landing pad sits after the loop's zero-trip guard (LgZtripTest1), so a compiler-hoisted value is computed
after `test; je`, a hand-hoisted local before it.

| probe | result | verdict |
|---|---|---|
| licm list_load vs list_load_hand | hoisted after the guard vs before | confirmed (1, placement) |
| licm list_expr vs list_expr_hand | `imul; add 7` after the guard vs before | confirmed |
| licm list_chain | both loads of p->p->i hoisted | confirmed |
| licm list_store, list_call | `imul r, [rcx+4]` / reload every iteration | confirmed (1) |
| licm list_cond vs list_cond_hand | `add eax, [rcx+4]` inside the if vs register | confirmed (2) |
| licm list_volatile | separate mov each iteration | confirmed (3) |

### 7.2 Load reuse and store forwarding on machine SSA: PpSsaIndirLoad 10073630, PpSsaIndir1Compatible2 100a3060, PpSsaIndir1Overlaps2 1019ab30, PpSsaIndir1Covers2 100722f0, PpSsaTupDominatesIndir 10073580 [C]

Two memory operands are COMPATIBLE when they have the same addressing shape (scale bits 0x1c00, segment), the same
displacement symbol, a base on both or neither, an index on both or neither, and the base (and index) registers are the
same SSA value. Compatible operands with disjoint `[disp, disp+size)` do not overlap; anything else may overlap.
PpSsaIndirLoad replaces a load by the register of an earlier store or load of the same address when the earlier access
covers the later one, both are integer or both float class (type class 0x5000), the register can be narrowed
(MscCanResizeRegisterToSize), and the earlier one dominates: in one block a forward walk of at most 100 tuples finds no
store or call whose destination partially interferes (ItfPartialInterf); across blocks plain dominance.

| probe | result | verdict |
|---|---|---|
| ldre store_disjoint (p->c), store_const_index (p->arr[3]), store_derived_base ((p+1)->i) | one load | confirmed |
| ldre store_overlap (byte inside p->i) | reload | confirmed |
| ldre store_index (p->arr[k]), store_other_base (q->c), store_global (gv) | reload | confirmed |
| fwd wide_narrow (int store, short read) | `movsx eax, dx` | confirmed |
| fwd narrow_wide, float_int | reload | confirmed |
| fwd other_base_between | reload | confirmed |
| 100-tuple window | - | not testable (tuple CSE removes the reload earlier) |

### 7.3 Dead pointer stores: GdfInstrLiveDead 100a0490 (6.5) measured

| probe | result | verdict |
|---|---|---|
| dead ptr_store_store (`p->i=1; q->c=2; p->i=3`) | first store gone | confirmed: other stores are not uses |
| dead ptr_load_between (`t = q->i` between) | both stores kept | confirmed: a may-alias load is a use |
| dead ptr_self_load_between (`t = p->s` between) | first store gone | confirmed: disjoint same-base load is not a use |

### 7.4 Tail merge and exit duplication: FgTryTailMerge 100b6d60, FgDagFindStartTuple 100b8c60, FgMdInstrsMatch 100b53a0, FgTryCommonTailMerge 100b4d10, FgTryEpilogMerge 101c27c0, FgEarlyTailDup 1016b3f0 [C]

FgTryTailMerge (late flow opts, machine IL after register allocation; not under PGO 1) takes an unconditional `jmp L`
and L. FgDagFindStartTuple walks back at most 30 instructions from each, stopping at labels, conditional branches and
kinds 0x16/0x17/0x19/0xf. Both runs become dependence DAGs; ready bottom nodes are paired by FgMdInstrsMatch (same opcode,
same size bits, equivalent operand leaf lists including registers; calls also need the same callee and argument lists;
EH markers 0x577 never) and moved to the end. If anything matched, the jump is retargeted to the matched tail in L's
block and the duplicate is removed. Statement order inside the two tails does not matter (DAG order), register choice does.
FgTryCommonTailMerge does the same for all `jmp` predecessors of one label; FgTryEpilogMerge runs it for blocks that fall
into the exit when the function has fewer than 101 blocks (+0x3f < 0x65).
FgEarlyTailDup (dop2_GlobalRegAlloc, before register allocation, only with TLS 0xdd08 set): the block that falls into the
function exit is copied into each predecessor when it has no call, its IL instruction count n is 1 or 2 (a constant store
counts 2 because the constant is in a register first) and preds * n <= 8. Each copy then gets its own epilog.

| probe | result | verdict |
|---|---|---|
| tail stores_same_order, stores_swapped | identical code, call and stores shared | confirmed (DAG order) |
| tail same_call | one call g1 + jmp g0 | confirmed (part-1 claim corrected) |
| tail exit_dup1, exit_two_reg, exit_two_reg_3preds, exit_dup1_4preds | statement + epilog copied per path | confirmed |
| tail exit_dup2, exit_two_int, exit_three_int, exit_three_reg | shared tail with jmp | confirmed (count is pre-RA: constant store = 2) |
| tail ret_after_call, cond_between | 1-instruction tail copied per path | confirmed |
| tail exit_call (`g1(p->i)` as tail call) | copied per path | NOT this rule (block has a call): another mechanism, not read |

### 7.5 PpExtraCompare 100b17c0 [C]

A compare against 0 (`test r,r` / `cmp r,0`) is removed when, walking back in the block over instructions that do not
trash the flags (LoTupMayTrashCC), the instruction that last wrote r is an ALU op of the class 0x276-0x285 (and, or, xor,
add, sub); the branch condition is mapped to the flags that op sets (signed `< 0` becomes js/jns). Another compare of the
same operands (0x121/0x4ea/0x4ed) is also folded. Not for lea (no flags), imul, shifts or a nonzero immediate.

| probe | result | verdict |
|---|---|---|
| ppcmp and_ne, and_gt, sub_ne | `and/sub; je/jle` | confirmed |
| ppcmp sub_lt | `sub; jns` | confirmed |
| ppcmp add_eq (lea), imul_ne, shr_ne | test kept | confirmed |
| ppcmp and_ne_cmp5 | cmp 5 kept | confirmed |

### 7.6 Inverse rules (what the game's code says about the source)

1. Invariant load/expression between the loop guard (`test; je`) and the loop label = written inside the loop; the same
   code before the guard = a local computed before the loop.
2. An invariant `p->m` as a memory operand in every iteration = the loop stores through a pointer or calls something;
   kept in a register instead = the programmer cached it in a local.
3. Invariant load inside a conditional arm of a loop = read inside that `if` in the source (loads are not speculated).
4. A separate mov of an unchanging location every iteration with no store/call in the loop = volatile access.
5. One load per loop copy around a vectorized loop = the member read in the loop body, not a hand-hoisted local.
6. One load across a store at another offset of the same register = two reads or one read in the source (no evidence);
   a reload after a store through another pointer / global / variable index = the source read the field twice.
7. Store then reload of the same address = wider read than the store, int/float pun, or a store through another pointer in
   between; `movsx` of the stored register = a narrower read of what was just stored.
8. One store where the source logic implies two = an earlier store to the same field with only stores or disjoint
   same-base reads between; a read through another pointer between keeps both.
9. `mov ecx,K1; jcc L; mov ecx,K2; L: call f` = the call written in both if/else arms with different constants;
   `neg; sbb; add` = `?:` in the argument. Merged tails do not reveal the order of independent statements per arm.
10. The same 1-2 instruction statement + epilog on every return path = ONE statement after the if/else; a shared tail
    reached by `jmp` = 3+ IL instructions (constant stores count 2) or a call.
11. `and/sub/or/xor r; jcc` without test = `if (r op 0)` on the stored result; `sub; js/jns` = `a - b < 0` on a kept
    difference; `lea`/`imul`/`shr` + test = the sum/product/shift compared with 0.

### 7.7 Still unread after part 3

GdfCalcLiveDead (live-out construction), HshEnterAssign (assignment entries), ComputeReachesAndAliases (9 KB, the tuple
level alias sets; IndirCompleteOverlap 101cc630 read: must-overlap = same single-def base symbol + constant, range
inclusion), HshRebuildAllAliasIndirKillVector, PpSsaIndirStore (machine dead stores), LgoEvaluateZero, Vectorize* (gate and
loop copies), OptPeeps OR/AND arms, PpSsaTest/SrcTest/Cmp, FgDoCommonTailMerge body, the epilog/tail-call duplication seen
in opt|tail|exit_call, GoptRedirectConstantCompareJump's refusal for opt|rcmp|else (compare after an if/else whose arms
end in the same call is not threaded).

### 3.22 Adjacent store merging, measured with cppprobe (2026-12-21) [M]

Two adjacent narrow stores to consecutive fields (`*(int*)(p+0x30) = X; *(int*)(p+0x34) = X;`, raw casts or struct
members alike) become ONE wide store (`mov qword ptr [p+0x30], reg`) only when X is a compile-time constant (0 here);
the same stores of a variable stay two narrow stores (`mov dword [p+0x30], edx; mov dword [p+0x34], edx`), as do
volatile fields. Inverse: two adjacent narrow stores of one register that holds a known constant = volatile fields
(0x142500020: `volatile int m30, m34`, a spin-lock pair) or a non-constant value in the source; never a literal
constant. A lift that propagates the constant into both stores gets them merged (one qword store) and shifts the
code after it. Reach on the open set's latest compiles: 4 functions, 5 rows (small).
