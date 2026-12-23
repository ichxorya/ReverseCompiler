extern "C" void* memset(void*, int, unsigned __int64);
#pragma intrinsic(memset)
extern void h(void*); extern void h2(void*, void*);
void a1(char* p){ h(p); memset(p+8,0,8); }
void a2(char* p){ h(p); memset(p+8,0,2); }
void a3(char* p){ h(p); memset(p+8,0,12); }
void a4(char* p){ h(p); memset(p+8,0,16); }
void a5(char* p){ h(p); memset(p+8,0,3); }
void a6(char* p){ h(p); memset(p+8,0,4); *(int*)(p+32)=0; }
void a7(char* p){ h(p); *(int*)(p+32)=0; memset(p+8,0,4); }
void a8(char* p){ h(p); *(int*)(p+32)=0; *(int*)(p+64)=0; }
void a9(char* p){ h(p); *(__int64*)(p+32)=0; *(__int64*)(p+64)=0; }
void b1(char* p){ h(p); *(char*)(p+32)=0; *(char*)(p+64)=0; }
void b2(char* p){ h(p); *(char*)(p+32)=0; *(char*)(p+64)=0;  *(char*)(p+128)=0; }
void b3(char* p){ h(p); memset(p+8,0,24); }
void b4(char* p){ h(p); memset(p+8,0,4); h(p); memset(p+16,0,4);}
void b5(char* p){ h(p); *(int*)(p+0x120)=0; *(int*)(p+0x160)=0; }
void b6(char* p){ h(p); *(int*)(p+0x120)=0; *(__int64*)(p+0x160)=0; }
void b7(char* p){ h(p); *(short*)(p+0x20)=0; *(int*)(p+0x60)=0; }
void b8(char* p){ h(p); memset(p+8,1,4); }
void b9(char* p){ h(p); memset(p+8,1,1); }
void c1(char* p){ h(p); *(volatile char*)(p+8)=0; }
