#include <xmmintrin.h>
typedef float f4;
struct M4 { __m128 m[4]; };
extern "C" {
void m4_vals(M4* a, M4* b) { a->m[0] = b->m[0]; a->m[1] = b->m[1]; a->m[2] = b->m[2]; a->m[3] = b->m[3]; }
void m4_intr(M4* a, M4* b) { _mm_store_ps((f4*)&a->m[0], _mm_load_ps((f4*)&b->m[0])); _mm_store_ps((f4*)&a->m[1], _mm_load_ps((f4*)&b->m[1])); _mm_store_ps((f4*)&a->m[2], _mm_load_ps((f4*)&b->m[2])); _mm_store_ps((f4*)&a->m[3], _mm_load_ps((f4*)&b->m[3])); }
}
