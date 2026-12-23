# c2.dll 17.00.61030 x64 lowering: decision table (stage 3b of c2_inverse_plan.md)

Source: Ghidra decompile fn/ (public PDB names) and data tables read from bin/c2.dll (base 0x10000000). Machine
opcode names are `Opcode_name` (0x100226e8, see encode.md); generic IL operator names are c2scope's
`data/opnames.json` (0x510 OPASSIGN .. 0x59a OPINLINE) plus the 14.00 list in
il_tuple.md shifted by +0x283 (0x28d..0x2a0) and +0x287 (0x2a1..0x2d9); EH ops +0x29e. Tags: [C] read in code,
[I] inferred (name guess, structure guess). Everything below is x64 native code (the WVM / MSIL branches
`tls+0xdcf4 != 0 && !_FWvmSafe` are left out unless noted).

Type word (`tuple+0x10`): bits 12..16 = type kind K, bits 0..11 = size in bytes. K 1 = signed int, 2 = unsigned int,
3, 4 = pointer-like ints (mask 0x1e = "integer" for every rule below), 5 = float/double (size 4 = float, 8 = double),
0xc / 0xd / 0xe / 0xf = 128-bit vector kinds (xmm; 0xc int/ps, 0xd pd, 0xe int, 0xf scalar-int-in-xmm) [C from
LoMOVorLEA/LoReturn]. Tuple kind byte (`+0xc`): 1 REG, 2/3 symbol, 5/6 memory, 7 ICONST, 8 FCONST, 0xe CALL,
0x11 BRANCH, 0x12 INTRINSIC, 0x13 SWITCH. Condition codes (tuple+0xf): 1 EQ, 2 NE, 3 LT, 4 GT, 5 LE, 6 GE, 7 B, 8 A,
9 BE, 10 AE, 11 S, 12 NS, 13 P, 14 NP, 15 O, 16 NO [C from `TupCCEncode` 0x10002668 = [16,4,5,12,15,14,13,2,7,6,3,8,9,10,11,0,1]
mapping to x86 cc nibble 0..15; `TupCCUnsigned` 0x100025fc 3->7,4->8,5->9,6->10; `TupCCInverse` 0x100025a4;
`TupCCReverse` 0x10002654].

## 1. Where lowering runs

Pipeline (pipeline.md): `ReadFunction` -> ... `dop2_PreLowerGlobalOpts` 1004ef00 (GlobalOptimize, then **Mul2Shift**
1004dc70, **SizeOpt** 10143160, **Opeq** 1004dde0: constant multiply/divide strength reduction happens HERE, before
lowering) -> `dop2_Codegen` 100971a0 { BGIInsertChecks, GS, `MscPreLowerPeeps` 10097a90, FgInsertPragmas, **`Lower`
10144c70**, ... } -> `dop2_PostLowerPreRegAllocGlobalOpts` 10081d70 (Peeps: PpGenBitTest, PpExtraCompare, PpAddrFold ...)
-> NColor/RA -> `dop2_CodegenFinish` 10091c90 (`LoFinalLower` 100b00b0, post-RA fixups) -> Encode.

`Lower(tagFUNC*)` [C]: pass 1 walks every tuple of the function (`LoLowerTuple`, 10146070); pass 2 walks the list
again and calls `LoLegalize` 10145ae0 on every tuple (operands made legal for the x64 form: memory operand counts,
load-to-register, opeq pairs `dst==src1` via `LoMdGetOpeqPairs`, two-address fix, `LoMdLegalizeSimple/NotSimpleInstr`);
pass 3 sets condition-code uses (`CCSetUse`). Before pass 1: `FgBuildFlowGraphMinimal`, `PogoPreLower`, and for the
managed path `LoTurnFloatIntoInt`. Also callable on a single new tuple (`LoLowerTuple` is reentrant: called from
`CgiOverflowCheck`, `SwMdLowerSubSwitch`, `RtcMDConvertCheck`, `CmdIdentifyImmedCandidates`).

## 2. Dispatch of `LoLowerTuple`

`LoLowerTuple(Tuple*)` [C]: `tuple+8` is the opcode. If it is 0 or > 0x4f4 (a generic IL operator, not yet a machine
opcode) it is lowered; machine opcodes (1..0x4f4) are returned unchanged. First `SmdWidenImmediate` 10146a90 (immediates
that do not fit imm8 get moved into a temp register for ADD/MUL/AND/OR/XOR/SUB/CMP/SHL/SHR with a size-2 constant leaf,
[I details]). Then one big **`switch` on the generic opcode** (case values 0x4f6..0x58f, a compact C switch, not a table
of function pointers). Each case either writes the machine opcode into `tuple+8` itself (via `MapOpcode`, which
only swaps in the VEX form when AVX is on) or calls a per-operator helper (`LoAssign`, `LoConvert`, `LoMul`, `LoMulHi`,
`LoDivBody`, `LoRem`, `LoCmp`, `LoBranch`, `LoLowerCall`, `LoSwitch`, `QuestionLower`, `CgiLowerIntrin`, `LoMBAssign`,
`LoReturn`, `LoNegate`). Opcodes with no case hit `assert(lower.c:0x203)` ("not lowerable"): the cases that only
`break` (0x4f6, 0x548.., 0x56d..0x582) are pseudo-ops that stay as they are (EH records, labels, probes) [C].
Type decisions use the type word of the tuple, never the leaf values, except for constants.

## 3. Decision table: generic IL operator -> machine opcode

(`K` = type kind, `sz` = size in bytes, `WVM` omitted.)

| IL operator | machine opcode(s) | condition | decider VA | tag |
|---|---|---|---|---|
| OPASSIGN 0x510 | mov / lea / movss / movsd / movaps / movapd / movd / movdqa / movq | `LoMOVorLEA` 10146e50 by src leaf and type: address-of leaf (kind 3 symbol, or kind 5 memory except opcodes 0x502/0x503, or kind 3 with kind 4/5/3/6 src) -> lea; K5: sz 4 movss, else movsd(movsdx); K0xc: sz16 movaps, sz4 movss, sz8 movsd; K0xd: sz16 movapd, sz8 movsd; K0xe: sz4 movd, sz16 movdqa, sz8 movq; K0xf: sz4 movd else movq; everything else mov. Float assign whose two leaf kinds are 5/6 and type K1..4 are the plain-move path; unaligned memory -> `LoUnalignedMoveOpcode` 10153950 (movups/movdqu forms) | 10146d30 / 10146e50 / 10147070 | [C] |
| OPCONVERT 0x514 | see section 4 | | 101547d0 | [C] |
| OPNOT 0x515 | not | always | 10146070 | [C] |
| OPNEG 0x516 | neg (int K1..4); float: xorps/xorpd with the sign-mask constant (sz4 xorps, sz8 xorpd) | K | 1014e9e0 / 1014ea10 | [C] |
| OPPAREN 0x517 | mov / lea (as OPASSIGN by src leaf) | | 10146e50 | [C] |
| OPMBASSIGN 0x525 | mov (small struct, `LoTrulySmallMB`), movdqa/movdqu (16-byte xmm move), else a block-copy intrinsic (CgiLowerIntrin -> `rep movs`) or `rep movs` multi-src 0x20c | struct size / alignment | 10045f80 | [C] |
| OPRET 0x528 | mov to the return register (`LoReturn`: rax / xmm0 by K, 0x90 for vectors, 0x70 for 3 special types) then ret | | 1018d940 | [C] |
| OPADD 0x52c | add (int K1..4); addsd (sz!=4) / addss (sz4) for float | K | 10146070 | [C] |
| OPSUB 0x52d | sub (int); subsd / subss | K | 10146070 | [C] |
| OPMUL 0x52e | imul (int, byte-sized `sz<2` -> `imul` 0xf4; sz>=2 -> `_imul2` 0xf5 two/three-operand form); mulsd (sz!=4) / mulss (sz4) float | K, sz | 1019b270 | [C] |
| OPMULHI 0x52f | mul (unsigned K2) / imul (signed): one-operand form, result in rdx:rax (src2 forced to the result register pair) | K | 101a9c30 | [C] |
| OPSHL 0x530 | shl (shift count operand forced to byte type) | always | 10146070 | [C] |
| OPAND 0x531 | and | always (x64 native) | 10146070 | [C] |
| OPOR 0x532 | or | always | 10146070 | [C] |
| OPXOR 0x533 | xor | always | 10146070 | [C] |
| OPDIV 0x534 / OPDIVREM 0x536 | idiv (K1) or div (K2..) ; float: divsd (sz!=4) / divss (sz4); sign setup: sz1 movsx/cbw, sz2 cwd, sz4/8 cdq/cqo into rdx; unsigned: `LDZERO` (xor edx,edx) into rdx | K, sz | 1014db90 (LoDivBody) | [C] |
| OPREM 0x535 | as OPDIV, then result taken from rdx (rem register) | | 1014d410 | [C] |
| OPSHR 0x537 | sar (K1 signed) / shr (unsigned); count forced to byte | K | 10146070 | [C] |
| OPCMP 0x53d | cmp (int); comisd/comiss (ordered cc LT/GT/LE/GE) or ucomisd/ucomiss (cc EQ/NE after TupCCUnsigned) for float; swaps sources and cc (TupCCReverse) when src1 is a constant / for float NaN-safe order; NaN fixups via extra `_jcc` + `LDCARRYI64`(0x10c) when `/fp:` precise flag | K, cc | 101860b0 | [C] |
| 0x53e (the 14.00 OPEQ slot; the compare-flags producer) | bt (bit test) writing the flags register; CF is consumed by the following branch/cc | always | 10146070 | [I name, C opcode] |
| OPCALL 0x545 | call (opcode 0x18) plus return-value mov (rax/xmm0 by K), args via `LoProcessArgs`, scratch reg set via `LoAddCallScratchRegs` | | 100bdc80 | [C] |
| OPBRANCH 0x546 | _jcc (0xff) with the condition from the preceding CMP; unsigned operand type remaps the cc (TupCCUnsigned); compare is moved adjacent (`LoMakeCmpAdjacent`) | | 10044ee0 | [C] |
| OPGOTO 0x547 | jmp | always | 10146070 | [C] |
| OPSWITCH 0x550 | jump table: mov base (image base) ; movzx / movzxd table entry (byte / dword index table; 2-level table when `SwMdTwoLevelJumpTable`) ; add base ; indirect jmp. Sparse / sub-switch -> `SwMdLowerSubSwitch` compare chain | `tuple+0x50 & 1` | 10155030 | [C] |
| OPQUESTION 0x552 (`a ? b : c`) | min cost of three patterns: SBB (sbb/neg/add/and/not), SETcc (setcc + add/sub/and/lea), CMOVcc (cmovcc, mov, movzx for bytes) | cost tables at 0x10006114.. | 10046840 | [C] |
| OPINTRINSIC 0x553 | per intrinsic number (`tuple+0x48`), 251 case labels -> Cgi* expanders (section 5) | | 10151f20 | [C] |
| 0x549 | no opcode; raises the function's max outgoing-stack-alignment to >= 0x20 | | 10146070 | [C] |
| 0x56f / 0x573 | extra mov of the dst into a tmp (region flag tests, for EH/frame state regions) | region bits | 10146070 | [C structure, I names] |
| 0x574 | indirect jump through a type-size table `0x102db1fd[(sz-1)]` (type-size dependent expansion; after `LoRiscifyIndir` of memory sources) | | 10146070 | [I] |
| 0x57a (OPPOPSTATE) -> 0x581 | rewritten to opcode 0x581 (EH state op), operands dropped | | 10146070 | [C] |
| 0x580 / 0x58d | removed (tuple deleted) | | 10146070 | [C] |
| 0x58f | src operand made legal (`LoMdReplaceOperand`) | | 10146070 | [C] |

### 3.1 Multiply / divide by constant (before lowering, in Mul2Shift) [C]

`Mul2Shift` 1004dc70 runs inside `dop2_PreLowerGlobalOpts`. Walk of every instruction tuple:

- **OPMUL (0x52e) with constant src2**, `MsOpmul` 1004da60: `MsIntConsiderMul` 1004d9e0 accepts integer types with a
  constant operand (constant 0xffffffff for signed, or a power of two, or a small value). `MsGenMulShift` 10195730 then
  finds a sequence in the node table built by `MsInit` 1004daf0: the table knows constants 1, -1, 2, 3, 4, 5, 8, 9
  (node codes 0 identity, 1 neg, 8 shl 1, 0xa shl 2, 0xc shl 3, 9 / 0xb / 0xd = `lea` x*3 / x*5 / x*9 [I mapping
  of codes to instructions]). `MsEstimateCost` is the constant 2 in this build, so only sequences of cost 1
  are used: **x*2^k -> shl** (even constants: odd part must be 1, `MsEmitShift` 10195d00: k < 4 via table
  nodes, else `OPSHL` with an iconst), **x*3, x*5, x*9 -> lea** (via add of x and x<<1,2,3), **x*-1 -> neg**.
  Anything else stays OPMUL and lowers to `imul` (section 3). The tuple becomes OPASSIGN (0x510) of the emitted
  expression, which lowering then maps to mov/lea/add/shl.
- **OPDIV / OPREM / OPDIVREM (0x534..0x536) with constant divisor**, `MsIntConsiderDiv` 101a63b0 (integer type,
  constant divisor, not both constant) -> `MsIntDivide` 10158390 -> `MsIntDivideOptimization` 101583c0:
  divisors 0, +-1... are rejected; **powers of two are NOT handled here** (rejected: `(c & (c-1)) == 0` returns 0) and
  go to `LoDivBody`/`LoDivOrRemByPow2` during lowering (below). All other constants use a magic multiplier:
  signed `MsSignedDivide` 10158aa0 (magic from `MsGetSignedMagic` 10157580, 32-bit if sz<5, else
  `MsGetSignedMagic64`): `OPMULHI(x, magic)` (`MsCreateMulHi` 10158330, 0x52f), then `OPADD x` if magic is negative while the
  divisor is positive or `OPSUB x` in the opposite case, `OPSHR` by the shift, then q += (q >> (bits-1)) i.e. `OPSHR`
  by 31/63 and `OPADD` (sign correction); OPREM: `OPMUL q*c` (via `MsGenMulShift`) then `OPSUB x - q*c`.
  Unsigned `MsUnsignedDivide` 10194fe0: `MulHi`, optional `OPSUB`/`OPSHR`/`OPADD` (the "add-and-shift" form
  when the magic needs 33 bits), final `OPSHR`; REM as above. For OPDIVREM (0x536) with such a constant the
  node is split into OPDIV + `OPMUL`/`OPSUB` (Mul2Shift tail) [C].
- Resulting machine code: OPMULHI -> `mul`/`imul` 1-operand (section 3), OPSHR -> `sar`/`shr`, add/sub as usual.
- **Division by +-1 and powers of two in lowering**, `LoDivBody` 1014db90 -> `LoDivOrRemByPow2` 1014d5f0 (only when
  `tls+0xdd08 != 0 || tls+0x1073c != 2`, i.e. not size-optimised /O1 style; signed dividends): |c|==1: DIV -> mov (neg if
  c = -1 [I]), REM -> mov 0; |c| = 2^k: signed DIV x/2^k = `cdq` (sign mask into rdx) / (sz1: `cbw`+temp) ; `and rdx, 2^k-1`
  (for k=1: `sub x, sign` form) ; `add x, rdx` ; `sar x, k`; negative divisor adds `neg`. REM: `and`, `xor`/`sub` with the sign mask
  (k=1: `and 1; xor sign; sub sign`). `sz<5` managed variant uses `test`/`js` over `sub; or; add`. Unsigned power-of-two
  divisors arrive here too only if the front end left OPDIV; `OptFoldShifts`/`Opeq` normally turn them into shifts earlier [I].
- **Non-constant divisors**: `LoDivBody`: signed -> `idiv` with `cdq`(sz4)/`cwd`(sz2)/`cbw`(sz1)/`cqo`(sz8, same opcode with REX.W) into rdx; unsigned -> `LDZERO` (xor rdx,rdx) + `div`. Quotient in rax, remainder in rdx (`LoRem` takes rdx). Float: `divsd` / `divss`.

### 3.2 Compare + branch fusion [C]

`LoBranch` 10044ee0: the branch's condition source is a CMP tuple; if the compare is not directly before the branch,
`LoMakeCmpAdjacent` 10044f60 moves it adjacent and copies constant/pointer operands that would otherwise be
shared into temporaries. The branch becomes `_jcc` (0xff) carrying the cc nibble; the flags register symbol (`tls+0x113f4 + 0x89e4`)
links CMP dst to the jcc src. An unsigned (K2) compare operand type runs the cc through `TupCCUnsigned`
(LT->B, GT->A, LE->BE, GE->AE). `PpGenBitTest` / `PpExtraCompare` / `CgiXmmCmpPeep` later (post-lower peeps) can fold
`and + cmp` into `test` / `bt` and remove redundant compares [I, names only]. Float compares: `LoCmp` picks `ucomis*`
for EQ/NE, `comis*` otherwise, and for the precise-FP flag adds a parity (`_jcc` P) guard for NaN
(`LoCorrectRelativeCCForNanCompare`).

`QuestionLower` 10046840 (OPQUESTION `cond ? a : b`): same compare adjacency (`LoMakeCmpAdjacent`), then evaluates
the three patterns of the table at 0x100060c4 in cost mode (arg 0) and emits the cheapest (arg 1), cost limit 500:
1. `QuesTrySBBPattern` 10045180 [C]: integer or unsigned-ish with both arms constants whose difference/shape is
   0/-1, 0/1, c/c+1 ... (codes 0xa..0x12): `LDCARRY` (0x10a, `sbb r,r`) after the compare, then fix-ups from the
   table at 0x10012710: neg (code 0xc / 0x10), add k (0xe, 0x10), and k (0xf, 0x11), not (0x11), inc/dec (0xb, 0xd) [C table, I per code].
2. `QuesTrySetCCPattern` 10045940 [C]: both arms constants: `setcc` (table `MdCCToSetccInstr` 0x10012640: seto..setg indexed by x86 cc) into the low byte, then (zero-extend by `mov 0` first when dest is wider) `sub/add/and` with the constants
   (codes 1..7), or `lea [base + setcc*scale + c]` for arm difference 1/2/4/8 (code 8) [C]; arm pairs 0/1/2/3 table at 0x100126e4 gives the direct form.
3. `QuesTryCMovPattern` 100468b0 [C]: `cmovcc` (table `MdCCToCMovccInstr` 0x10012688: cmovo..cmovg) after `mov` of both arms to temporaries;
   byte-sized: `movzx` both arms first. Float conditions are NaN-corrected.

## 4. OPCONVERT (0x514) in `LoConvert` 101547d0 [C]

Dst type kind D, src type kind S. Constant sources are folded by `const_cvt`. Otherwise:
- D integer, S integer: src unsigned (K2): src sz1 `movzx`, sz4 `movzxd`, sz2 `_movzxw`; src signed: sz1 `movsx`, sz4
  `movsxd`, sz2 `_movsxw` (0x15d). Narrowing and same-size conversions emit no convert (plain assign / sub-register) [I].
- D integer, S float: `cvttsd2si` (src double) / `cvttss2si` (src float); dst smaller than int is widened through an int32
  temp; unsigned 64-bit dst: compare with 2^63 constant, `subsd/subss` of 2^63, `cvtt..` and re-add (`_jcc` ordered, `add`).
- D float, S integer: `cvtsi2sd` (dst double) / `cvtsi2ss` (dst float); src unsigned 32-bit: `movzxd` to 64-bit
  then cvtsi2; src unsigned 64-bit: `test src,src; js` fix-up adding 2^64 (`addsd/addss` of a float constant).
- D float, S float: `cvtss2sd` (src smaller) or `cvtsd2ss` (src larger).
- vector kinds 0xc..0xe <-> vector: `movaps` (or `vmovaps` with AVX).

## 5. Intrinsics (`CgiLowerIntrin` 10151f20, switch on `tuple+0x48`) [C]

Intrinsic number -> expander: 0xe6 CgiSqrt (sqrtsd/sqrtss, 0x296 + (sz != 8)), 0x32f CgiAbs (`mov; sar/xor; sub`
pattern), 0xed CgiMul / 0x331 CgiMulH (`mul`/`imul` high), 0x5f4 / 0x612 CgiUMul128 (`mul`), 0x5f2 / 0x5f3
CgiShift{Left,Right}DoublePrecision (shld/shrd), 0x344 CgiMovs (`rep movs`), 0x347..0x349 CgiExpandBswap (`bswap` or
mov + `ror` for 16-bit), 0x7a2..0x7a5 CgiCRC32 (`crc32`), 0x744 CgiLZPopCnt (lzcnt/popcnt), 0x33f CgiReadTSC
(`rdtsc; shl; or`), 0x5ee CgiCpuID, 0x324/0x325/0x327 CgiMakeFence (`sfence`, `lfence`, `mfence`, `pause`),
0xb6b..0xb76 CgiLock{CmpXchg,Add,Xchg}/CgiStoreRel (lock-prefixed cmpxchg/xadd/xchg, `xrelease mov`), 0xd8 CgiAlloca
(`lea` rsp adjust), 0xdc / 0xdd CgiVaArg / CgiVaStart, 0xdb CgiSetjmp, 0xc3 / 0xc4 CgiChangeToCall (library-call
intrinsics lowered to a call), 0x34d / 0x34e CgiStringCompare / CgiStringCat, 0xb56..0xb65 CgiBinaryInstr (table
driven binary SIMD/BMI instruction), 0xb58 / 0xb59 CgiMULX, 0x929 / 0x92a CgiBEXTR, 0x5ed BitTest*
(`bt`, `btc`, `btr`, `bts` + `setb`), 0x6c0..0x6c3 Read/WriteDR/Eflags, 0x3fd..0x404 Read/WriteGS, 0xbb6
CgiOverflowCheck. The full number -> helper table is in lower_inverse.json under `_intrinsics`.

## 6. Not resolved

- Exact opcode of the final multiply-node expansions in `MsEmitCode` (jump table 0x10195cc8; node codes
  mapped to shl/lea by arithmetic only).
- Names of generic opcodes 0x53e (flag producer), 0x56d..0x582, 0x56f / 0x571 / 0x573 / 0x574 and 0x58f: the
  17.00 numbering inserts opcodes that 14.00 lacks; roles inferred from code only.
- `LoMdLegalizeSimpleInstr`/`NotSimpleInstr` (x64 two-address rewriting, memory-operand limits) and
  `LoFinalLower` (post-RA: xor reg,reg, push/pop, `Lopt*` LEA rewrite `LoptRewriteAddAsLEA` 100e82f0): only listed,
  not decoded. Address-mode folding (`PpAddrFold`, `LoptFoldToEa`, ADD -> `lea`) happens after lowering and is not
  in this table.
- Per-intrinsic machine opcodes inside the ~70 `Cgi*` helpers (only a sample decoded).
- `SmdWidenImmediate` exact thresholds (imm8 sign-extension windows) and the exact `MsIntConsiderMul` constant set.
- The decompile of `MsUnsignedDivide`/`LoSpecialDivRem` shows mangled 64-bit arithmetic; the structure above is
  read from the operator constants (0x52c/0x52d/0x52e/0x52f/0x537) it creates, not from the conditions.
