# Taking the reverse compiler to another game or another compiler version

Keep this file current: the owner wants to be able to move the tools to another game (order of 2026-12-18). The porting notes of the older pipeline, which this
project does not contain, are in `docs/history/older_pipeline/porting_old.md`.

## Another game, same compiler (cl 17.00.61030, x64)

The rules carry over. Checked with eleven open-source projects built with this compiler: 47.9 % of 3,504 functions of 24-900 bytes are exact in the first text with
debug records (the game: 67.8 %). An earlier version had 44.8 % with and 42.6 % without the debug records (the game at that time: about 65 %). What has to be replaced:

| Needed | Here | Where the code expects it |
|---|---|---|
| image of the game | `local/game/Fallout4_1_10_163.exe` | `rcpath.IMAGE`, or the environment variable `RC_IMAGE` |
| list of all functions with their sizes | `local/f4check/function_index.json` | `rcbench`, `rceh`, `scripts/first.py` |
| names of addresses (for relocations) | `local/f4check/f4decomp_symbols.json` | `rccmp` |
| compiler flags per function | `data/flags.json`, else guessed from the code; the debug file's build records give them per source file (`agents/flt/run/modflags.py`, rc_passes 53) | `rcbase.flags_for`, `rcbench.guess_sets` |
| prototypes and locals, where a debug file exists | `local/pdbfull/` made by `rc/pdbfull.py` | `pdbfull.get`; the reader works without it |
| known sources, only for tests | `local/truth/` | `rctruth` |
| variadic functions | `data/variadic.json` | `rcdec` (made by `rcsig.py`) |
| exception pieces and their owners | `data/ehparent.json`, `data/exc_ehparent.json` | `rclow`, `rceh` (made by `scripts/fparent.py` and by `rceh.pieces()` itself) |
| security cookie and its check function | two addresses in `rcfn.py` (`COOKIE, CHECK`) | `rcfn` |
| samples | `data/samples/` | `rcbench.py mksample` |

`rcext.py` does all this for a DLL with a debug file: `rcext.use(project, record)` puts another image, function list and prototypes in the place of the game's. It is the shortest way to a first number for
something new.

Then measure in this order: one small function by hand (`rcread.py show`), 300 first texts (`scripts/first.py 300 31 try1`), 8,000 first texts, a benchmark with new samples.

## Another version of the compiler

1. Get the exact compiler and the public symbols of its DLLs from Microsoft's symbol server. Decompile the back end once (`local/c2decomp/run_ghidra.cmd` shows how) and make `functions.tsv` (address, size, name, callers,
   callees).
2. Make the tools that look into the running compiler work again. They depend on addresses and on the layout of its data:
   - `rccl.py`: byte patches that switch passes off (find the call of each pass in the driver, take one out at a time, compare the output);
   - `rctrace.py`: the address of the per-thread state; hooks take names from `functions.tsv`;
   - `rcil.py`, `rcil0.py`: layout of tuples, symbols and types (`docs/REFERENCE.md`);
   - `rcforce.py build`: finds the yes/no routines by itself, the stub has to be checked.
3. Go through `docs/compiler/rc_passes.md` section by section and read each named routine again. Section 43 lists every rule of the reader with the routine it inverts. A routine that did not change keeps its rule.
   Constants to look at first: pool size of symbols (32), the hash for the order of operands, the thresholds of the inliner and of the tail duplication.
4. Run the forward probes again (the small sources are described in the sections).

## Another architecture

A 32-bit game built with the same generation of compiler shares the optimizer (stage B) and the front end (stage A). Stage C has to be written new where it knows about registers, calling conventions, the frame, exception
tables, and x87 instead of SSE.

## Models that agree with the compiler on every recorded case

| Decision | Read from | Tool | Inverse |
|---|---|---|---|
| order of operands in sums, products and vector intrinsics | `FactCanonSort`, `OptLeftWeightTree`, `OptHashNode`, `OptCmpHashVal` | `rcchain.py` | `rcnum.py`, `rcflip.py` |
| symbol numbers (the input of that hash) | `SymAlloc`, `SymFree` | `rcalloc.py` records, `rcpool.py` replays | `rcnum.py` |
| frame slots | `StackPack` | `rcstack.py` | `rcstack.py swap`, `rcframe.py` |

Partly modelled: order of the register allocator (`rcncol.py`, `rcfold.py`, `rcconst.py`), late saves of registers (`rcwrap.py`), the scheduler (`rcil.py`; 95 of 100 blocks).
