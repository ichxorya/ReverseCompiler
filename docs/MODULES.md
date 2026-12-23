# Modules and scripts

Made by `python scripts/modlist.py` from the first sentence of each file. The full description is at the top of the file itself.

## The reader

| Module | Purpose |
|---|---|
| `rcread` | the reader built from the stages: bytes -> lifted list (rclow) -> optimizer undone (rcun) -> C++ (rcil2c), then the choices the bytes leave open, each tried on the real compiler, many at a time (rcbatch). |
| `rclow` | stage C of the reverse compiler: machine code back to a list the optimizer could have ended with. |
| `rcsem` | Own semantics of the instruction subset cl 17.00 emits, as an SSA VALUE graph (no third-party lifter). |
| `rcflow` | Statements, structured control flow and the final text for rc/rcdec.py. |
| `rcfn` | Game function as data for the reverse compiler: instructions (own operand records over capstone), basic blocks, stack-pointer offsets and the frame's memory objects. |
| `rcvar` | one variable or two, a value held or read again (rules on the lifted statement list, methods of rclow.Lift) |
| `rckeep` | pointer variables that the late peephole took out again |
| `rcloop` | the optimizer's loop phase undone, and a probe table that asks the compiler what this phase does. |
| `rcmem` | the memory places in a printed line (rcil2c / rclow text) and the compiler's rules about them. |
| `rcsub` | pointers to a part of an object that the code shows only by a register which is saved in vain. |
| `rcszo` | the way back from SizeOpt 10143160, which runs after the optimizer and makes compares and masks narrower. |
| `rcvec` | which instruction the compiler makes of each _mm_* intrinsic, asked of the compiler itself. |
| `rcun` | stage B of the reverse compiler: the optimizer's instruction list back to a list the front end could have made. |
| `rcil2c` | IL0 of one function (rcil0.capture) -> flat C++ text that compiles back to the same IL0. |
| `rcprint` | stage A of the reverse compiler: the compiler's first instruction list (IL0, rcil0.capture) -> flat C++. |
| `rcalt` | alternatives of the reader (rcread) that change the flow of the printed text. |
| `rcsched` | statement exchanges called for by the scheduler's order (inverts the tie rule and the static priority of SchComputeStaticPriority 100e65c0 / SchAddToReadyList 100e5ea0: among nodes of one priority the earlier position wins). |
| `rctype` | the type of one variable (or parameter) changed as a whole: its declaration, every definition, every use. |
| `rcways` | arrangements of if / else / goto / return in the source that end as the same blocks (alternatives, see rcalt). |
| `rccall` | the calls of a printed text, their arguments and results in the other forms the source may have had (alternatives: functions Src -> Src or None, listed by `alternatives`) |
| `rcwhole` | neighbouring member copies of a printed text put back into one struct copy. |
| `rcbatch` | many texts in one run of the real compiler, each compared with the game's bytes. |

## Functions with exception tables

| Module | Purpose |
|---|---|
| `rceh` | the C++ exception tables of the game's functions (FuncInfo of __CxxFrameHandler3): states, what unwinding a state does (funclet: destructor of a frame object, delete of a new block, inlined body), and where the states hold in the code |
| `rcobj` | the reader's flat text written with the objects the compiler's exception tables name |
| `rcscope` | local objects, temporaries and results whose destructor the inliner has put into the main path (part of rcobj.Raise) |
| `rcdtor` | the expansion of a destructor taken out of the main path |
| `rcjoin` | one call the compiler made of two |

## Game, compiler and comparison

| Module | Purpose |
|---|---|
| `rcpath` | the one place that knows where things lie (all other modules ask it). |
| `rcbase` | small helpers shared by the reader's tools. |
| `rcpe` | The game image as data: bytes of a function, its unwind record and whether it has C++ exception handling. |
| `rccl` | The real compiler as an oracle, stock or with single passes switched off by a byte patch of c2.dll. |
| `rccmp` | The exact comparer: a compiled function (listing + object file of rc/rccl.py) against the game's bytes. |
| `rccoff` | COFF object reader for the comparer: sections, symbols and relocations of an x64 .obj written by cl. |
| `rcintrin` | which number c2 gives each compiler intrinsic (tuple opcode 0x553, number at +0x48). |
| `rcsig` | Signatures for the reverse compiler: which argument registers a callee takes. |
| `rctruth` | the stored true texts of game functions, and the first one that verifies byte-exact. |
| `rcext` | other projects compiled with the same compiler as a test set of the reader (their sources are known). |
| `extbuild` | the eleven open-source projects that serve as a second test set: where their sources lie, how they are compiled with the game's compiler, and how one DLL with a debug file is linked from the objects of a project (rcext.py reads the result). |
| `cppprobe` | tiny C++ functions that each use ONE construct (statements, operators, casts, member access, calls, loops, switch, SSE intrinsics), compiled with the game's compiler and flags -> a table to read both ways: construct -> machine code what the compiler makes of e |
| `pdbfull` | The full PDB of the 2019-10-20 PC development build (PC_PDB_2019, allowed by the standards for names and layouts): per-function skeletons for the prompts (owner 2026-12-04). |
| `devcalls` | the callees' real signatures, from the 2019 dev build (local/game/pc_dev_2019/Fallout4.exe + Fallout4.pdb, private, never packaged). |

## Looking into the real compiler

| Module | Purpose |
|---|---|
| `c2read` | Compact reader for the decompiled compiler (local/c2decomp/fn, local/c1decomp/fn). |
| `c2asm` | disassembly of one function of the compiler back end (c2.dll, 32-bit), call targets named. |
| `rctrace` | the real compiler under the Win32 debug API, with Python hooks at c2.dll functions. |
| `rcil` | the compiler's own instruction list (tuples) of the function being compiled, read at pass boundaries. |
| `rcil0` | the compiler's instruction list as the optimizer receives it (IL0), captured with its symbols. |
| `rcforce` | the real compiler with single decisions turned round, to find out which decision the game's code needs. |
| `rcfire` | the firing record. Which routines of the real compiler act on a piece of source. |
| `rcprov` | the provenance record. For every emitted instruction of a compiled source: which routines of the real compiler created its tuple and rewrote it, in order. |
| `rcfork` | where two compiles part. |
| `rcfix` | stage B of the reverse compiler: the fixed-point test. |
| `rcncol` | what the real register allocator (NColor) saw and decided, read out of the running compiler. |
| `rcstack` | the compiler's frame-slot decision (StackPack) recorded from the running compiler, an exact model of it, and the inverse: what a source must change so that two locals swap their places in the frame. |
| `rcwrap` | where the compiler saves callee-saved registers LATE (shrink wrapping), recorded inside the real compiler. |
| `rcreg` | why a text with the right instructions gets other registers than the game. |
| `rcord` | the scheduler's own record of a compile, laid beside the game's order. |
| `rcframe` | the frame of a game function read backwards through StackPack (rc_passes.md section 9). |
| `rcfold` | register or memory operand? The allocator's fold decision for every candidate, recorded inside the real compiler (own tracer). |
| `rcfact` | FactCanonSort seen from inside: operands of each sorted node with kind, key, symbol id and name, before / after |
| `rcsymids` | symbol numbers (sym+0x20) of every named symbol of each function, as the optimizer first sees them |
| `rcalloc` | the compiler's symbol-number timeline for one function: every SymAlloc / SymFree of the running compiler with the pass that asked for it. |
| `rcpool` | the compiler's symbol-number pools, replayed: what number every symbol gets, and what numbers they would get if extra symbols were allocated at some point (a dead local, another inline expansion ...). |
| `rcchain` | operand order of commutative chains (GlobalOptimize: Factoring / FactCanonSort), recorded from the running compiler, recomputed with the rule read from the compiler's own code, and turned round. |
| `rclw_scan` | the sorted INTRINSIC nodes of a recorded function (rcchain --lw records): per source line the operand keys, whether the compiler moved the operands, and whether the order is a tie on rank and count (then the 16-bit hash, i.e. |

## Tests and working copies

| Module | Purpose |
|---|---|
| `rcbench` | the acceptance test of the reverse compiler core (rc/rcdec.py). |
| `rcopen` | which of the compiler's decisions does the reader still read wrongly? |
| `rccopy` | a working copy of the reader for one agent or one experiment, so that several can change it at the same time. |

## Older reader v14f and its analysis tools (still imported by the tests, not developed further)

| Module | Purpose |
|---|---|
| `rcdec` | own decompiler from the game's bytes to compilable C++, built on VALUES (rc/rcsem.py), for the reverse compiler. |
| `rcemit` | C++ emission for rc/rcdec.py: types, expression trees, statements, structured control flow. |
| `rcsearch` | the candidate search of the reverse compiler (rcdec) with a two-level score. |
| `rcpairs` | the place catalogue. Where, and why, the reader's text compiles to other instructions than the game's. |
| `rccat` | what the bytes -> source reader (rcdec) writes differently from a known source, place by place. |
| `rcdefects` | what still differs in the non-exact functions of a benchmark sample, grouped into classes. |
| `rcstage` | two sources of one function compared INSIDE the compiler, pass boundary by pass boundary. |
| `rcwhy` | a draft against the game's code, allocator decision by allocator decision, inside the real compiler. |
| `rcblock` | what a differing straight-line region COMPUTES, game against draft. |
| `rcnum` | how many dead locals put the operands of commutative operations in the game's order. |
| `rcplace` | where to put how many unused locals so that the operand lists come out as in the game. |
| `rcflip` | the forced-order oracle: which operand lists must be the other way round for the game's code. |
| `rcconst` | corpus scan of the game for callee-saved xmm registers that hold nothing but a constant. |

## scripts/

Measuring and looking. They run from any folder: `python scripts/NAME.py ..`; results go to `runs/low/`.

| Script | Use |
|---|---|
| `addrtest` | addrtest.py N SEED [MIN MAX]: variables that hold `x + C` (an address): named (as now) against written at every use, each also with the named pointers the kept order calls for (rcsched.locks) |
| `altcount` | altcount.py FILE.jsonl MIN MAX [N] : how many single changes the best text of a missed function offers, how many of them lie at the rows that differ, and how long the compiler needs for one text |
| `audit1` | every option / alternative of the reader whose code names no compiler routine (address 10xxxxxx) in its method, comment or notes |
| `axt` | axt.py ADDR axis=value ..: first text with these choices: rows, text, differing rows |
| `best` | best.py TAGS ADDR [full]: the best stored text of a function with its differing rows |
| `bigskel` | bigskel.py OUT [MIN MAX]: for the misses of a first-text run (first.py writes OUT_skel.json): instructions left when registers, frame offsets and order are ignored over the whole function, and which of them are too many / missing, counted once per function. |
| `both1` | both1.py TAGS ADDR [ctx]: stored best text and its differing rows |
| `bytetest` | bytetest.py N SEED: random functions whose first text the byte rule changes: rows with and without |
| `classlist` | classlist.py OUT CLASS[,CLASS] NAME: addresses of first texts (runs/low/OUT.json) of a miss class (order, registers, structure 1-2, ..) -> runs/low/NAME.json |
| `clus` | clus.py FILE MAXROWS [TOP]: groups of the differences of near first texts, by single difference (each function counts once per form) |
| `clus2` | clus2 OUT TOP [MINROWS MAXROWS]: misses grouped by the normalized differing rows (addresses, numbers, registers' names kept by class) |
| `cmpb` | cmpb.py OLDTAG NEWTAG SAMPLE..: two benchmark runs of the whole reader, function by function |
| `cmpf` | cmpf.py OLD NEW: two result files of first.py compared: exact, gained, lost, rows, by size class |
| `crosstest` | crosstest.py N SEED [MIN MAX]: the inverse of FgCrossJumpRemove on every place it fits: rows of the first text without it (0), with it behind the compare only ("") and everywhere ("all"); |
| `ddshow` | ddshow ADDR.. : the dead definitions of a function with the instructions around them (deaddef's liveness) |
| `deaddef` | deaddef.py N SEED [first=first6] : register definitions of the game's code nobody reads (liveness over the whole function), by instruction and by what follows. |
| `deadload` | deadload.py N SEED : loads whose register is written again in the same block without a read in between (dead loads of the game's code), by register pair |
| `decsw` | decsw.py N SEED [MIN MAX]: functions with a subtract chain (`dec r; |
| `doccheck` | files and folders that the documents name but that do not exist (examples and old names remain: rcagg.py and rcpoint.py lie in agents/) |
| `drows` | drows.py TAGS ADDR..: only the differing rows of the best stored texts |
| `dupes` | names defined twice in one scope, and attributes that hide a method, in the reader's modules |
| `ehrun` | ehrun.py funs\|pieces\|both N SEED OUT [OLD]: first text of N random functions with exception tables (24-900 B, catch pieces left out) or of N random pieces, compiled and compared -> runs/low/OUT.json (format of first.py); |
| `ehshare` | ehshare.py OUT: exact share of the functions with an exception table by the kinds of their unwind actions, projects and game (first2) |
| `ehshow` | ehshow.py ADDR..: bytes of the function, exception tables, pieces, first text |
| `ehtry` | ehtry.py FILE..: every file = '// ADDR' line + variants separated by lines '====': rows and differences of each variant |
| `ehwhy` | ehwhy.py OUT [N]: exception functions of a first-text run: why the text could not be written with objects, and the rows |
| `feat` | feat.py GAMEFILE EXTFILE [EXTFILE2 ..]: what the functions contain (loops, float code, exception tables, calls ..): share of the functions and exact share, the game next to the projects; |
| `final1` | final1.py ADDR OUT.cpp: the reader's first text of a function as the batch compiler sees it (raised, C++ linkage) |
| `first` | first.py N SEED OUT [MIN MAX]: the lifter's first text of N random functions of the game: rows, shape of the difference |
| `firstx` | firstx.py PROJECT\|all N SEED OUT [rec=0\|1\|both] [kinds=own,lib,gen] [MIN MAX]: first.py for the other projects (rcext): the lifter's first text of N random functions per project. |
| `fltlit` | every scalar float operand of the game that lies in read-only data, by value. |
| `fltshare` | fltshare.py [RUN]: how many functions of a stored first-text run read a float constant that lies several times in the game, and how they do in the first text |
| `fparent` | every function with C++ exception tables -> the cleanup pieces and catch pieces it owns; |
| `fpcount` | fpcount.py OUT[,OUT] : functions whose frame register differs between the game and the first text (rows of the prologue) |
| `fpmark` | fpmark.py [N]: functions with a true source and a float compare: does the pair (relation, jump) tell /fp:fast from /fp:precise? LoCmp 101860b0: precise = == / != with a parity jump; |
| `fr2` | fr2.py ADDR..: rows of the reader's first text, and the text with its differing rows |
| `ft` | ft ADDR[+].. the reader's first text (all lines, compact) and, with +, the rows that differ side by side |
| `funforms` | the cleanup / catch pieces that are functions of the index, grouped by their instruction form (operands blanked) |
| `goal` | goal.py ADDR[=FILE.jsonl] ..: the optimizer's result list (GlobalOptimize:leave) of the true source against that of the reader's best text, canonical names, as a diff: what the reader's text says differently, free of spelling |
| `grp` | run the reader on a list of functions and compare with stored runs: grp.py OUT SECS OLDTAG[,OLDTAG] ADDR.. |
| `headcen` | headcen.py ADDR..: what FgDoHeadMerge 101a8480 moves when the TRUE source is compiled: the instructions of the range, in front of the compare or between compare and jump |
| `heavy` | heavy.turn(): waits until no other heavy run is going on; |
| `homeof` | homeof FILE.cpp : where each function's locals lie, as home cell numbers (0 = first parameter's), from the compiler's listing |
| `kindex` | kindex.py KIND [N]: solved functions whose last chain uses KIND, shortest chains first |
| `kindtest` | kindtest.py FILE.jsonl[,FILE] KIND[,KIND] [MIN MAX] : on the best text of every function the reader missed, each alternative of these kinds alone: how often it is offered, brings fewer rows, solves the function. |
| `latecen` | latecen.py @LIST.json\|ADDR.. [out=NAME] [text=FILE.jsonl]: which flow routines of the compiler change something in the target function when its TRUE source is compiled (routine: calls that returned non-zero); |
| `left` | run the reader on functions and print the bodies and differing rows of those that stay inexact: left.py OUT SECS ADDR.. |
| `locktest` | locktest.py @LIST.json\|ADDR.. [old]: first text -> named pointers (rcsched.locks) as long as they help: rows before and after. |
| `lookt` | lookt ADDR..: game instructions, the first text, and our instructions, short |
| `loops` | loops.py N SEED: random functions with counted loops: first text as it is / every counted loop with its index back / the same, start addresses first; |
| `lowall` | best straight rows (all lifter axes, no search) of every pool function: lowall.py OUT OLDTAG[,OLDTAG] -> comparison |
| `lowcmp` | best straight rows (all lifter axes, no search): lowcmp.py OUT OLD.json\|- [SAMPLE..] -> compared with an earlier run |
| `lphase` | lphase.py OUT @first2:MIN:MAX:N \| ADDR..: what the loop phase does to the reader's first text (the printed list should be left alone by it): per function the Lopt routines that change the list, with the lines they take away and put in |
| `missclass` | missclass.py FILE: what the missed first texts miss: only registers, only order, or structure (instructions missing / extra), by size |
| `modlist` | writes docs/MODULES.md, one line per module and script, from the first sentence of each file |
| `names` | names [DIR]: names that a file uses but never defines or imports (rc, scripts, agents; |
| `nan3` | nan3.py FILE.cpp: the float compares of a probe file under /fp:precise and /fp:fast side by side |
| `narrowand` | narrowand.py OUT[,OUT] : functions of stored first-text runs where the game keeps a 4-byte load / and and the text gives a byte-size one (or the other way round), with the rows left |
| `near` | near.py TAG MAXROWS: the differing rows of the best texts that are close, one block per function |
| `nearlist` | nearlist.py N TAG[,TAG]: the functions of stored runs whose best text differs in at most N rows |
| `oneall` | oneall LIST.json OUT SECS [PROCS]: the whole reader on a list of addresses, results to runs/low/OUT.jsonl |
| `onlyin` | onlyin.py OUT [N]: machine opcodes that stand only in the game's rows or only in ours, by number of first texts (runs/low/OUT.json) |
| `optcmp` | optcmp.py OPT=VALUE[,OPT=VALUE..] ADDR..\|@LIST.json\|N SEED [MIN MAX] [text=1]: the first text with these options against the default: rows of both, for the functions whose text changes. |
| `opttest` | opttest.py N SEED OPT,OPT..: random functions whose first text a rule (switched off with OPT=0) changes: rows with / without |
| `opttext` | opttext.py ADDR opt=value : the lines of the first text that change when one option of the lifter changes |
| `outside` | outside.py ADDR.. : the frame offset a refusal 'frame address outside every object' is about, the objects next to it and the instructions that touch its neighbourhood |
| `plainname` | plainname.py FILE.jsonl: exact texts whose log keeps an ADDRESS in a variable: rows without the `v = v ? v : v;` line |
| `pr` | pr.py FILE.cpp [f=FLAG,FLAG] [NAME ..]: compact code of the functions of a probe file |
| `prl` | prl.py FILE.cpp [NAME ..]: the whole code of the functions of a probe file, one line per function |
| `rbconst` | for the output lines of rbtest.py (stdin): does a constant reach the shared `movzx eax, r8` on one of the ways into it? |
| `rbtest` | rbtest.py OUT : functions of a stored run whose result is handed over as `movzx eax, r8`: rows with and without the byte result, next to how the return is reached (ways into it, instructions behind the movzx, constants among the values) |
| `redo` | redo.py OUT PATTERN\|@LIST.json [max=60]: first texts again (present code) for the functions of a stored first-text run (runs/low/OUT.json) whose differing rows match a regular expression on the game's side or ours (or: that are on a list); |
| `regcen` | regcen.py @LIST.json\|ADDR.. [out=NAME] [point=NColor:enter] [n=N]: the reader's best first text against the true source at the entry of the register allocator: what differs in the instruction list (order, an extra copy, another form), or nothing (then symbol n |
| `regwhy` | regwhy.py OUT [n=N] [out=NAME] : the functions of a stored run that miss only in registers, by the reason of the first register decision of the compiler that goes another way (rcreg.reason) |
| `restv` | restv ADDR..: whole reader, the best text's differing rows and the text lines (statements only) |
| `rownorm` | the shape of one instruction row: registers by size, numbers as N, stack places as [S], memory as [M] (clus, classlist, missclass) |
| `rowsof` | rowsof.py FILE.jsonl ADDR [ctx]: the stored best text of a function against the game: every row, ours beside where it differs |
| `shape` | shape.py FILE.cpp [flags]: the address shape GetShapeAndOffset 10055b00 writes for every memory access MapPointsAtSets 100541f0 numbers, with the access' set number |
| `show1` | show1.py ADDR [k=v ..]: first text of the lifter, compiled, with the differing rows |
| `signt` | signt.py ADDR..: rows of the first text with the sign of single variables changed (alternative `sign` of rcalt) |
| `skel` | skel.py ADDR..: flow skeletons of the compiler's own list text (T) and the lifted text (L) |
| `skelctx` | skelctx.py ADDR PATTERN [ctx]: the first text of a function, the differing regions in which a pattern (regular expression over "mn ops") occurs on either side, with ctx rows of context, both sides next to each other, and our source lines of the region. |
| `smallrest` | smallrest.py FILE.jsonl[,FILE] MAXROWS [MIN MAX] [skip=ADDR,..] : the differing rows of every nearly exact function, compactly (no lock, one process) |
| `srctest` | srctest.py N SEED: how many functions of each project have a source text, by kind |
| `startax` | startax.py N SEED [@lost]: for every axis whose first value is not the lifter's own default: the first text with it and without it (random functions 24-900 B, no search), exact counts by axis and value; |
| `sub` | sub.py TAG ADDR: reads variants from stdin: blocks 'NAME' / lines 'old ==> new' (regex off), separated by empty lines; |
| `subb` | subb.py TAGS ADDR < variants (block = name line + lines `old ==> new` (\n = line break), empty line between): on the best stored text of the runs |
| `subl` | subl.py ADDR [diff] [k=v ..] < variants: replacements in the lifter's first text; |
| `tdiff` | tdiff.py ADDR k=v: the lifter's first text with and without an option (unified diff) and the rows of both |
| `truth` | truth.py ADDR..: the function itself (last part) of a true source that compiles to the game's bytes |
| `truthtest` | truthtest.py PER SEED [PROJECT ..]: rcext.truth on PER random functions with own source per project |
| `unsup` | unsup.py N MIN MAX SEED: random game functions of a size range -> text or the reason why there is none (no compile) |
| `vartest` | variadic scan (rcsig.variadic) against the debug records: the game (functions with a record) and the projects (all) |
| `vocab` | vocab.py ADDR.. \| @LIST.json from=FILE.jsonl [out=NAME] [rounds=10] [procs=1] Is the true form already in the reader's vocabulary? (Gemini's test, hub 3741.) The reader's alternatives are applied to its best text, judged NOT by the bytes but by the distance of |
| `vocclass` | vocclass.py NAME.jsonl [show=CLASS] [max=N]: the lines vocab.py left over, sorted into kinds; |
| `vocsum` | vocsum.py FILE.jsonl [N]: the lines the vocabulary test could not make, by form: number of functions, lines, examples |
| `vtext` | vtext.py ADDR FILE.jsonl: the text the vocabulary test ends with, its rows, and the flat text printed from the true list with its rows |
| `whereop` | whereop.py OP ADDR.. : statements of the lifted form that still hold a node of this kind, with the instruction they come from |
| `whichopt` | whichopt.py ADDR..: which option of the lifter (value 0) changes the first text, and the rows with it |
| `whots` | whots ADDR K : which step of the lifter changes the argument types of the call at instruction K |
| `whynone` | whynone.py OUT[,OUT] : functions of stored first-text runs without a text: message, file and routine the refusal comes from (present code) |
| `xcensus` | xcensus.py OUT MAXROWS MAXN SEED EXTFILE ..: the misses of 1..MAXROWS rows (or, MAXROWS negative, all others) of EXTFILE: statements of the first list, true source against first text, per function -> runs/low/OUT.json [[project:addr, size, rows, [[true ..], [o |
| `xmiss` | xmiss.py PROJECT ADDR [opt] [rec=0]: a miss of the reader next to the truth: source, first text, differing rows, and the statements of the first list (opt: the optimized list) where the true source and the first text differ |
