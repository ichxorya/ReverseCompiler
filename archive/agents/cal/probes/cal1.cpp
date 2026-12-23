typedef long long s8; typedef void* P;
extern "C" long _InterlockedIncrement(long volatile*); extern "C" long _InterlockedDecrement(long volatile*);
#pragma intrinsic(_InterlockedIncrement,_InterlockedDecrement)
struct O { void* vt; long n; s8 a, b, c, d; };
struct M { char pad[192]; s8 x[16]; };
extern "C" void del(O*); extern "C" s8 g(s8); extern "C" s8 f1(s8); extern "C" s8 f2(s8*, s8); extern "C" int h2(s8, int);
extern "C" void use(s8*); extern "C" P mk1(s8*); extern "C" P mk2(s8*, s8*); extern "C" void cp(s8, s8); extern "C" int q3(s8, s8, s8);
extern "C" void n1(O** p) { O* v = *p; if (v) { if (_InterlockedDecrement(&v->n) == 0) { if (v) del(v); } } g(1); }
extern "C" void n2(O** p) { O* v = *p; if (v) { O* w = *p; if (_InterlockedDecrement(&v->n) == 0) { if (w) del(w); } } g(1); }
extern "C" void n3(O** p) { O* v = *p; if (*p) { if (_InterlockedDecrement(&v->n) == 0) { if (v) del(v); } } g(1); }
extern "C" void n4(O** p) { O* v = *p; if (v) { O* w = v; if (_InterlockedDecrement(&v->n) == 0) { if (w) del(w); } } g(1); }
extern "C" void n5(O** p) { O* v = *p; if (v) { if (_InterlockedDecrement(&v->n) == 0) { O* w = *p; if (w) del(w); } } g(1); }
extern "C" s8 t1(M* m, s8 a) { f1(a); s8* p = &m->x[0]; s8 r = f2(p, 0); if (r) return p[7] - p[8]; return 0; }
extern "C" s8 t2(M* m, s8 a) { s8* p = &m->x[0]; f1(a); s8 r = f2(p, 0); if (r) return p[7] - p[8]; return 0; }
extern "C" s8 t3(M* m, s8 a) { f1(a); s8 r = f2(&m->x[0], 0); if (r) return m->x[7] - m->x[8]; return 0; }
extern "C" int w1(s8 a, int c) { int v; if (c) v = 5; else v = 9; if (h2(a, v)) return 3; return 4; }
extern "C" int w2(s8 a, int c) { int r; if (c) r = h2(a, 5); else r = h2(a, 9); if (r) return 3; return 4; }
extern "C" int w3(s8 a, int c) { if (h2(a, c ? 5 : 9)) return 3; return 4; }
extern "C" int w4(s8 a, int c, int* q) { int v; if (c) v = q[1]; else v = q[2]; if (h2(a, v)) return 3; return 4; }
extern "C" int w5(s8 a, int c, int* q) { int r; if (c) r = h2(a, q[1]); else r = h2(a, q[2]); if (r) return 3; return 4; }
extern "C" void s1(O* o, int a, int b) { if (a == 0 && b == 0) *(char*)&o->a = 1; else *(char*)&o->a = 0; }
extern "C" void s2(O* o, int a, int b) { char v; if (a == 0 && b == 0) v = 1; else v = 0; *(char*)&o->a = v; }
extern "C" void s3(O* o, int a, int b) { *(char*)&o->a = a == 0 && b == 0; }
extern "C" void i1(s8 a) { s8 v; if (a) { use(&v); g(v); } }
extern "C" void i2(s8 a) { if (a) { s8 v; use(&v); g(v); } }
extern "C" void i3(s8 a) { if (a) { { s8 v; use(&v); } g(a); } }
extern "C" void i4(s8 a) { s8 v; if (a) { use(&v); g(a); } }
extern "C" void i5(s8 a) { if (a) { s8 v; use(&v); g(v); } else g(3); }
extern "C" P a1(s8* d, s8* s) { P r = mk1(d); if (r) cp((s8)r, (s8)s); return r; }
extern "C" P a2(s8* d, s8* s) { P r = mk2(d, s); if (r) cp((s8)r, (s8)s); return r; }
extern "C" int c1(s8* o, s8 a) { if (a && q3(a, o[3], o[4])) return 1; return 0; }
extern "C" int c2(s8* o, s8 a) { s8 v; if (a && (v = o[3], q3(a, v, o[4]))) return 1; return 0; }
extern "C" int c3(s8* o, s8 a) { s8 v; if (a && (v = o[4], q3(a, o[3], v))) return 1; return 0; }
