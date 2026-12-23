# Status and next steps

State of 2026-12-23, evening. This is the living checkpoint: keep it current, and write down every result with its number and its file.
The complete log up to this day is `docs/history/rc_checkpoint.md` (old paths, see `docs/history/README.md`).

**The work is paused on the owner's order. Start no new work until the owner says go on.** Then follow "Next steps" from the top.
Nothing is running, and no reminder or schedule is active (`docs/REMINDERS.md` has the texts to create them again).

## Numbers

| Measure | Result | File |
|---|---|---|
| First text, no search, 8,000 random functions of 24-900 B, seed 31 | 67.8 % exact (5,421) | `runs/low/first7b.json` |
| the same by size: < 32 B, 32-60, 60-120, 120-300, 300-900 | 91.3, 91.4, 82.7, 40.4, 9.0 % | |
| Whole reader with search, 12 s per function, samples g41a-e | 87.6 % of functions (+-2.4), 47.1 % of code bytes (+-3.6) | `runs/rcbench_g41*_nr5.jsonl` |
| Older reader v14f, same samples | 67.4 % and 32.2 % | `runs/rcbench_g41*_v14f*.jsonl` |
| Older reader v14f, holdout h97a-e | 67.2 % and 27.3 % | |
| Random misses of the first text, 120-900 B, whole reader | 103 of 240 exact | `runs/low/far1.jsonl`, `far2.jsonl` |
| Functions of 900 B and more | three exact: 0x142889ff0 (985 B), 0x14026b220 (1,363 B), 0x140e6a160 (1,521 B) | |
| Functions with exception tables, first text | 257 of 400; cleanup and catch pieces 223 of 300 | |
| Other projects with the same compiler (11 projects), first text | 47.9 % of 3,504 functions with debug records | `runs/low/ext_f2.json` |
| the same before the last merge | 44.8 % with debug records, 42.6 % without | `runs/low/ext_f1.json`, `ext_f1_norec.json` |

First text over the day of 2026-12-23: 54.4, 57.8, 60.1, 64.0, 65.3, 67.1, 67.7 (`first7`), 67.8 % (`first7b`: the code as it is here).

Float functions with arithmetic are far behind: at 300-900 B 1 % exact in the first text, against 11 % for functions without float. That is what `agents/flt` is for.
The last merge let the whole reader solve 7 of 47 functions whose missing form was an exit or a loop, 5 of 47 with a call form, 3 of 28 with a type form (0, 0 and 1 before).

Not measured: the whole reader since run `nr5` (about 15:30 on 2026-12-23). Everything merged later is missing in the 87.6 / 47.1 figure.

Where the lost share lies (run nr5): 120-300 B 4.1 points of all functions and 5 of the bytes, 300-900 B 5.3 and 18, 900 B and more 2.4 and about 26.

What limits it: of 100 functions the search had missed only one could be written with the source forms the reader knew then (`scripts/vocab.py`).
Most misses need several small missing forms at the same time. More search time does not help, more forms do.

## Two pieces of work that are finished in a copy but not merged

Both lie in `agents/` as complete working copies: `base/` is the reader they started from, `rc/` the changed one, `run/` their scripts, `notes.md`
their findings (also in `docs/compiler/rc_passes.md`, sections 53 and 54).

**`agents/flt`, float code.** Changes `rcbench.py`, `rcdec.py`, `rclow.py`, new `rcpoint.py`; data `data/flt_*.json` (`flt_mods.json` and `flt_datasym.json`
are rebuilt with `run/modflags.py` and `run/datasym.py`). Tested on 477 float functions nobody had looked at: 176 -> 191 exact in the first text, one lost
(0x141249b50, axis `vec`). When it was stopped the agent was testing which kind of vector operator to take first (`run/veckind.py`).
Contents: float mode per source file from the game's build records (`RC_FPMODE`), literal or variable from the public symbols (`flit`), order of
float compares (`fcmp`), float results (`fret`, `fcall`), `v -= K` (`fsub`), frame objects (`fobj`), struct members in front of a branch (`fld`), vector class
operators (axis `vec`), cut at a cmov (axis `split`), axis `xleft`, `fabs`.

**`agents/agg`, struct and block copies.** Changes `rcalt.py`, `rclow.py`, `rcmem.py`, `rcread.py`, new `rcagg.py`. Stopped before its final report: no test on
fresh functions, state of the last edits not checked.

## Next steps

1. Merge flt, then agg, one after the other:
   `python rc/rccopy.py apply flt` (three-way merge; with conflicts nothing is written, the marked files lie in `agents/flt/merge`), resolve them,
   `python rc/rccopy.py take flt`, then `python scripts/dupes.py` (two methods, or a method and an attribute, of one name in `Lift`) and `python scripts/names.py`, then
   `scripts/optcmp.py` on its example functions. `apply` for agg only after flt is taken.
   Tried on 2026-12-23 without taking anything over: flt gives 2 conflicts (`rcbench.py`: `fpset` around the known flags, against the new function `guess_sets`;
   `rclow.py`: two lists of axes at the same place, keep both), agg gives 5 (`rclow.py` 3, `rcread.py` 2). All but one are additions at the same place: keep both. The
   exception: agg's axis `rv` and the shared axis `slot` (`L.udtax`) both decide whether the pointer handed back is an object returned by value: keep one of them.
   Other overlaps: `self.held` and `livein` clashed at the last merge; flt `fcmp` against `unordered`; flt `flit` in `Lift.fload`; agg's struct copy
   against `slot` (rc_passes 48.3: a struct copy into an unaliased place writes its last two parts in the other order).
2. `python scripts/first.py 8000 31 first8`, then `python scripts/cmpf.py first7b first8`, losses with `scripts/whichopt.py`.
   Options of the last merge were never measured one by one: `python scripts/opttest.py 4000 77 cmov1,cshare,mixw,cmp8,bsign,twob,ret1,again,two`.
   Known worse first texts: `cmov1` 0x140e09360 (13 -> 26 rows); `mixw` 0x1418e4110, 0x141fc6440; `cshare` 0x1400c1310 (in 0x142034640 and 0x142033f20 only
   the register order moves, the structure is nearer); `slot` 0x14285f730, 0x141f18300; `two` 0x141cf5830, 0x14124e410.
   The last merge won 129 functions of the other projects and lost these 20, whose lost row comes from a rule that fires too often or from another process order:
   angelscript:0x14000d7f0, assimp:0x1400c98f0, box2d:0x14000dfa0, box2d:0x140018b10, box2d:0x140019a80, box2d:0x14001c4d0, box2d:0x14001d1b0,
   box2d:0x140022750, bullet:0x1400297f0, irrlicht:0x14002b110, newton:0x1400c9450, ogre:0x1400373d0, recast:0x14000e8d0, squirrel:0x140002630,
   squirrel:0x14000ef80, squirrel:0x140010360, squirrel:0x1400111b0, squirrel:0x140011390, squirrel:0x140011740, squirrel:0x1400125c0.
3. Whole reader on the 137 misses: `python scripts/oneall.py runs/low/far3.lst.json far3 12 2 > runs/low/far3.log 2>&1`. Then the vocabulary test again on
   the functions of `voc1` (`ifN` = an `if` under /fp:fast).
4. Benchmark: `python rc/rcread.py bench g41a g41b g41c g41d g41e tag=nr6 procs=2 secs=12 tops=2`, compare with nr5 (`scripts/cmpb.py nr5 nr6 g41a ..`),
   then v42c, v42d, v42e (counts only). The holdout h97a-e once, for the finished version.
5. Then the open list below, in the order of what the benchmark says costs most. Every item inverts a routine or a form many functions share.

## Open list

Refusals and structure
- Refusals left: carry of an addition 3, high product 3, type class 1 size 0 2, `prefetcht1` 2, single ones; "no such piece in the object" 8; a plain move
  between the two parity jumps (0x1428b3560, 0x1423822a0).
- Large functions: zero stored as an immediate against a register, cmov, vectors through the frame, a frame struct copied from memory (0x1416918b0),
  `MdmSetFramePointerRegs` 100929c0 (28 of 8,000 functions).
- A second judge for the search: lift our own compiled code with the same lifter and compare the lifted forms (try it on 10 functions first); changes at
  separate places tested in one text.
- Rules that overlap, keep one of each: `keep`/`rpast`, `meets`/`still`, `wide` of rckeep/`truth` of rcvar/`wide` of rclow, `van`/rcsub, `field`/`carry`/`rep`,
  `iv`/`indvar`/`idx`, `szo`/`squeezed`, `uword`+`word`/the 2-byte rule in `simp`, `ret1`/`retbyte`, `two`/`again`.

Families
- Exception functions: object that outlives a temporary (205 functions), member of a frame object under construction (about 90), form body, object without a
  name; run `scripts/ehrun.py` on 400 functions once (reference 257 of 400, pieces 223 of 300).
- Loops: `pred` as an axis, store behind the loop, zero arm of two conditional values, "stretch over 20 bytes = separate statements" (0x140743a00); loops
  with a state change kept out of `rcloop.counted` / `rcread.pretest`; do-while with a guard (0x1401a1d50, 0x1402bdd50, 0x142767b00).
- External projects: the nine traced forms, placement new with an empty delete, 13 wrong and 14 missing entries of `data/variadic.json`, parity compares again.
- The function itself variadic (0x1426d98d0, 0x14211adc0); the 15 initializers with a `{function, 0}` pair (0x142b18f20 ..); atomic exchange (register of the
  16-bit count update, lock release); `rknown` for the family 0x1404f9190.
- Struct passed on by value (`ItfArgIsStructurePassedByValue`, 0x1403a6d40); `t = A ? E : 0; if (t)` (0x141d70df0, 0x1400ebb00); pairs of member function
  pointers (0x140b8cb90, 0x140ef19b0); dead struct read (0x142502540, 0x141b2c360).
- From the last merge: result variable of one byte with cmov (0x141b355a0); `mov ecx,1; movzx eax,cl` of an expanded bool helper (0x141720750); 2-byte frame cell
  = two 1-byte fields (0x140a93040, 0x140ebc080); copies of a parameter an expanded helper takes by value (0x1408c9cb0, 0x1424d4880); a kept condition
  `b = false; if (..) b = true; if (b)` (0x14111dea0, 0x1408b0690, 0x14127da30, 0x141c601d0, 0x141c68f80); expanded search loops with a result variable
  each (0x140d1f820 and three more); 0x140cb6ee0 needs three changes together; `sete al; test al,al` (0x14068f550, 0x1413a47c0, 0x142768000).

Not verified in the compiler's code
- Options `bsign`, `cmov1`, `mixw`, `cmp8`, part of `again`, alternatives `comma`, `held`; of the audit table (rc_passes 43) `exw exm exn inc swaps tags gs` and
  `wide` of rckeep.
- The 15-tuple preference window of the register allocator: `regalloc_sched.md` R1 and rc_passes 6.1 contradict each other.

Tools
- Stage A printer: a conditional expression's temporary read once as `C ? A : B` (111 of 417 lists contain one), member of a frame object through a flagged
  address sum, struct copy through a temporary; then the 417 test functions again.
- The lifter's result depends in a few functions on what the same process lifted before (0x1426a89e0, 0x14067cda0, 0x142611f30, 0x1426a6770, 0x14071b380, 0x140099c60, 0x140851b70: a cache that is filled in another
  order?). Cause not looked for.
- `rcfix.truth` gives no list for 36 of the 137 misses although a known source exists; the cause was not looked for.
- Which of the compiler's decisions near misses need (`rcforce.py`, 106 functions): `LgoCanDeleteTup` about 9, `CleanSsaProveDef1Eq*` about 7, `OptTryNeg` 4,
  `LoMdGetOpeqPairs` 3, `CmpLeafs`/`SymCmpSym` 3 to 4, `NColDetermineCovered` 3, `ItfArgIsStructurePassedByValue` 2, others 2.

Compiler routines nobody has read yet
- Flow: `FgCompareMerge` 100b4910, `FgRemoveRedundantJcc` 101c2520, `FgFixJccToJcc` 100b4240, `FgAdjustJumpToExitGoto` 100b3fc0, `FgTryEpilogMerge` 101c27c0,
  `FgCoalesceLabels`, `LgFixupTails`, `LgMakeLandingPad`, `LgMakeSinkPad`.
- Inliner: `ExamineInlinee`, `UseCallDst`, `CleanupInlinee`, `SubstituteReturnExpr`, `MoveBlkends`, `SubstituteActualAddresses`, `CreateOpInlineArg`, `MergeSymTab`,
  `ComputeAddressTaken`, `InlCallGraphDecision` 1010af70, `FgConvertTailRecursionToLoop` 10189530.
- Frame: `ComputeLocalLiveness` 100d4540 (begun), `ComputeLiveOnDef` 100d3980.
- Others: `PpEliminateMoves`, `GoptConvertConstant` 10192ca0, `AddrModes` 10062620, `NColMdAddToPreferences` 10069010, `CgiMemcmpLoop` 1014f900,
  `RdrConstMemcmpIntrinsic` 101a9ad0.

## Leftover functions, to rank what to read next (not to be solved one by one)

- Misses of g41d with the rows that differ: 0x140e8bda0 2, 0x14268ce10 2, 0x1400e1500 3, 0x1428b8290 3, 0x141ab6e80 5, 0x1409a3590 8, 0x141b6b030 8, 0x141bd8be0 9,
  0x141fc6eb0 9, 0x140fd25a0 12, 0x142625850 17, 0x142938200 18, 0x1417ea560 31.
- Misses of g41e: 0x141417380 1, 0x1401ccd50 3, 0x140258150 3, 0x14168e930 3, 0x141d82560 3, 0x14226d840 3, 0x1407fbd50 4, 0x141c0fcc0 4, 0x140fba2f0 5, 0x141a6e960 5 ..
- Large near misses: 0x141b2c360 3, 0x1424cca70 3, 0x141abde70 4, 0x140f1f460 5, 0x140b89530 5, 0x141b11d20 6, 0x1418986f0 12, 0x140217df0 17, 0x1428901d0 24.
- Families of near misses: place of `mov r,r` (0x1425f0ad0 ..), swapped index registers (0x1401c6f90 ..), "no such piece in the object" (0x14297e260 ..), 753 B x 13
  (0x14010af40 ..), 871 B x 12 (0x1408d1780 ..), 648 B x 13 (0x140942b60 ..), 194 B (0x140055b10 ..), and 366 B, 102 B, 82 B families that differ only in registers.
