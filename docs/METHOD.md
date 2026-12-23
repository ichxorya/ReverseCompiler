# Method

## Why it is done this way

A first reader (up to version v14f) was improved by comparing its output with known sources and writing a rule for the commonest difference. That brought about one point per round and
never touched the middle-sized and large functions: in the 60-120 B class 27 differing places fell into 26 different forms. On 2026-12-22 the approach changed: walk back
through the compiler's own passes, one routine after the other. The first text without any search went from 54.4 % to 67.8 % of functions in one day, the whole reader from 67.4 % to 87.6 %.

## How a rule is made

1. **Choose the routine, not the function.** What costs most is known from a benchmark or a census (`scripts/missclass.py`, `clus2.py`, `regcen.py`, `latecen.py`, `rc/rcopen.py`). They only rank which decision
   of the compiler to look at next.
2. **Find out who decides.** Compile a small probe and record it: `rcfire` (which routines act, and what changes between two sources), `rcprov` (which routine made or changed an instruction), `rcfork` (first pass
   where two compiles part), `rcforce` (turn single decisions round), `rctrace` (hooks at any routine).
3. **Read the routine** in the decompiled compiler (`rc/c2read.py NAME --full`, and `rc/c2asm.py` where the decompiled text drops a register). Read every branch the decision goes through, also the ones the probe
   did not take.
4. **Probe every branch.** One small source per branch, compiled with the real compiler.
5. **Write the inverse** into the module of the stage it belongs to, with an option to switch it off, and the routine's name and address in the comment.
6. **Write it down** in `docs/compiler/rc_passes.md`: what the routine does, the condition, the inverse, the probes. In your own words, never the decompiled code.
7. **Measure once** for all rules of the round: first text on 8,000 random functions (`scripts/first.py`), then the option table for those that got worse, then the whole reader on the benchmark samples.

If the bytes leave the choice open (several sources give the same code), the inverse is not a rule but an **axis** or an **alternative**: another text the search may try. That is where most of the remaining misses are:
the true form is not among the texts the reader can write. `scripts/vocab.py` tests that directly for a function with a known source.

## Traps of the method

- Looking at known sources first and calling the most frequent difference a rule. It gives a rule that is right on average and wrong in the branch nobody looked at.
- Polishing one function to 0 rows. It proves the function, not the reader.
- "It already does that." Run it on a sample and count.
- Calling a rule worse because more rows differ. When only the order of the registers moves, the structure may have come nearer (`*_skel.json`).
- Tuning on the holdout.

## Samples

| Name | Use |
|---|---|
| `g41a` to `g41e` | development benchmark, 60 to 80 functions each, one per size class (0-32, 32-60, 60-120, 120-300, 300-900 B) |
| `t42c` to `t42f` | development pools of functions with a known source |
| `v42c`, `v42d`, `v42e` | validation, counts only |
| `h97`, `h97a` to `h97e` | holdout: never looked at, one run per finished version |

They lie in `data/samples/`. The whole-game figures are a stratified estimate over the size classes with a 95 % interval (`rcbench.py table`).
Other projects compiled with the same compiler (`rc/rcext.py`, measured with `scripts/firstx.py`, 11 projects: Bullet, Ogre, Recast, AngelScript, Irrlicht, Newton, Box2D, Squirrel, Assimp, CEGUI, Torque3D) show whether a rule holds outside the game.

## Working with several agents

`python rc/rccopy.py make NAME` gives an agent a complete copy (`agents/NAME/rc`, scripts in `run`, the unchanged modules in `base`). Each agent gets one area of the compiler, the text of `agents/BRIEF.md` and an example
list of its own. Before and after is measured inside the copy (`RC_CODE=base` runs a script with the unchanged modules). `rccopy.py apply NAME` merges, `take NAME` accepts the resolved files. After each merge:
`scripts/dupes.py`, the agent's examples, then one first-text run for all merges together.

Discussions with other models (Codex, Gemini) were most useful as attacks on an idea before it was built: each side has to say what would prove the idea wrong.
