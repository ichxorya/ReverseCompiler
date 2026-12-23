struct S { long long* a; long long** b; };
int ext(int);
bool f1(S* s) { return *s->a == 0; }
bool g1(S* s) { return *s->a == 0 ? true : false; }
bool f2(S* s) { return s->a == 0; }
bool g2(S* s) { return s->a == 0 ? true : false; }
bool f3(int x) { return ext(x) == 1; }
bool g3(int x) { return ext(x) == 1 ? true : false; }
bool h3(int x) { if (ext(x) == 1) return true; return false; }
bool f4(int x) { int v; while ((v = ext(x)) == 0) ext(3); return v == 1; }
bool g4(int x) { int v; while ((v = ext(x)) == 0) ext(3); return v == 1 ? true : false; }
bool f5(int* p) { return p[0] == p[1]; }
bool g5(int* p) { return p[0] == p[1] ? true : false; }
int f6(int* p) { return p[0] == p[1]; }
int g6(int* p) { return p[0] == p[1] ? 1 : 0; }
int f7(int* p) { return p[0] == 4; }
int g7(int* p) { return p[0] == 4 ? 1 : 0; }
bool f8(int* p) { return p[0] != p[1]; }
bool g8(int* p) { return p[0] != p[1] ? true : false; }
bool h8(int* p) { return p[0] == p[1] ? false : true; }
bool f9(S* s, long long* v) { if (v) *s->b = v; return *s->b == 0; }
bool g9(S* s, long long* v) { if (v) *s->b = v; return *s->b == 0 ? true : false; }
bool fa(float* p) { return p[0] < p[1]; }
bool ga(float* p) { return p[0] < p[1] ? true : false; }
bool fb(S* s) { return (*s->b)[2] < 5; }
bool gb(S* s) { return (*s->b)[2] < 5 ? true : false; }
