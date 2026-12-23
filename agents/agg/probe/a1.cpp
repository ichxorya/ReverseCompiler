#include <xmmintrin.h>
typedef signed char s1; typedef short s2; typedef int s4; typedef __int64 s8; typedef float f4;
struct F3 { f4 x, y, z; };
struct F4 { f4 x, y, z, w; };
struct I3 { s4 x, y, z; };
struct L3 { s8 x, y, z; };
struct K8 { s8 x; };
struct M4 { __m128 m[4]; };
struct M1 { __m128 m; };
struct Fc { f4 x, y, z; Fc(const Fc& o) : x(o.x), y(o.y), z(o.z) {} void operator=(const Fc& o) { x = o.x; y = o.y; z = o.z; } };
extern "C" {
void g(void*);
void f3_struct(F3* a, F3* b) { *a = *b; }
void f3_fields(F3* a, F3* b) { a->x = b->x; a->y = b->y; a->z = b->z; }
void f3_ctor(Fc* a, Fc* b) { *a = *b; }
void f3_temp(F3* a, F3* b) { F3 t = *b; *a = t; }
void f3_ftemp(F3* a, F3* b) { f4 x = b->x, y = b->y, z = b->z; a->x = x; a->y = y; a->z = z; }
void f3_local(F3* b) { F3 t = *b; g(&t); }
void f3_localf(F3* b) { F3 t; t.x = b->x; t.y = b->y; t.z = b->z; g(&t); }
void f3_int(F3* a, F3* b) { *(s4*)&a->x = *(s4*)&b->x; *(s4*)&a->y = *(s4*)&b->y; *(s4*)&a->z = *(s4*)&b->z; }
void f4_struct(F4* a, F4* b) { *a = *b; }
void i3_struct(I3* a, I3* b) { *a = *b; }
void i3_fields(I3* a, I3* b) { a->x = b->x; a->y = b->y; a->z = b->z; }
void l3_struct(L3* a, L3* b) { *a = *b; }
void l3_fields(L3* a, L3* b) { a->x = b->x; a->y = b->y; a->z = b->z; }
void k8_struct(K8* a, K8* b) { *a = *b; }
void m1_struct(M1* a, M1* b) { *a = *b; }
void m1_val(M1* a, M1* b) { a->m = b->m; }
void m1_intr(M1* a, M1* b) { _mm_store_ps((f4*)a, _mm_load_ps((f4*)b)); }
void m4_struct(M4* a, M4* b) { *a = *b; }
void m4_vals(M4* a, M4* b) { a->m[0] = b->m[0]; a->m[1] = b->m[1]; a->m[2] = b->m[2]; a->m[3] = b->m[3]; }
void m4_intr(M4* a, M4* b) { _mm_store_ps((f4*)&a->m[0], _mm_load_ps((f4*)&b->m[0])); _mm_store_ps((f4*)&a->m[1], _mm_load_ps((f4*)&b->m[1])); _mm_store_ps((f4*)&a->m[2], _mm_load_ps((f4*)&b->m[2])); _mm_store_ps((f4*)&a->m[3], _mm_load_ps((f4*)&b->m[3])); }
void m4_mix(M4* a, M4* b) { a->m[0] = _mm_load_ps((f4*)&b->m[0]); a->m[1] = _mm_load_ps((f4*)&b->m[1]); _mm_store_ps((f4*)&a->m[2], b->m[2]); _mm_store_ps((f4*)&a->m[3], b->m[3]); }
}
