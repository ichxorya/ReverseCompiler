typedef int s4; typedef __int64 s8; typedef float f4;
struct V3 { f4 x, y, z; };
struct W3 { f4 x, y, z; W3() {} W3(f4 a, f4 b, f4 c) : x(a), y(b), z(c) {} };
struct Q { s8 a, b; };
struct R { s8 a; s4 b; };
extern "C" {
void ptr_direct(V3* r, const V3* a, const V3* b) { r->x = a->x + b->x; r->y = a->y + b->y; r->z = a->z + b->z; }
V3 val_named(const V3* a, const V3* b) { V3 r; r.x = a->x + b->x; r.y = a->y + b->y; r.z = a->z + b->z; return r; }
W3 val_ctor(const W3* a, const W3* b) { return W3(a->x + b->x, a->y + b->y, a->z + b->z); }
W3 val_cnamed(const W3* a, const W3* b) { W3 r; r.x = a->x + b->x; r.y = a->y + b->y; r.z = a->z + b->z; return r; }
V3 val_agg(const V3* a, const V3* b) { V3 r = { a->x + b->x, a->y + b->y, a->z + b->z }; return r; }
void ptr_build(V3* p, const V3* a, const V3* b) { V3 r; r.x = a->x + b->x; r.y = a->y + b->y; r.z = a->z + b->z; *p = r; }
void ptr_ctor(W3* p, const W3* a, const W3* b) { *p = W3(a->x + b->x, a->y + b->y, a->z + b->z); }
void ptr_vals(V3* r, const V3* a, const V3* b) { f4 x = a->x + b->x, y = a->y + b->y, z = a->z + b->z; r->x = x; r->y = y; r->z = z; }
V3* ptr_ret(V3* p, const V3* a, const V3* b) { V3 r; r.x = a->x + b->x; r.y = a->y + b->y; r.z = a->z + b->z; *p = r; return p; }
Q q_val(const Q* a, const Q* b) { Q r; r.a = a->a + b->a; r.b = a->b + b->b; return r; }
Q q_copy(const Q* a) { return *a; }
R r_val(const R* a, const R* b) { R r; r.a = a->a + b->a; r.b = a->b + b->b; return r; }
V3 v_copy(const V3* a) { return *a; }
}
