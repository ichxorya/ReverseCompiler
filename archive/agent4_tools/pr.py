"""probe: python pr.py FILE.cpp [--flags "..."] [--only SUBSTR]
Compiles FILE with the game's compiler (default flag set = matched-sample record flags) and prints each
function's instructions (text only). Logs nothing."""
from rcpath import in_project  # noqa: E402
import sys
from pathlib import Path
R = Path(in_project(""))
sys.path.insert(0, str(R / "tools"))
sys.path.insert(0, str(R / "tools" / "rc"))
import rccl  # noqa: E402

FL = "/O2 /GS- /MD /EHsc /GR"


def main(argv):
    f = argv[0]
    flags = FL.split()
    only = None
    if "--flags" in argv:
        flags = argv[argv.index("--flags") + 1].split()
    if "--only" in argv:
        only = argv[argv.index("--only") + 1]
    r = rccl.compile_text(Path(f).read_text(encoding="utf-8"), flags + ["/w"])
    if r["rc"]:
        print("ERR", r["out"][-800:])
        return
    for k, v in r["funcs"].items():
        if only and only not in k:
            continue
        print("==", k)
        for i in v["ins"]:
            print("   ", i.text)


if __name__ == "__main__":
    main(sys.argv[1:])
