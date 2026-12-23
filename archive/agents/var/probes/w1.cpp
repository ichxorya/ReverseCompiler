extern "C" unsigned char a1(int* p) { return (unsigned char)(p[0] == p[1]); }
extern "C" unsigned char a3(int* p) { return p[0] == p[1] ? 1 : 0; }
