struct Tag {}; struct Pair { int a, b; };
int  g1(char* p){ return *p == 0; }
bool g2(char* p){ return *p == 0; }
extern char h(void*); extern void h2(void*, Tag*); extern void h3(Pair*);
int  g3(char** p){ **p = h(p); return **p == 0; }
bool g4(char** p){ **p = h(p); return **p == 0; }
int  g5(float a, float b){ return a >= b; }
void g6(int* p){ h(p); p[2]=0; p[3]=0; }
void g7(Pair* p){ h(p); Pair z={0,0}; p[1]=z; }
void g8(char* p){ h(p); Tag t = Tag(); h2(p,&t); }
void g9(char* p){ h(p); char t = 0; h2(p,(Tag*)&t); }
struct Q { void* o; int t; };
extern void h4(void*);
void g10(char* p){ void* q = p[26]==65 ? p : 0; if (q) h4(p); }
void g11(char* p){ void* q = 0; if (p[26]==65) q = p; if (q) h4(p); }
static inline char* as(char* p){ return p[26]==65 ? p : 0; }
static inline char* as2(char* p){ if (p[26]==65) return p; return 0; }
void g12(char* p){ if (as(p)) h4(p); }
void g13(char* p){ if (as2(p)) h4(p); }
