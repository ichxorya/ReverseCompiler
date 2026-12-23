# ReverseCompiler

Turns the machine code of a function compiled with Visual C++ 2012 for x64 (cl 17.00.61030) back into C++ that compiles to exactly the same bytes.

It does so by walking the compiler's own decisions backwards. The back end of the compiler (c2.dll) has been decompiled; every rule of the reader undoes one decision of one of its
routines. What the bytes leave open is tried out with the real compiler, which also has the last word on every result.

Test material is Fallout 4 (1.10.163) and eleven open-source projects built with the same compiler.

State on 2026-12-23: 87.6 % of the game's functions and 47.1 % of its code bytes come back exact (estimate from random samples); 67.8 % of 8,000 random functions up to
900 bytes with the first text already, without any search. Details and next steps: `docs/STATUS.md`.

## Start here

| You want to | Read |
|---|---|
| continue the work | `CLAUDE.md` (rules), `docs/STATUS.md` (state, next steps), `docs/METHOD.md` (how a rule is made) |
| understand the reader | `docs/ARCHITECTURE.md`, `docs/MODULES.md` |
| look up a command, a data structure or an opcode | `docs/REFERENCE.md` |
| avoid what already went wrong | `docs/PITFALLS.md` |
| know what the compiler does | `docs/compiler/README.md`, above all `docs/compiler/rc_passes.md` |
| take the method to another game | `docs/PORTING.md` |
| see how it came about | `docs/history/README.md` |
| set up the reminders of a longer session | `docs/REMINDERS.md` |
| publish something | `docs/PUBLISHING.md` |

## Try it

    python rc/rcread.py show 0x142107c80

prints the C++ found for one function and the number of instructions that differ (0 = exact). Any function start address of the game works.

    python scripts/first.py 300 31 try1

lifts 300 random functions without search and prints the share of exact ones by size (results in `runs/low/try1.json`).

Needed: Windows, Python 3.11 with `capstone` (and `pefile` for `rc/devcalls.py`), and the private folder `local/` (`local/README.md` says what is in it and where it comes from).

## Folders

| Folder | Content |
|---|---|
| `rc/` | the reader and all tools around it, one flat folder of modules; `rcpath.py` is the only place that knows where things lie |
| `scripts/` | measuring and looking |
| `docs/` | documentation; `docs/compiler/` what is known about the compiler, `docs/history/` logs and older notes |
| `data/` | small tables the reader loads, and the samples (`data/README.md`) |
| `agents/` | working copies for parallel work; two finished but unmerged ones (`agents/README.md`) |
| `runs/` | results; every run writes a new file here |
| `local/` | private: compiler, decompiled compiler, game, debug files, known sources. Never publish |
| `archive/` | finished one-off scripts and probes that the notes name (`archive/README.md`) |
