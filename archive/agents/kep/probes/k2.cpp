typedef __int64 s8; typedef void* P;
extern "C" { void c1(s8); void c2(s8); s8 c3(s8,s8); }
s8 h1(P a0, s8 a1) { c1((s8)a0 + 1680); c3(a1, (s8)a0 + 288); c2((s8)a0 + 1680); return a1; }
s8 h2(P a0, s8 a1) { P v = (P)((s8)a0 + 288); c1((s8)a0 + 1680); c3(a1, (s8)v); c2((s8)a0 + 1680); return a1; }
