# What is known about the compiler (cl 17.00.61030, x64 target)

Notes written by hand from the decompiled compiler, checked on the running one where a section says so. They contain no decompiled code. Addresses are those of c2.dll (or c1xx.dll for the front end) as in
`local/c2decomp/functions.tsv`.

| File | Content | How far to trust it |
|---|---|---|
| `rc_passes.md` | **the main document**: pass order, every decision that was read together with its inverse, 54 sections | read and recorded live; exceptions are marked "not verified" |
| `gopt.md` | the global optimizer as decision rules | read; 51 inverse rules in `inverse/gopt_inverse.json` |
| `lower.md` | lowering to machine operations | read |
| `regalloc_sched.md` | register allocator, scheduler, stack slots | read earlier than `rc_passes.md`; where the two differ, `rc_passes.md` is the newer one (open: the preference window, R1 against 6.1) |
| `encode.md` | encoding tables | read |
| `pipeline.md` | the per-function pipeline with the smaller passes | read |
| `frontend.md` | the front end: what of the source changes the first instruction list | read; rules marked [D] come from notes on another compiler version and were not read again |
| `decision_tree.md` | the way from the last pass back to the first, one page | overview |
| `../../data/probes.jsonl` | the small functions the notes name by key (`opt|licm|list_load`); `python rc/cppprobe.py show KEY` prints source and code | compiled |
| `inverse/*.json` | the same rules in machine-readable form | made with the documents; the reader does not load them |

## Finding something in `rc_passes.md`

| Topic | Sections |
|---|---|
| order of the passes, switches, how to look inside | 1, 4, 7, 16 |
| scheduler, order of memory accesses | 2, 37, 41 |
| register allocator | 6, 12, 17, 33, 39, 45 |
| frame, home cells, saves, epilogue | 9, 11, 29, 35, 49 |
| order of operands, symbol numbers | 8, 13 |
| known tests, exits, joins, tail duplication | 15, 20, 26, 30, 38, 44, 51 |
| loops | 28, 34, 51 |
| inline expansion | 14, 21, 52 |
| first instruction list, block order, setup phase | 22, 23, 24 |
| variables: one or two, kept or read again, width and sign | 10, 28, 40, 46, 47, 50 |
| memory through pointers, objects returned by value | 32, 48 |
| calls, prototypes, arguments | 27, 29, 35, 52 |
| exception functions | 31 |
| switches | 32 |
| intrinsics, strings, blocks of memory | 36, 54 |
| float code | 47, 51, 53 |
| late peepholes, constant additions | 18, 19 |
| which rule of the reader inverts which routine (audit) | 43 |
| other projects as a test | 42 |

Sections 53 (float) and 54 (struct copies) describe rules that are not merged yet (`docs/STATUS.md`).

## Adding a section

Name of the routine and its address, the condition in your own words, what it does, the inverse, the probes that were compiled, date. "Not verified in the code" where the routine was not read.
