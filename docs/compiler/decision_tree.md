# cl 17.00.61030 x64 (c2.dll): the decision tree, back to front

What turns one source line into the game's bytes, stage by stage, with where each stage's decisions are mapped and how
to invert them. Every VA is in c2.dll 17.00.61030 x86_amd64 (decompile: fn/<va>_<name>.c; pass order: pipeline.md).
Read it from the bytes upward: each stage says which choices the stage below it could have been given.

| # | stage (code) | decides | mapped in | inverse: from the output, what the stage was given |
|---|---|---|---|---|
| 7 | Encode 100c0a30 -> decode 100c0f50 | the bytes of one machine tuple: up to 5 (form, opcode byte) templates per opcode, first form whose operand test accepts (32 form handlers) | encode.md, emit_inverse.json, vex_map.json | instruction -> machine opcode (1208 of 1269 opcodes): `c2inv.py ilops` |
| 6 | Schedule 100bf7e0 (sched17) | instruction order inside a block: static priority B<<23 + L<<15 + nsucc<<10 + height<<5 + C<<1 (100e65c0), ties by IL order (100e5ea0), fusible cmp held before the jcc (100e5a30) | regalloc_sched.md S0-S7, regalloc_sched_inverse.json; c2scope sched17.md, tools c2sched17 / schedwant | order -> dependence DAG + tie keys (schedwant --dagdiff); why.py `schedule` rows carry the S rule |
| 5 | NColor 10066390 (dop2_GlobalRegAlloc 1016a620; Color and LinScanRegAlloc are not used at /O2) | registers: local values shortest lifetime first (10184d70), ties by first appearance (1017a350 / 1018e350); first free of rax rcx rdx r8-r11 rbx rdi rsi rbp r14 r15 r12 r13 (1009e500); copy preferences first, scratch gap >= 1, parameter windows (10069570); stack slots by size, references, first to reach its count (10091770) | regalloc_sched.md R/X/K rules, regalloc_sched_inverse.json; c2scope ncolor.md, ncolsim / c2ncol | register -> the value's processing rank and who held the register (why.py traces the base with c2ncol) |
| 4 | Lower 10144c70: LoLowerTuple 10146070, LoLegalize, CCSetUse | generic IL operator -> machine opcode (assign/lea, convert family, compares + cc, ?: as sbb/setcc/cmov by cost, div by 2^k, intrinsics) | lower.md, lower_inverse.json | machine opcode -> generic operators + condition (`c2inv.py ilops`, last column) |
| 3 | Mul2Shift 1004dc70 (in dop2_PreLowerGlobalOpts) | x*c -> shl / lea / neg / imul (cost limit 2); x/c, x%c -> magic multiply | lower.md section 4 | shl/lea/imul pattern -> the constant multiplier; mul-hi + shifts -> the divisor |
| 2 | global optimizer (dop2_InitialOptsAndSetup, dop2_PreLowerGlobalOpts -> GlobalOptimize 1009c270, SSA passes, dop2_PostLowerPreRegAllocGlobalOpts) | CSE, copy propagation, dead stores, constant folding, loop opts, inlining | gopt.md, gopt_inverse.json (113 inverse rules, 79 read in the 17.00 code); c2scope opt.md, loadcse.md, invert.md | a reload / no reload, a store kept / dropped, a value computed once -> the source form (`icount` attributes each extra / missing instruction to its pass) |
| 1 | c1xx.dll (front end, local/c1decomp, 10,364 fns decompiled) -> c2 ReadFunction 10094830 / RdrReadProc, EH canonicalisation, RVO | the IL tuples of each statement: evaluation order, copies / NRVO, conversions, inline bits, temporaries, static guards | ../c1decomp/frontend.md, frontend_inverse.json (41 rules); c2scope frontend.md, frontend_il.md | IL -> C: c2scope lift2il64 / il2c; order: object part of a store before its RHS, member-call args before the object, args right to left |
| 0 | the source statement | | work/c2inv/index.pkl (67,258 matched functions, 505,915 statement runs) | an instruction run -> statement templates, exact / offset / bag / shape: `c2inv.py query ADDR`, maps/ for every open function |

## How the levels combine for one game line

1. The dev PDB line table cuts the game function into the runs of its source lines (`c2inv.game_runs`).
2. Each run is looked up whole in the statement index (stage 0, empirical over everything this compiler produced from
   known source); a run no single statement covers is cut into consecutive pieces (`c2inv.lattice`).
3. For each instruction, stages 7 -> 4 give the machine opcode and the generic operators it can come from
   (`c2inv.py ilops`), stage 3 the constant behind a shl/lea/imul or magic-multiply pattern.
4. What remains open after a statement fits is the choice the lower stages made among equal options: register ties
   (stage 5) and order ties (stage 6), which the bench's c2scope tools (`regscan`, `force`, `sched`) diagnose.

## Measured

- Held-out (statements of matched functions, their own function left out), top-1 / top-5 by statement length:
  1 instr 52 / 85 %, 2-3 63 / 84 %, 4-7 70 / 77 %, 8-15 57 / 61 %, 16+ 56 / 56 %.
- Open functions with a dev-PDB line table (572; 556,781 instructions): 67 % of the instructions get an exact or
  offset-exact candidate, 95 % some candidate.
- Rotating candidates into near-miss drafts (bench `c2rot`, 2 sweeps, 97 drafts, 1,623 variants): 1 closer, 0 matches:
  those drafts already have the right statements; their residue sits in stages 5 and 6.
