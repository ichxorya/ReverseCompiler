# Float code (scalar SSE): notes of agent "flt" (2026-12-23)

Routines are given with their address in c2.dll 17.00.61030 (x86_amd64). "Read" = the routine was read; "probe" = a compiled test shows it.

## F1. The fp mode of a function is a fact of its object file (option: environment RC_FPMODE, 0 = old guess)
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

## F2. Literal or variable is settled by the public symbols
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

## F3. Order and relation of a float compare (option `fcmp`, default, "0" = off)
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

## F4. A float result nobody reads inside (option `fret`, default)
A value made in xmm0 for the exits alone is the result: optimized code computes nothing in vain. The old test (`leftover`) looked at rax only and made
such functions void. 1,500 functions: 4 texts change, exact 4 with / 0 without. Not verified in the code (an argument, not a routine).
Option `fcall` (default): every exit hands on the result of a call, and the lifted code of all called functions (up to 2,000 bytes) makes theirs in
xmm0: float here too, unless (both conditions were missing at first, see "Fresh samples") rax is set by a statement of this function that only the
return reads (`comiss xmm0,x; seta al`, `mov rax,rbx`: the result is there), or xmm0 is undefined on one of the ways.
1,500 functions, corrected: 29 texts change, rows differ in 4 (2 families), exact 4 with / 0 without, more rows 0. Not verified in the code.

## F5. `v -= K` under /fp:fast (option `fsub`, default)
Read: Opeq 1004dde0 -> opeq_tuple 1004de80, called in dop2_PreLowerGlobalOpts 1004ef00 behind the last OptFuncExpr. An assignment whose target is a
register candidate and whose value holds the same variable as an operand becomes the two-address form `v = v op rest`; a difference counts as the sum
with `0 - K` (nop_const 1004cef0 folds the literal to -K); opeq_optimize 1004cfb0 turns `v += (0 - a)` back for variables; deep_opeq 1004e1d0 turns
`v + a + b` into `v += (a + b)` for integers only (floats need FPMOperationIsAllowed(1), false in both modes: probe oq2.cpp).
So fast: `v -= K` is `addss v,[-K]` with ONE variable on both sides (probe oq3.cpp; also `v = c ? v - K : v` and double); a `subss v,[K]` proves two
variables: `X = v` in front, `X = X - K` is wrong, `X = v - K` right. The writer: `v = v - K` in a block with one way in that ends in a branch and
one way out becomes a new variable X with a copy in front of the branch and the difference into X; all readers reached are renamed. Left alone
where a reader would see both.
1,000 random functions: 2 texts change (15 against 19 rows, 142 against 136); list: 0x140493df0 3 -> 0 rows, 0x1400fa240 6 -> 2.

## F6. The type of a frame object that only float code touches (option `fobj`, default)
A frame object of 4 / 8 bytes whose accesses are all float ones is declared f4 / f8 (it was s4 read through a cast). Probe fo1.cpp: an f4 local whose
address is passed gets a constant through xmm (`movss xmm,[lit]; movss [x],xmm`), an s4 local through `mov dword ptr [x],imm`; other xmm numbers.
The routine is not named: not verified in the code. 1,000 random functions: 20 texts change, exact 4 with and without, more rows 1 (68 against 65).

## F7. A float value that stays in front of a branch: member of a local struct (option `fld`, default; "all" also inside one block)
Read: GoptSingleUseCopyProp 1010c770 with GoptSingleUseCpropUse 1010d710, GoptSingleUseCpropDef 101a7ba0, GoptSingleUseCopyPropLegal 1009b880
(ItfMovableInRange). A variable with one definition and one use is put into the use, also across blocks, when its value can be moved there; definitions
and uses are counted at the BASE symbol (symbol + 0xc), so two members of one struct are never single, a struct with one member is (probe sk1.cpp:
`f4 x = a[0] + k; f4 y = ..` are computed in the later blocks, `V2 q; q.x = ..; q.y = ..` stay in front).
The writer: a float variable with one definition and one reader in another block that could have been moved (`stays_put`: no variable of the value set
again, no store that can hit its memory, no effect on the way, not into a loop) was a member; the values computed next to each other become one struct.
1,000 random functions: 45 texts change, exact 2 with / 1 without (0x1404c7810 0 against 7 rows), no more rows anywhere, same 44: scalars and
members give the same bytes most times. List: 0x140107000 8 -> 0 rows (with fobj).

## F8. Operators of point and vector classes (axis `vec`, module `rcpoint.py`): the strongest form of this theme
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

## F9. A value on both sides of a conditional move (axis `split`: "" as cut, "1" in front, "2" in the reader)
SsaSearchCmovs turns a small branch into cmovcc, what stood in front of it and behind it is one machine block then, and the scheduler mixes both. The lifter
cuts the block at the cmov, so `len = sqrtf(x * x + y * y + z * z)` in front of `p = local ? &buf : ptr` came out as three products in front and the sum
behind, and F7 even made a struct of them (wrong: only a cmov between, now left out there). "1" puts the statement in front of the branch when it has several
readers, "2" puts a value with one reader behind the branch into that reader. Known true list: 0x1408f54c0 needs "1" (vocabulary 36 -> 29 lines).
Frequency: 16 of 100 random float functions with a cmov (246 of 1,500 have one), 12 of the 16 are copies of two templates (871 and 648 bytes: 0x1408f54c0,
0x140942b60). No function exact by it alone; rows of the first text mostly rise (60 -> 69, 42 -> 46), because the other differences of those two
templates (bit field `count : 31, flag : 1`, one variable for the re-read count) are still there. Not verified in the code beyond the lifter's own rule.

## F10. Floats left in argument registers of a call (axis `xleft`: "", "1", "0")
A virtual call without a known prototype: a float in xmm0..3 counts as an argument unless something reads it (`rcdec._call_args`). xmm0 is never the first
argument of `p->f()` (default, "0" = off): the object is in rcx. "1": a float another instruction in front of the call reads is no argument.
0x140df36e0: 11 rows, with "1" and vec=3 exact. 160 vector functions: 4 texts depend on it; 0x14210cad0 is exact only with the float as an argument,
so it stays an axis.

## F11. fabs in a precise file, and the mask of fabs loaded in front of a loop (option `fabs`, default, "0" = off)
Read: MscQuestionToAbs 1018ed30: a question (0x552) on `<`, `<=`, `>`, `>=` (not `==`, `!=`) against zero, one arm the negation (0x516) of the value compared, the
other the value itself, all three the same leaf: becomes the abs intrinsic of the type. Probes fa1.cpp, fa2.cpp, both modes: under /fp:precise fabsf(x), fabs(x), abs(x)
and (f4)fabs((f8)x) all give `cvtss2sd; andpd; cvtpd2ps`, only `x < 0.0f ? -x : x` of a variable gives `andps xmm,[7fffffff..]`; `if (x < 0) x = -x`, `x * -1.0f`
and the ?: on a memory place read again stay branches. Under /fp:fast all forms give andps. So in a precise file the mask on a float is written as the ?:.
Second part (an old fault of the reader that the true flags bring out): the mask loaded by `movss xmm6,[mask]` in front of a loop has no reader once its andps is
written as fabs, and `unread` took it for a volatile read (`DAT_142c48f30;`): left out now.
1,500 random float functions: 13 texts change, 11 forms, exact 2 with / 0 without (0x140d1bd20 11 -> 0, 0x1400c4eb0 9 -> 0), fewer rows 10, more 1 (0x141bee970 107
against 63: the false volatile read kept the compiler, and the reader, from putting the three fabs into one expression). 0x142397920 4 -> 0.

## Fresh samples: the reader as it was copied (flt/base) against the reader now (`run/fresh.py`, each with its own flags)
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

## Forms seen, not written yet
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

## Tried without success
- `fld=all` (members also for values whose reader is in the same block): no change on 48 vector functions.
- `split=2` as default: rows 42 -> 53 in the 648 byte template although the text is nearer to the true one, 40 -> 56 in 0x1423fad70; 60 -> 55 in the other one.
- clamp and min / max written in five ways (?:, if, two ifs, references): one code for all but the references (lea / cmov / movss [rax]).

## Routines read
- GrgAvoidFpConstantLoads 1016ad10: a move (0x159) of a float or vector constant to something that is not a register becomes an integer move of the
  bit pattern (`mov dword [m], 3f800000h`); a register destination only under a thread flag.
- CmdIdentifyImmedCandidates 10067bc0: integer constants and addresses may become register candidates; of float / vector constants only an all-zero one is
  put into a temporary (0x510), other float literals are passed over: that is why a literal has no register over several uses.
- NColMdCanReplaceCandWithMem 100cb900: a use may take the memory operand only if the symbol stands once among the sources; when it is the destination
  too it must be the first source of a commutative opcode and not float, double or a vector up to 16 bytes: the left operand of a float sum or product
  keeps its register.
- NColMdNoFoldBenefit 100cb140: partly read.
