typedef long long s8; typedef void* P;
struct O { void* vt; long n; s8 a, b, c, d; };
struct M { char pad[192]; s8 x[16]; s8 y; };
extern "C" void del(O*); extern "C" s8 g(s8); extern "C" s8 f1(s8); extern "C" s8 f2(s8*, s8); extern "C" O* mk(s8);
extern "C" void use(s8*); extern "C" P mk1(s8*); extern "C" P mk2(s8*, s8*); extern "C" void cp(s8, s8); extern "C" char q3(s8, s8, s8*);
extern "C" void s4(O* z, int a, int b) { O* o = mk(1); if (o) { if (a == 0 && b == 0) *(char*)&o->a = 1; else *(char*)&o->a = 0; } }
extern "C" void s5(O* z, int a, int b) { O* o = mk(1); if (o) { char v; if (a == 0 && b == 0) v = 1; else v = 0; *(char*)&o->a = v; } }
extern "C" void s6(O* z, int a, int b) { O* o = mk(1); if (o) *(char*)&o->a = a == 0 && b == 0; }
extern "C" s8 t4(M* m, s8 a) { f1(a); g(m->y); s8* p = &m->x[0]; s8 r = f2(p, 0); if (r) return p[7] - p[8] + m->y; return 0; }
extern "C" s8 t5(M* m, s8 a) { s8* p = &m->x[0]; f1(a); g(m->y); s8 r = f2(p, 0); if (r) return p[7] - p[8] + m->y; return 0; }
extern "C" s8 t6(M* m, s8 a) { f1(a); g(m->y); s8 r = f2(&m->x[0], 0); if (r) return m->x[7] - m->x[8] + m->y; return 0; }
extern "C" P a3(s8* d, s8* s) { P r = mk1(d); if (r) { cp((s8)r, (s8)s); cp((s8)r + 8, (s8)d); } return r; }
extern "C" P a4(s8* d, s8* s) { P r = mk2(d, s); if (r) { cp((s8)r, (s8)s); cp((s8)r + 8, (s8)d); } return r; }
extern "C" void i6(s8 a, s8 b) { s8 v; if (a) { f1(a); g(b); return; } if (b) { use(&v); f1(v); } }
extern "C" void i7(s8 a, s8 b) { if (a) { f1(a); g(b); return; } if (b) { s8 v; use(&v); f1(v); } }
extern "C" void i8(s8 a, s8 b) { s8 v; if (a) { use(&v); g(b); return; } if (b) { f1(b); } }
extern "C" void i9(s8 a, s8 b) { if (a) { { s8 v; use(&v); } g(b); return; } if (b) { f1(b); } }
extern "C" bool c4(M* m, s8 a, s8 c) { M* v = *(M**)&m->pad[8]; if (v && (!q3(a, v->y, &c) || !q3(a, (*(M**)&m->pad[8])->y + 64, &c))) return false; return true; }
extern "C" bool c5(M* m, s8 a, s8 c) { s8 w; M* v = *(M**)&m->pad[8]; if (v && (!(w = v->y, q3(a, w, &c)) || !q3(a, (*(M**)&m->pad[8])->y + 64, &c))) return false; return true; }
extern "C" void j1(O* o, int a) { if (a) { f1(1); o->a = 5; o->b = 0; } else { f1(2); o->a = 6; o->b = 0; } g(7); }
extern "C" void j2(O* o, int a) { if (a) { f1(1); o->a = 5; } else { f1(2); o->a = 6; } o->b = 0; g(7); }
