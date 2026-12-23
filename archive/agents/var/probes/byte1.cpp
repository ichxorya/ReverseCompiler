struct Tag {}; struct B1 { char c; }; struct B2 { bool b; B2() : b(false) {} B2(bool x) : b(x) {} };
struct C1 { unsigned char c; };
void ft(void*, Tag); void fb(void*, B1); void f2(void*, B2); void fc(void*, C1);
void fi(void*, unsigned); void fv(void*, unsigned, bool); void f2v(void*, B2, bool); void ftv(void*, Tag, bool);
void* tag1(void* p) { ft(p, Tag()); return p; }
void* tag2(void* p) { Tag t; ft(p, t); return p; }
void* b1(void* p) { B1 b = {0}; fb(p, b); return p; }
void* b1v(void* p) { fb(p, B1()); return p; }
void* b2(void* p) { f2(p, B2()); return p; }
void* b2f(void* p) { f2(p, B2(false)); return p; }
void* b2i(void* p) { f2(p, false); return p; }
void* c1(void* p) { C1 c; c.c = 0; fc(p, c); return p; }
void  v1(void* p) { f2v(p, B2(true), true); }
void  v2(void* p) { f2v(p, true, true); }
void  v3(void* p) { bool b = true; f2v(p, b, b); }
void  v4(void* p) { ftv(p, Tag(), true); }
