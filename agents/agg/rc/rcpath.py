"""rcpath: the one place that knows where things lie (all other modules ask it).

  ROOT        the project folder (also when this file belongs to a working copy, agents/NAME/rc)
  in_project("x/y")  absolute path of a path relative to the project, as a string with forward slashes
  IMAGE       the game's exe the bytes are read from (environment variable RC_IMAGE names another one)

Folders: rc/ code, scripts/ measuring and looking, agents/ working copies, data/ inputs of the reader, docs/, runs/ results and caches,
local/ everything that belongs to others and must never be published (game, compiler, checker, decompiled compiler, known sources).
Importing this module also tells the checker's modules (local/f4check) where the compiler and the game are."""
import os
from pathlib import Path

_UP = Path(__file__).resolve().parents
ROOT = _UP[3] if _UP[2].name == "agents" else _UP[1]          # a working copy lies in agents/NAME/rc
IMAGE = Path(os.environ.get("RC_IMAGE") or ROOT / "local" / "game" / "Fallout4_1_10_163.exe")


def in_project(rel=""):
    return ROOT.as_posix() + "/" + rel


os.makedirs(ROOT / "runs" / "low", exist_ok=True)
for _k, _v in (("F4_MSVC_ROOT", ROOT / "local" / "vs2012"), ("F4CHECK_IMAGE", IMAGE), ("F4CHECK_INDEX", ROOT / "local" / "f4check" / "function_index.json"),
               ("F4CHECK_SYMBOLS", ROOT / "local" / "f4check" / "f4decomp_symbols.json")):
    os.environ.setdefault(_k, str(_v))
