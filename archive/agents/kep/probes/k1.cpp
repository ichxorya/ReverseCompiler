typedef __int64 s8; typedef int s4; typedef char s1; typedef char* P;
extern "C" { void c1(s8); void c2(s8); void c0(); extern s8 g; }
// 1 full expressions
s8 f01(P a) { c1((s8)a + 8); c2((s8)a + 24); return (s8)a; }
// 2 pointer, two address uses
s8 f02(P a) { P p = a + 8; c1((s8)p); c2((s8)p + 16); return (s8)a; }
// 3 pointer, plain twice
s8 f03(P a) { P p = a + 8; c1((s8)p); c2((s8)p); return (s8)a; }
// 4 full, plain twice
s8 f04(P a) { c1((s8)a + 8); c2((s8)a + 8); return (s8)a; }
// 5 memory uses only, across a call
s8 f05(P a) { P p = a + 8; *(s4*)p = 0; c0(); *(s4*)(p + 4) = 1; return (s8)a; }
// 6 address then memory
s8 f06(P a) { P p = a + 8; c1((s8)p); *(s4*)(p + 4) = 1; return (s8)a; }
// 7 three
s8 f07(P a) { P p = a + 8; c1((s8)p); c2((s8)p + 16); c1((s8)p + 24); return (s8)a; }
// 8 value use (store of p)
s8 f08(P a) { P p = a + 8; c1((s8)p); g = (s8)p; return (s8)a; }
// 9 full, value use
s8 f09(P a) { c1((s8)a + 8); g = (s8)a + 8; return (s8)a; }
// 10 single use behind a call
s8 f10(P a) { P p = a + 8; c0(); c1((s8)p); return (s8)a; }
// 11 inline member functions
struct B { s4 x, y; B() { c1((s8)this); x = 0; } }; struct A { s8 v; B b; B b2; A() { } };
inline void* operator new(size_t, void* p) { return p; }
s8 f11(A* a) { new ((void*)a) A; return (s8)a; }
A* f12(A* a) { a->b.B::x = 3; return a; }
