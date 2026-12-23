typedef unsigned char u1; typedef signed char s1; typedef __int64 s8; typedef unsigned u4;
extern "C" u1 a1(int* p) { return (u1)(p[0] == p[1]); }
extern "C" u1 a2(int* p) { return p[0] == p[1]; }
extern "C" u1 a3(int* p) { return p[0] == p[1] ? 1 : 0; }
extern "C" u1 a4(int* p) { return (u1)(p[0] == p[1] ? 1 : 0); }
extern "C" u1 a5(int* p) { u1 r = p[0] == p[1]; return r; }
extern "C" bool a6(int* p) { return (bool)(p[0] == p[1]); }
extern "C" bool a7(int* p) { return p[0] == p[1]; }
extern "C" bool a8(int* p) { bool r = p[0] == p[1]; return r; }
extern "C" bool a9(int* p) { return !(p[0] != p[1]); }
extern "C" u1 b1(int* p) { return (u1)(p[1] == 0); }
extern "C" u1 b3(int* p) { return p[1] == 0 ? 1 : 0; }
extern "C" bool b7(int* p) { return p[1] == 0; }
extern "C" bool b8(int* p) { return !p[1]; }
extern "C" bool b9(s8* p) { return p[1] != 0; }
extern "C" u1 c1(int* p) { return (u1)(p[1] == 5); }
extern "C" u1 c3(int* p) { return p[1] == 5 ? 1 : 0; }
extern "C" u1 d1(int a, int b) { return (u1)(a == b); }
extern "C" u1 d3(int a, int b) { return a == b ? 1 : 0; }
extern "C" bool e1(int* p) { return p[0] == 1 || p[0] == 7; }
extern "C" bool e2(int* p, int* q) { if (p) return p[0] == q[1]; return false; }
extern "C" u1 e3(int* p, int* q) { if (p) return p[0] == q[1] ? 1 : 0; return 0; }
extern "C" u1 e4(int* p, int* q) { if (p) return (u1)(p[0] == q[1]); return 0; }
extern "C" bool e5(int* p, int* q) { return p && p[0] == q[1]; }
extern "C" bool e6(int* p, int* q) { return p ? p[0] == q[1] : false; }
