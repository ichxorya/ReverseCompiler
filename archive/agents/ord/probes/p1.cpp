typedef unsigned u4; typedef long long s8; typedef unsigned long long u8;
struct It { s8 a, b; }; struct Arr { It* p; int cap; u4 n; };
extern "C" u4 g(void*); extern "C" void h(void*);
extern "C" u4 push_ret(Arr* a, int* x) { u4 r = g(a); a->p[r].a = *x; return r; }
extern "C" void push_void(Arr* a, int* x) { u4 r = g(a); a->p[r].a = *x; }
extern "C" u4 push_ret_early(Arr* a, int* x) { u4 r = g(a); a->p[r].a = *x; a->p[r].b = 3; return 0; }
struct N { s8 k[3]; s8 f; }; struct H { int x, y, z; u4 last; u4 mask; };
extern "C" N* last_member(H* m, N* t) { u4 k = m->mask; do { m->last = (m->last - 1) & k; } while (t[m->last].f); return &t[m->last]; }
extern "C" N* last_var(H* m, N* t) { u4 k = m->mask; u4 l = m->last; do { l = (l - 1) & k; m->last = l; } while (t[l].f); return &t[l]; }
extern "C" N* last_mix(H* m, N* t) { u4 k = m->mask; u4 l = m->last; do { l = (l - 1) & k; m->last = l; } while (t[m->last].f); return &t[m->last]; }
struct S { s8 a, b, c, d; int e, f; };
extern "C" void tie1(S* s, s8 x, s8 y) { s->a = x; s->b = y; s->c = x; s->d = y; h(s); }
extern "C" void tie2(S* s, s8 x, s8 y) { s->d = y; s->a = x; s->c = x; s->b = y; h(s); }
extern "C" void ld1(S* s, S* t) { s->a = t->a; s->e = 7; h(s); }
extern "C" void ld2(S* s, S* t) { s->e = 7; s->a = t->a; h(s); }
extern "C" S* ser0(S* s, S* o) { s8 v = (s8)&o->c; s->a = 0; s->b = v; s->c = 0; s->d = (s8)o; return s; }
extern "C" S* ser1(S* s, S* o) { s8 v = (s8)&o->c; ((volatile S*)s)->a = 0; ((volatile S*)s)->b = v; ((volatile S*)s)->c = 0; ((volatile S*)s)->d = (s8)o; return s; }
extern "C" void two1(S* s, S* t) { int q = s->e; t->a = 1; t->f = q; s->f = 5; h(s); }
extern "C" int same_base(S* s) { s->a = 0; s->b = 1; return s->e; }
extern "C" int diff_base(S* s) { S* t = (S*)&s->b; t->a = 0; t->b = 1; return s->e; }
extern "C" int idx_base(S* s, u8 i) { S* t = &s[i]; t->a = 0; t->b = 1; return t->e; }
extern "C" int two_defs(S* s, int c) { S* t = s; if (c) t = s + 3; t->a = 0; t->b = 1; return t->e; }
extern "C" int after_call(S* s) { s->a = 0; h(s); s->b = 1; return s->e; }
extern "C" int loaded_base(S** p) { (*p)->a = 0; (*p)->b = 1; return (*p)->e; }
extern "C" int loaded_var(S** p) { S* t = *p; t->a = 0; t->b = 1; return t->e; }
