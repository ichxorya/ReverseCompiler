"""Hook: puts the owner's standing reminder in front of the model, at most once every 15 minutes (owner's order 2026-12-23)."""
import json
import os
import sys
import time

EVERY = 15 * 60
TEXT = """BIG PICTURE CHECK (owner's order, every 15 minutes): do not get sidetracked by targeted fixes, stay focused on the big picture.
The goal is a working reverse compiler: machine code back to the candidate sources by walking the compiler's own decisions backwards. Does the step you are on invert a compiler routine that many functions go through? If it
chases one function, one leftover difference or a tool nicety: stop it, note it in one line in docs/STATUS.md, go on with the next step.
VERIFY IN THE COMPILER'S CODE: which routine of c2.dll makes the decision you are working on, and have you read the branch it goes through (python rc/c2read.py NAME --full; index local/c2decomp/functions.tsv)? A rule taken from
probes, result tables or statistics alone is not verified: open the routine, correct the rule by what the code says, write routine and address next to the rule. No routine found: write "not verified in the code" next to it."""


def main():
    ev = sys.argv[1] if len(sys.argv) > 1 else "PostToolUse"
    try:
        sys.stdin.read()
    except Exception:  # noqa: BLE001
        pass
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "big_picture.last")
    if os.path.exists(p) and time.time() - os.path.getmtime(p) < EVERY:
        return
    open(p, "w").close()
    print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": TEXT}}))


if __name__ == "__main__":
    main()
