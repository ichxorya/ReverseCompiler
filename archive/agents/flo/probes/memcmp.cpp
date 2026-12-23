#include <string.h>
extern "C" int g(int);
struct S { int a, b, c, d; };
int c1(const char* a, const char* b) { return memcmp(a, b, 1) == 0 ? g(1) : 0; }
int c2(const char* a, const char* b) { return memcmp(a, b, 2) == 0 ? g(1) : 0; }
int c3(const char* a, const char* b) { return memcmp(a, b, 3) == 0 ? g(1) : 0; }
int c4(const char* a, const char* b) { return memcmp(a, b, 4) == 0 ? g(1) : 0; }
int c5(const char* a, const char* b) { return memcmp(a, b, 5) == 0 ? g(1) : 0; }
int c6(const char* a, const char* b) { return memcmp(a, b, 6) != 0 ? g(1) : 0; }
int c7(const char* a, const char* b) { return memcmp(a, b, 7) == 0 ? g(1) : 0; }
int c8(const char* a, const char* b) { return memcmp(a, b, 8) == 0 ? g(1) : 0; }
int c9(const char* a, const char* b) { return memcmp(a, b, 9) == 0 ? g(1) : 0; }
int c12(const char* a, const char* b) { return memcmp(a, b, 12) == 0 ? g(1) : 0; }
int c16(const char* a, const char* b) { return memcmp(a, b, 16) == 0 ? g(1) : 0; }
int v1(const char* a, const char* b) { return memcmp(a, b, 1); }
int v4(const char* a, const char* b) { return memcmp(a, b, 4); }
int p1(const char* a, const char* b) { return *a == *b ? g(1) : 0; }
int p4(const int* a, const int* b) { return *a == *b ? g(1) : 0; }
int w4(const S* a, const S* b) { return a->b == b->b ? g(1) : 0; }
