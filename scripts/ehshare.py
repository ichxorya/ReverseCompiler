"""ehshare.py OUT: exact share of the functions with an exception table by the kinds of their unwind actions, projects and game (first2)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, collections
import rcext, rcpe, rceh
L = lambda f: json.load(open(in_project("runs/low/%s.json") % f))
def kinds(a):
    x = rceh.info(a)
    return "+".join(sorted({rceh.funclet(b)[0] if b else "none" for t, b in x["states"]})) if x else "unread"
T = collections.defaultdict(lambda: [0, 0, 0, 0, []]); cur = None
for r in sorted(L(sys.argv[1])):
    p, a = r[0].split(":"); a = int(a, 16)
    if p != cur: rcext.use(p); cur = p
    if rcpe.has_cxx_eh(a): t = T[kinds(a)]; t[0] += 1; t[1] += r[2] == 0; t[4].append(r[0])
rcext.use(None)
for r in L("first2"):
    a = int(r[0], 16)
    if rcpe.has_cxx_eh(a): t = T[kinds(a)]; t[2] += 1; t[3] += r[2] == 0
for k, t in sorted(T.items(), key=lambda x: -x[1][0]): print("%-24s projects %3d exact %3d | game %3d exact %3d  %s" % (k, t[0], t[1], t[2], t[3], " ".join(t[4][:3])))
