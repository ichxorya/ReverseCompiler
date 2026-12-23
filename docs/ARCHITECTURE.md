# How the reverse compiler is built

Every module with its purpose: `docs/MODULES.md` (made by `scripts/modlist.py` from the first sentence of each file, run it again after changes).

## The idea

The compiler back end turns the front end's first instruction list into machine code in passes. The reader goes the same way in the other direction:

    bytes --C--> the optimizer's last list --B--> the front end's first list --A--> C++ text --> real compiler --> compare with the bytes

| Stage | From -> to | Modules |
|---|---|---|
| C | bytes -> a list the optimizer could have ended with | `rclow.py` (class `Lift`) with `rcsem rcflow rcfn rcvar rckeep rcloop rcmem rcsub rcszo`; functions with exception tables: `rceh rcobj rcscope rcdtor rcjoin` |
| B | the optimizer's list -> a list the front end could have made | `rcun.py` (`rcun.undo`), checked by the fixed-point test `rcfix.py` |
| A | first list -> C++ | `rcil2c.py`, `rcprint.py` |
| Reader | all three, then a search over what the bytes leave open, judged by the real compiler | `rcread.py`, `rcbatch.py`; alternatives `rcalt rcsched rctype rcways rccall` |

Coverage of the single stages, measured on their own: A prints 330 of 417 first lists so that they compile back to the same list (326 to the same code); B gives 299 of 393 the
same code with `undo`, three flow forms and `keep`.

The compiler cannot be inverted uniquely: many sources give the same bytes, and any of them is a correct answer. What the bytes do not show is listed at the end.

## A run of the reader (`rcread.one`, `rcread.search`)

1. `rcread.lifted(addr)` builds the `Lift` for each flag set the function may have been compiled with (`rcbench.flag_sets_of`), `rcread.start(addr, opts)` prints its text.
2. `rclow.axes(L)` says which axes have more than one possible value for this function. Their values are printed as further start texts.
3. `rcbatch.run` compiles up to 60 texts in one run of the real compiler (about 12 ms per text) and compares each function with the game's bytes (`rccmp.compare`).
4. The best texts are taken on: every alternative (a function from text to text) that touches the differing rows is tried, in rounds, until 0 rows differ or the time is over.
   Kinds in `rcread.LATENT` are kept even if they do not help alone, because their effect may only show together with another one.
5. Exact = 0 rows differ, where a row is an instruction with its operands and relocations.

## Stage C in detail: `rclow.Lift`

Steps in the order of `__init__`: for exception functions `esc` first; `unordered`, frames, flagstore, ways, signature (-> `outgoing`, `self.ret`, `retbyte`, `retlow`), stack (sets
`self.slots` = frame cells), build (-> `crossed`/`uncross`, `sunk`, `arity`, `argbytes`, `leftover`), edges, webs (-> `vectors`, `widths`, `pweb`), restart when `self.need` is more than the
parameters known, unread, pcopy, scan, promoted, settle, chains, partial, rounds, tails (-> `vtail`, `thread`), exits, settle (late), noprefetch, join("tail") when exit=tail, divs, vain,
unthread, bitsets, prior, zerofirst, carry, scan, reread, field, indvar, natural, lonely, overwritten, unmerge, `szo`, restart for `esc` and `atobj`, `vanished`, plain, hcopy, `compared`, squeezed,
types, hold, widened, cleared, truth4.

Data
- Blocks `Blk(id, S, succ, pred, term, next)`.
- Statements `St(kind, d, e, k, x=None)` with `.alt`; kinds def, store, eff, br, ret, sw.
- Nodes `N(op, a, T, x)` with `.d`; `T` = (class, size), class 0 open, 1 signed, 2 unsigned, 5 float, 6 struct, 12 and up vector. A memory node `m` has x = (size, displacement, global address, frame
  offset) and a = [base, index]. A call node has x = {"t", "k", "ts"}.
- After `scan()`: `self.dfn[w]` = [(block, pos, st)], `self.use[w]` = [(block, pos, st, node)].
- `text(addr, opts, L)`: printer text -> bits -> predicate -> byvalue -> strings -> nameless -> slot -> wayout. Class `Rows` writes the lines for the printer.

Names already taken in `Lift` (a new method or attribute with one of these names breaks something without an error): behind based handed slots states crossed touches uncross crossings crossbacks barred
meets jumpback rejoined sole nested zerostores cleared covers hold held latedup overwritten unfolded vtab widened PLAIN given reads livein HEADS sunk sinks needs retbyte retbytes consts constat carried
inreg unordered odds atobj squeezed squeezes topbits tlsleft tlsregs steady byteway wasted overlap slotted fromslot kept_safe slotof udt udtw udtax vanish vanished plain plains everyway goes one bitsof szo
szos szocmp argbytes argn retlow unsigned2 u2c u2s twob mixed mixs constheld moved1 moved8 compared memcmps below twoload loopguard liveinto goon vtail vtails vweb vmore again again1 agains; from
`rcvar.Rules`: on pcopy reaches hcopy origin kept_in stands reread bycopy field scaled indvar lastwrite swapped tagged truth4 wide4.

## Options and axes of the lifter

Options switch one rule each; the value "0" turns it off. They exist to measure a rule and to find which rule changed a text (`scripts/whichopt.py`, `optcmp.py`, `opttest.py`).

    vol byte lock vt set prior cret small asc npf plain lone ended rknown wide vret vcall idx pred thr rep out byval str cross sink rb sw sqz slot fold0 arg8
    keep early hand zero rank rpast carry exk exo exv exr exw exm exn exb van iv unf inc mset late csel over pcopy stay reread field hcopy indvar truth swaps tags undef fork
    szo word uword imm16 argb bsign cmov1 cshare ret1 twob mixw dem4 cmp8 zero2 two cyc cont below mcmp inner again vtail

Rules without a switch: `unordered`, the unsigned 2-byte constant, `odds`, `atobj`, the result rules, `tlsleft`, `steady`, rdtsc, scalar conversion in vectors.

Axes are choices the bytes leave open; the search tries their values (`rclow.AXES`, `rclow.axes(L)`):

    exit ret tail rep thr vain place cond res dep back vt split edge part vars form lock fit plain prior byte vol out byval rank early zero cross sink rb slot fold0 van under np hid a<k>
    on the text: known idx whole

Alternatives (functions text -> texts), by module:

    rcread   inline share name keep object whole formal order scope float base reload loop frame via ahead width sub
    rcsched  lock chain
    rcalt    free exit flag tail split else known home unshare result volatile swap head own apart count choice sign behind
    rctype   type
    rcways   dup fork hole into retw
    rccall   top arity comma join differ put twice held

Environment variables for experiments: `RC_LOCK RC_REG RC_FOCUS RC_SCHED RC_CALLS RC_ARITY RC_SUBTOP RCOBJ_<name>`, in `agents/flt` also `RC_FPMODE`; `RC_IMAGE` names another exe, `RC_CODE=base` makes a script of a
working copy use the unchanged modules, `RCEXT` and `RCEXT_REC` choose an external project (`rcext.use`).

## Oracles: the real compiler as a witness

- `rccl.py` runs it, also with single passes switched off by a byte patch (patched copies in `local/patched/bin`, built when needed).
- `rcforce.py` turns single yes/no decisions round: a stub in front of 857 routines (`rcforce.py build` makes `local/patched/force`).
- `rctrace.py` runs it under the debugger with Python hooks at any routine; on top of it `rcil`, `rcil0` (instruction lists at pass boundaries), `rcncol` (register allocator), `rcstack` (frame slots),
  `rcwrap` (late register saves), `rcfire` (which routines act), `rcprov` (which routine made or changed each instruction), `rcfork` (where two compiles part), `rcreg` and `rcord` (first register and
  scheduling decision that differs from the game).

## What the bytes do not show

A named local or a repeated expression; address variables (except saved but never used, and a kept order); a reassigned parameter or a local; the sign of plain operations; int or float constant stores; names;
scopes (except shared frame cells and tail jumps); variable or memory place (except the copy mark); how many times a condition was written; which equal returns were one statement (partly shown); volatile (except
unshared loads, unmerged stores and the struct form of a dead read); index or moving pointer (except marks); one or several variables at a join; `?:` or `if/else`; `r = X; if (C) r = Y;` or two arms; a value set
before an `if` or in both arms; a byte result or a widened byte; the number of fixed parameters of a variadic callee; WHICH parameter is the struct by value; struct copy or field copies (except into an unaliased
place); the byte offset of a named member pointer; which all-ones constant is the unsigned one; the spelling of a float `if` under /fp:fast; `x - 3` or `x + -3`; the order inside the inner sum of three products; a
struct returned by value or a `__restrict` pointer parameter returned; `return this` or the returned object for the first parameter; `((n+4-1)/4)*4` or `n+3 & ~3`.

## Marks in printed text

`x<k>_FUN_e0NN()` state change of an exception function; `FUN_e801()` result complete; `FUN_eaNN(p)` address stored into the NN-th cell a cleanup piece reads; struct types `C<k>_<n>`; typedefs s1 s2 s4 s8
u1 u2 u4 u8 f4 f8 P PR (`typedef P_* __restrict PR`); `rt_fn` the function itself.
