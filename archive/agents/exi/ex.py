"""ex.py: from low/startax.json, functions where exit=tail (start) against exit='' differ in exactness"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import json, collections
R = json.load(open(in_project("runs/low/startax.json")))
A=[];B=[];both=0;n=0;F=[0,0]
for a,s,d in R:
    if "exit=tail" not in d: continue
    n+=1; t=d.get(""); o=d["exit=tail"]
    if t==0 and o==0: both+=1
    elif t==0: A.append((s,a,o))
    elif o==0: B.append((s,a,t))
    else: F[0]+=t<o; F[1]+=o<t
print(n,"both",both,"tail only",len(A),"sep only",len(B),"neither, tail fewer / sep fewer",F)
A.sort();B.sort()
print("TAIL", " ".join("%s:%d"%(a,o) for s,a,o in A[::3][:45])); print("SEP"," ".join("%s:%d"%(a,o) for s,a,o in B[:60]))
json.dump([A,B],open(in_project("runs/low/exi_ab.json"),"w"))
