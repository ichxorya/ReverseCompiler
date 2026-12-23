# agents/: working copies

A working copy is a complete reader an agent can change without disturbing anybody:

| In `agents/NAME/` | |
|---|---|
| `base/` | the modules the copy started from, never changed |
| `rc/` | the same modules, changed by the agent |
| `run/` | the scripts, plus the agent's own |
| `notes.md` | what the agent found out |
| `patch.diff` | written by `rccopy.py diff NAME` |
| `merge/` | only during a merge: files with conflicts |

    python rc/rccopy.py make NAME       new copy
    python rc/rccopy.py diff NAME       its changes
    python rc/rccopy.py apply NAME      three-way merge into rc/; with conflicts nothing is written, the marked files go to agents/NAME/merge
    python rc/rccopy.py take NAME       accepts the resolved files of agents/NAME/merge

`python agents/NAME/run/first.py ..` measures the changed modules, the same with `RC_CODE=base` in front the unchanged ones. Heavy scripts of all copies take turns through `heavy.lock`.

`BRIEF.md` is the text every agent gets, plus its area and its list of examples.

## The two copies that are here

| Copy | Area | State |
|---|---|---|
| `flt` | float code | works, 176 -> 191 of 477 unseen float functions exact in the first text; not merged |
| `agg` | struct and block copies | stopped before its final report, no test on unseen functions; not merged |

What is in them and in which order they are to be merged: `docs/STATUS.md`. The agents merged before them are in `docs/history/agents/`.
