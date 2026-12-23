extern "C" void* memset(void*, int, unsigned __int64);
#pragma intrinsic(memset)
struct I { int a; }; struct C1 { char a; }; struct IB { int a:3; int b:5; }; struct Id { Id():a(0){} int a; }; struct F1{ float f; };
extern void h(void*); typedef __int64 s8; struct T2 { char a,b,c,d; }; struct B4 { bool a; };
void m1(char* p){ h(p); *(I*)(p+0x160) = I(); }
void m2(char* p){ h(p); I z={0}; *(I*)(p+0x160) = z; }
void m3(char* p){ h(p); memset(p+0x160,0,4); }
void m4(char* p){ h(p); *(Id*)(p+0x160) = Id(); }
void m5(char* p){ h(p); T2* t=(T2*)(p+0x160); t->a=0; t->b=0; t->c=0; t->d=0; }
void m6(char* p){ h(p); *(float*)(p+0x160) = 0; }
void m7(char* p){ h(p); IB* t=(IB*)(p+0x160); t->a=0; t->b=0; }
void m8(char* p){ h(p); IB z={0,0}; *(IB*)(p+0x160)=z; }
extern void h2(void*, void*);
void n1(char* p){ C1 z={0}; h2(p,&z); }
void n2(char* p){ C1 z=C1(); h2(p,&z); }
void n3(char* p){ char z; memset(&z,0,1); h2(p,&z); }
void n4(char* p){ I z=I(); h2(p,&z); }
void n5(char* p){ I z={0}; h2(p,&z); }
void n6(char* p){ int z; memset(&z,0,4); h2(p,&z); }
void n7(char* p){ B4 z=B4(); h2(p,&z); }
