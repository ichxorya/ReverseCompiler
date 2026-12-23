# data/: tables the reader loads

| File | Content | Made by |
|---|---|---|
| `flags.json` | compiler flags of a function where they are known (measured with its known source); grows by itself | `rcbase.flags_for` |
| `variadic.json` | functions of the game with a variable number of arguments, and how many fixed ones; 13 entries are known to be wrong, 14 missing | `rcsig.py` |
| `ehparent.json` | cleanup and catch pieces: [smallest function it belongs to, kind, state or try block, number of such functions]; used by `rclow` | `scripts/fparent.py` |
| `exc_ehparent.json` | the same pieces with another choice where several functions share one, last value = number of the catch; used by `rceh.pieces()` | `rceh.py`, when missing |
| `eh_owners.json` | every cleanup and catch piece with all functions it belongs to; `scripts/ehrun.py` draws its samples from it | by hand from `rceh.pieces()` on 2026-12-23 |
| `eh.json` | exception tables of the game, one record per function | `rceh.py` |
| `intrin.json` | the compiler's intrinsics: number, name, types, which arguments must be constants | `rcintrin.py` |
| `vecops.json` | vector intrinsics that become a single instruction | `rcvec.py make` |
| `opnames.json` | names of instruction-list operations learnt from listings | `rcstage.py` |
| `probes.jsonl` | 2,684 small C++ functions of our own, each with one construct, and the machine code they become (key, family, source, code) | `rc/cppprobe.py run` |
| `flt_mods.json` | the game's source files and their command lines, from the debug file (only for `agents/flt`) | `agents/flt/run/modflags.py` |
| `flt_fpruns.json` | which part of the code was compiled with which float mode (only `agents/flt`) | `agents/flt/run/fpruns.py` |
| `flt_datasym.json` | symbols of the data sections: literals and variables (only `agents/flt`) | `agents/flt/run/datasym.py` |
| `flt_fvars.json` | float constants that are variables with a name of their own (only `agents/flt`) | `agents/flt/run/fvars.py` |
| `samples/` | the fixed samples, one address per line; which one is for what: `docs/METHOD.md` | `rcbench.py mksample` |

Most of these tables are made from the game (`docs/PUBLISHING.md`).
