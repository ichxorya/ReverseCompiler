"""compiled probes for the threaded-test conditions: python thrprobe.py NAME...  (no names: all)"""
import sys, re
import rccl, rcbench, rccmp, rcdec

d = rcdec.Dec("0x141b0bf50")
G = rccmp.game(d.va, d.fn.size)
FLAGS = rcbench.flag_sets_of("0x141b0bf50", G)[0]

HDR = r'''
extern "C" void f1(); extern "C" void f2(); extern "C" void f3(void*); extern "C" void* alloc();
extern "C" int g; extern "C" void* gp;
struct S { void* p; int x; int y; };
'''
P = {}
# 1 register parameter tested twice; the inner test's false edge reaches the second test with nothing between
P["reg"] = r'''extern "C" void T(int a, void* b) {
  if (a) { f1(); if (b) { f3(b); } }
  if (b) { f2(); }
}'''
# 2 the same on a member read through a pointer (memory operand), no store / call between on the false edge
P["mem"] = r'''extern "C" void T(S* s, int a) {
  if (a) { if (s->p) { s->x = 1; } }
  if (s->p) { s->y = 2; }
}'''
# 3 memory, the inner test reads a local copy of the member
P["memcopy"] = r'''extern "C" void T(S* s, int a) {
  if (a) { void* q = s->p; if (q) { s->x = 1; } }
  if (s->p) { s->y = 2; }
}'''
# 4 register variable, a call between the inner test and the second test (on the false edge)
P["regcall"] = r'''extern "C" void T(int a, void* b) {
  if (a) { if (b) { f3(b); } f1(); }
  if (b) { f2(); }
}'''
# 5 memory, a call between
P["memcall"] = r'''extern "C" void T(S* s, int a) {
  if (a) { if (s->p) { s->x = 1; } f1(); }
  if (s->p) { s->y = 2; }
}'''
# 6 register variable, a store to a global between
P["regstore"] = r'''extern "C" void T(int a, void* b) {
  if (a) { if (b) { f3(b); } g = 5; }
  if (b) { f2(); }
}'''
# 7 the 0x141b0bf50 shape: member assigned from a call, tested, then tested again after init stores
P["alloc"] = r'''extern "C" bool T(S* s, S* v) {
  bool r = false;
  if (s->p == 0) { s->p = alloc(); if (s->p != 0) { ((S*)s->p)->p = s->p; } }
  if (s->p != 0) { S* n = (S*)alloc(); if (n != 0) { n->p = s->p; r = true; } }
  return r;
}'''
# 8 as 7 without the init store (nothing on the path between the two tests)
P["alloc0"] = r'''extern "C" bool T(S* s) {
  bool r = false;
  if (s->p == 0) { s->p = alloc(); }
  if (s->p != 0) { S* n = (S*)alloc(); if (n != 0) { n->p = s->p; r = true; } }
  return r;
}'''
# 9 local result variable compared after a constant assignment (constant compare after copy propagation)
P["flag"] = r'''extern "C" void T(int a, int b) {
  int r = 0;
  if (a) { f1(); if (b) { r = 1; } }
  if (r) { f2(); }
}'''
# 10 swapped operands and an inverse condition on a register
P["swap"] = r'''extern "C" void T(int a, int b, int c) {
  if (a) { f1(); if (b < c) { f3(0); } }
  if (c > b) { f2(); }
}'''
# 11 register, an arithmetic statement on the false path between (the bypassed block holds an instruction)
P["regarith"] = r'''extern "C" int T(int a, void* b, int k) {
  int z = 0;
  if (a) { f1(); if (b) { f3(b); } else { z = k * 3; } }
  if (b) { f2(); }
  return z;
}'''
# 12 register fact, the else block (single predecessor: the inner test's false edge) holds a call
P["regelsecall"] = r'''extern "C" void T(int a, void* b) {
  if (a) { f1(); if (b) { f3(b); } else { f1(); } }
  if (b) { f2(); }
}'''
# 13 memory fact, the else block holds a call (kills a fact held in memory)
P["memelsecall"] = r'''extern "C" void T(S* s, int a) {
  if (a) { if (s->p) { s->x = 1; } else { f1(); } }
  if (s->p) { s->y = 2; }
}'''
# 14 memory fact, the else block stores to another field of the same object (no alias)
P["memelsefield"] = r'''extern "C" void T(S* s, int a) {
  if (a) { if (s->p) { s->x = 1; } else { s->y = 7; } }
  if (s->p) { s->y = 2; }
}'''
# 15 memory fact, the else block stores through an unknown pointer (may alias)
P["memelsealias"] = r'''extern "C" void T(S* s, int a, int* q) {
  if (a) { if (s->p) { s->x = 1; } else { *q = 7; } }
  if (s->p) { s->y = 2; }
}'''
# 16 memory fact, the else block stores to a global int (type differs from the pointer member)
P["memelseglob"] = r'''extern "C" void T(S* s, int a) {
  if (a) { if (s->p) { s->x = 1; } else { g = 7; } }
  if (s->p) { s->y = 2; }
}'''
# 17 register fact, the variable is reassigned in the else block (the fact dies)
P["regelseredef"] = r'''extern "C" void T(int a, void* b) {
  if (a) { f1(); if (b) { f3(b); } else { b = gp; } }
  if (b) { f2(); }
}'''
# 18 address taken: the tested local's address escapes before, a call in the else block
P["addrtaken"] = r'''extern "C" void f4(int*); extern "C" void T(int a, int b) {
  int v = b; f4(&v);
  if (a) { if (v) { f1(); } else { f2(); } }
  if (v) { f3(0); }
}'''
# 19 address taken, no call in the else block
P["addrtaken0"] = r'''extern "C" void f4(int*); extern "C" void T(int a, int b) {
  int v = b; f4(&v);
  if (a) { if (v) { f1(); } else { g = 3; } }
  if (v) { f3(0); }
}'''
# 20 tail merge: the same constant assignment in two else parts of different nesting
P["tailk"] = r'''extern "C" void T(S* s, int a, int b) {
  unsigned char r;
  if (a) { f1(); if (b) { r = 1; } else { r = 0; } } else { r = 0; }
  s->x = r;
}'''
# 21 tail merge: the same call in two else parts
P["tailcall"] = r'''extern "C" void T(S* s, int a, int b) {
  if (a) { f1(); if (b) { s->x = 1; } else { f2(); } } else { f2(); }
  s->y = 3;
}'''
# 22 short circuit with a call in the second condition, fail block entered by fall-through
P["scall"] = r'''extern "C" unsigned char h(void*); extern "C" void T(S* s, int a) {
  unsigned char r = 1;
  if (a == 0 || h(s->p) == 0) { r = 0; }
  s->x = r;
}'''
names = sys.argv[1:] or list(P)
print("flags", FLAGS)
for n in names:
    r = rccl.compile_text(HDR + P[n], FLAGS)
    f = rccl.pick(r["funcs"], "T")
    print("==", n, "rc", r["rc"])
    if f is None:
        print(r["out"][-600:])
        continue
    for x in r["funcs"][f]["ins"]:
        print("    %-10s %s" % ((x.label + ":") if x.label else "", x.text))
