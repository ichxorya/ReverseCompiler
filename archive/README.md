# archive/: finished scripts, kept because notes name them

Nothing here is needed to work with the reader. The paths were adapted, but the scripts were not run again after the move, and many hold one question of one day.

| Folder | Content |
|---|---|
| `agents/NAME/` | one-off scripts of the ten merged agents of 2026-12-23 (reg ord exi kep var ext exc typ flo cal), `probes/` their small C++ files. In `docs/compiler/rc_passes.md` and `docs/history/agents/` they are called `run/X.py` and `probe/`, `probes/`, `p/` or `pr/`. What all agents shared is in `scripts/` |
| `agent4_tools/`, `agent5_tools/` | the same of two agents that worked on the older reader (run them with `PYTHONPATH=rc`) |
| `scratch_tools/` | single scripts that the older notes name (`PYTHONPATH=rc` as well) |
| `census.py`, `exp_unsched.py`, `rcside.py` | first experiments of the older pipeline; the first two need modules that stayed in the old repository |

`python scripts/pr.py archive/agents/cal/probes/cal1.cpp` compiles a probe and prints its code.
