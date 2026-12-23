# agg: aggregates and vectors (2026-12-23), notes written as I go

Files changed in this copy: `rc/rclow.py`, `rc/rcread.py`, `rc/rcmem.py`, `rc/rcalt.py`, new `rc/rcagg.py`. Probes `probe/a1.cpp .. a7.cpp`.
Own scripts in `run/`: aggcen, aggruns, agghid (censuses), aggone / aggdist / aggread / aggvar / aggopt / aggrv / aggmm (tests), ttry (edits of the TRUE source).
"read" = the routine was read in local/c2decomp; everything else says how it is known.

## A. An object on the frame whose address lives on in a register (option `fvol`, "0" = old)
`c ? f() : T(1)` of a class type: one arm leaves the address of the callee's result, the other the address of an own temporary;
behind the join the object is read through the register. `Lift.framevol` (a store into the frame nobody reads = a volatile local) took the
first store of the temporary (`raw = 0`) for a volatile cell, which hid the object from the test at the end of `__init__` ("an address that lives on
in a variable: an object after all"), and `dead` dropped the second store (`code = 1`). Now a cell whose address is taken anywhere is left alone,
the restart makes it an object and every store into it stays. No decision of c2: a defect of the lifter.
Probe: the true source of 0x1414447f0 (EntryResult(1): union { u8 raw; u4 code; }). 1 -> 0 rows, same for 0x1413a9530, 0x1413d3410, 0x1414440f0, 0x141444770.
So the "constructed flag" of this family is no flag: it is the value 1 of a 4-byte member of an 8-byte result object that was set to 0 first.
Measured on the 39 functions with that pattern (agg_flag1.json): 18 texts change, exact 5 with, 0 without; fewer rows 7, more 0.

## B. A class value read for nothing (option `volk`, "0" = off), default
`*f(a);` with a volatile class, or a by-value argument nobody uses, leaves one dead load. RdrAddVolatileAssignment 101a9110 (read) gives the unused
value a temporary: a struct (type class 6 / 7) becomes tuple 0x527, a number tuple 0x511. In the allocator the class temporary has the lower number
and is served first, so it gets rax; for a number the address is served first and the value finds rax not free long enough (rcx).
Condition: dead load of 4 or 8 bytes, no index, base register rax, result register rax -> `*(volatile B8*)X;` / `*(volatile B4*)X;`.
Any other base register: both forms give rax, nothing is decided, the number stays (probes a5.cpp, a6.cpp).
Census of 8,000 functions: 31 dead 8-byte loads (12 missed), 100 dead 4-byte loads (1 missed); the rule applies to three missed ones:
0x142502540 7 -> 6 rows (whole reader: exact), 0x1403919b0 3 -> 2, 0x141cb1ed0 38 -> 37.

## C. An object returned by value (option / axis `rv`: "" = by the evidence below, "0" never, "1" also for a0 without a record)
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

## D. 16-byte copies: members or intrinsics (option / axis `mm`: "" by the registers, store, both, load, copy, 0)
`*(__m128*)a = *(__m128*)b` against `_mm_store_ps(a, _mm_load_ps(b))`: the same two instructions, but each intrinsic leaves a place-holder tuple behind.
NColDeterminePhysregAvail 10069570 (read): a caller-saved xmm register is handed out at once only when it was free for 3 tuples (integer registers: 1).
Between two plain copies it was free for 2, so neighbouring copies take xmm0 and xmm1 in turn; between two intrinsic copies it was free for 4, so every one takes
xmm0 (allocator record of probe a2.cpp; only when load AND store are intrinsics).
Default: neighbouring copies (at most 3 instructions apart) that all go through one register -> intrinsics. Otherwise the axis.
Measured on 165 functions with 16-byte accesses (agg_mm.json), the form forced for all of them: exact plain 17, stores by intrinsics 18, loads 17, both 11, copies 11;
fewer / more rows than plain: stores 31 / 14, loads 26 / 28, both 41 / 44, copies 7 / 14. So no form is right in general: an axis.
Newly exact by one of them: 0x141ef16f0, 0x141768ee0. The default: 0x140488200 9 -> 2 rows, with one exchange of statements 0.

## E. A struct copy cut into copies of its members (alternative, kind `whole`, "fields ..", "fields f4 ..")
LoMBAssign 10045f80 (read) keeps a struct copy as ONE tuple (0x525) up to Lower and cuts it there: 1, 2, 4, 8 bytes = one plain move (LoTrulySmallMB 10046470);
16 bytes with both sides 16-aligned = one xmm move stored with movdqa (LoIsXmmMbMove 100464e0, only its first 120 lines read); otherwise the block-move
intrinsic through CgiMemcpy 10152e80 or, for size, rep movs. CgiMemcpy (read) asks CgiBestBlockIntrinExpansionMethod 101533f0 (read) for one of 7 methods
(0 unrolled moves, 1 unrolled xmm, 2 / 3 rep movs, 4 call of memcpy, 5 / 6 loops).
So the code of the copy itself is the same; members copied one by one differ in what the optimizer knows: a member read again behind the copy needs no load,
and the addresses are values of their own. The reader only had the way from members to the struct. An address that is more than a variable and an
offset gets a pointer first (`p = &a[n]; q->x = p->x; ..`): without that the list gets longer, not shorter (0x142329870 14 lines against 6).

## F. 4-byte copies from place to place as floats (alternative, kind `copyf`)
A float that only goes from memory to memory moves through an integer register (probe a1.cpp: direct copies, copy constructor, operator=), so the bytes do not
say it. Runs of neighbouring copies, or all of them. The routine that turns the float move into an integer move was not found ("not verified in the code").

## G. A local object built member by member and copied whole (alternative, kind `built`; "built", "built early", "built first")
`Capture c(a, b, &r); .. p->capture = c;` or `*p = T(x, y);`: the values are set into the members of a local struct, the struct is copied at the place of the last
store. The members end up in registers (each member is a variable of its own), what differs is where the values are set: "early" = in front of the call
before, "first" = as far up as their values allow, over statements and whole blocks (the null test behind an allocation).
Probe a3.cpp: with a call between building and copying, the whole copy stores in order, separate stores are reordered by the scheduler.
0x140242040 (std::function from a lambda with three captures): the list becomes the true one, the whole reader reaches 0 rows (5 before).

## H. A value that stays in its variable although it is used once (alternatives, kinds `early`, `thru`, `object`)
`m.transformPosition(v, v); .. *p = v;`: GoptSingleUseCopyProp 1010c770 moves a value to its only use, across other statements too. Its candidates are collected by
GoptSingleUseCopyPropRebuildCandidateList 1009b790 (read): assignments (tuple 0x510) whose target is a symbol operand of kind 2. A variable that is set
through its address (an out parameter or `this` of an inlined function) is no candidate; that its operand has another kind there is by probe, not read.
`keep` does this for numbers (`v = v ? v : v`), for floats and vectors nothing did. Tested on 0x141e913f0: a new variable, a small struct, the value written back
into its operand: all taken back, same list; `(&v)[0] = E;` or a pointer: list right but for the order of two lines, 51 -> 27 rows.
"value first": the stored value is computed further up into such a variable; "back into v": into the variable it was computed from; "v set through its address".

## I. Changes to existing alternatives
- `rcalt.values` did not see `if (c) return X;` on one line, so a function with that short form and one plain return got no `result` alternative at all.
- new `result in vN`: the variable of the last return takes the values of the other ways out too. 0x140226a40 3 -> 0 rows, with if / else instead of jumps.
- `rcread.name`: when the named expression is also the place stored to (`*p = *p - 1`), the store was renamed as well and got lost. The walk of the vocabulary
  test had used that in 0x142329870: part of its 7 leftover lines before was this wrong text.
- `rcmem.reach_`: `this` reaches what a parameter reaches.
