typedef long long s8;
struct M { char pad[192]; int x[16]; s8 y; };
extern "C" s8 g(s8); extern "C" s8 f1(s8); extern "C" char* f3(int*); extern "C" char* f4(int*, int); extern char D;
extern "C" void t7(M* m, s8 a) { f1(a); g(m->y); int* p = &m->x[0]; char* r = f3(p); if (r) r[7] = p[7] - p[8] == 0; }
extern "C" void t8(M* m, s8 a) { int* p = &m->x[0]; f1(a); g(m->y); char* r = f3(p); if (r) r[7] = p[7] - p[8] == 0; }
extern "C" void u7(M* m, s8 a) { f1(a); g(m->y); int* p = &m->x[0]; char* r = f3(p); if (r) { char v; if (D == 0 && p[7] - p[8] == 0) v = 1; else v = 0; r[7] = v; } }
extern "C" void u8(M* m, s8 a) { int* p = &m->x[0]; f1(a); g(m->y); char* r = f3(p); if (r) { char v; if (D == 0 && p[7] - p[8] == 0) v = 1; else v = 0; r[7] = v; } }
extern "C" void v7(M* m, s8 a) { f1(a); g(m->y); int* p = &m->x[0]; char* r = f4(p, 1); if (r) { char v; if (D == 0 && p[7] - p[8] == 0) v = 1; else v = 0; r[7] = v; } }
extern "C" void x7(M* m, s8 a) { int* p = &m->x[0]; char* r = f3(p); if (r) { char v; if (D == 0 && p[7] - p[8] == 0) v = 1; else v = 0; r[7] = v; } g(m->y); }
extern "C" void x8(M* m, s8 a) { f1(a); int* p = &m->x[0]; char* r = f3(p); if (r) { char v; if (D == 0 && p[7] - p[8] == 0) v = 1; else v = 0; r[7] = v; } g(m->y); }
