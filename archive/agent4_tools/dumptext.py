"""python dumptext.py RCDIR OUT.json SAMPLES...: canonical text of every sample function with the reader in RCDIR"""
from rcpath import in_project  # noqa: E402
import sys, json
rcdir, out = sys.argv[1], sys.argv[2]
sys.path[:0] = [in_project("rc"), rcdir]
import rcdec
res = {}
for s in sys.argv[3:]:
    for a in open(in_project("data/samples/sample_%s.txt") % s).read().split():
        try:
            res[a] = rcdec.decompile(a, {})[0]
        except Exception as e:  # noqa: BLE001
            res[a] = "ERR %s" % type(e).__name__
json.dump(res, open(out, "w"))
print(len(res))
