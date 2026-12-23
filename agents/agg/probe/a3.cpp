#include <xmmintrin.h>
typedef signed char s1; typedef short s2; typedef int s4; typedef unsigned int u4; typedef __int64 s8; typedef float f4;
struct F3 { f4 x, y, z; };
struct F2 { f4 x, y; };
struct F4 { f4 x, y, z, w; };
struct I2 { s4 x, y; };
struct I3 { s4 x, y, z; };
struct L2 { s8 x, y; };
struct L3 { s8 x, y, z; };
struct LI { s8 x; s4 y; };
struct K8 { s8 x; };
extern "C" {
s8 h(s8);
void g(void*);
void loc_l3(L3* a, s8 x, s8 y, s8 z) { L3 t; t.x = x; t.y = y; t.z = z; *a = t; }
void loc_l3c(L3* a, s8 x, s8 y, s8 z) { L3 t; t.x = x; t.y = y; t.z = z; L3* p = (L3*)h(1); *p = t; }
void val_l3c(L3* a, s8 x, s8 y, s8 z) { L3* p = (L3*)h(1); p->x = x; p->y = y; p->z = z; }
void loc_li(LI* a, s8 x, s4 y) { LI t; t.x = x; t.y = y; *a = t; }
void loc_li2(LI* a, LI* b) { LI t; t.x = b->x; t.y = b->y; *a = t; }
void loc_i3(I3* a, s4 x, s4 y, s4 z) { I3 t; t.x = x; t.y = y; t.z = z; *a = t; }
void loc_f3(F3* a, f4 x, f4 y, f4 z) { F3 t; t.x = x; t.y = y; t.z = z; *a = t; }
void loc_f3m(F3* a, F3* b, F3* c) { F3 t; t.x = b->x + c->x; t.y = b->y + c->y; t.z = b->z + c->z; *a = t; }
void val_f3m(F3* a, F3* b, F3* c) { f4 x = b->x + c->x; f4 y = b->y + c->y; f4 z = b->z + c->z; a->x = x; a->y = y; a->z = z; }
void loc_f3mf(F3* a, F3* b, F3* c) { F3 t; t.x = b->x + c->x; t.y = b->y + c->y; t.z = b->z + c->z; a->x = t.x; a->y = t.y; a->z = t.z; }
void loc_f2m(F2* a, F2* b, F2* c) { F2 t; t.x = b->x + c->x; t.y = b->y + c->y; *a = t; }
void loc_i2m(I2* a, I2* b, I2* c) { I2 t; t.x = b->x + c->x; t.y = b->y + c->y; *a = t; }
void loc_k8(K8* a, s8 x) { K8 t; t.x = x; *a = t; }
void swap_l2(L2* a, L2* b) { L2 t = *a; *a = *b; *b = t; }
void swap_f3(F3* a, F3* b) { F3 t = *a; *a = *b; *b = t; }
void swap_f3v(F3* a, F3* b) { f4 x = a->x, y = a->y, z = a->z; *a = *b; b->x = x; b->y = y; b->z = z; }
void use_l2(L2* a, L2* b) { *a = *b; h(a->y); }
void use_l2f(L2* a, L2* b) { a->x = b->x; a->y = b->y; h(a->y); }
void two_f3(F3* a, F3* b, F3* c) { F3 t = *b; F3 u = *c; a[0] = t; a[1] = u; }
void loc_get(F3* a, F3* b) { F3 t = *b; a->x = t.x + 1.0f; a->y = t.y; a->z = t.z; }
}
