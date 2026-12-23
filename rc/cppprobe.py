"""cppprobe: tiny C++ functions that each use ONE construct (statements, operators, casts, member access, calls, loops, switch, SSE
intrinsics), compiled with the game's compiler and flags -> a table to read both ways:
    construct -> machine code        what the compiler makes of each construct
    machine code -> constructs       every construct that gives exactly this code: forms the bytes cannot tell apart
No game bytes and no known sources: measurements on our own code. The notes in docs/compiler name probes by their key (`cmp|int|<|bool`).

  python rc/cppprobe.py run [--families a,b] [--batch 400] [--procs 2]      compile and append to data/probes.jsonl
  python rc/cppprobe.py stats
  python rc/cppprobe.py show TEXT                                           probes whose key contains TEXT: source and code
  python rc/cppprobe.py lookup "cmp ecx, edx | cmovl edx, ecx | mov eax, edx | ret 0"
"""
import argparse, collections, hashlib, itertools, json, os, re, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

from rcpath import in_project

PROBES = in_project("data/probes.jsonl")                      # one line per probe: key, family, source, code
INDEX = in_project("runs/probes_index.json")                  # code -> keys; made from PROBES when missing
FLAGS = ["/O2", "/GS-", "/MD", "/EHsc", "/GR"]

INT = ["char", "unsigned char", "short", "unsigned short", "int", "unsigned", "__int64", "unsigned __int64"]
FLT = ["float", "double"]
REL = {"<": ">", "<=": ">=", ">": "<", ">=": "<=", "==": "==", "!=": "!="}       # a OP b == b REL[OP] a
NEG = {"<": ">=", "<=": ">", ">": "<=", ">=": "<", "==": "!=", "!=": "=="}


def tid(t):
    return t.replace("unsigned ", "u").replace("__int64", "i64").replace(" ", "")


PRELUDE = r'''#include <emmintrin.h>
#include <xmmintrin.h>
extern "C" void g0();
extern "C" void g1(int);
extern "C" int gi();
struct S { char c; short s; int i; __int64 q; float f; double d; S* p; int arr[8]; unsigned u; };
struct V { virtual int f0(); virtual int f1(int); virtual void f2(); };
struct P3 { float x, y, z; };
extern "C" void gp(void*);
'''


def fam_cmp():
    for T in INT + FLT:
        for op in REL:
            k = "cmp|%s|%s" % (tid(T), op)
            yield k + "|bool", "bool F(%s a, %s b) { return a %s b; }" % (T, T, op)
            yield k + "|bool_swap", "bool F(%s a, %s b) { return b %s a; }" % (T, T, REL[op])
            yield k + "|bool_neg", "bool F(%s a, %s b) { return !(a %s b); }" % (T, T, NEG[op])
            yield k + "|sel", "%s F(%s a, %s b) { return a %s b ? a : b; }" % (T, T, T, op)
            yield k + "|sel_swap", "%s F(%s a, %s b) { return b %s a ? a : b; }" % (T, T, T, REL[op])
            yield k + "|sel_neg", "%s F(%s a, %s b) { return a %s b ? b : a; }" % (T, T, T, NEG[op])
            yield k + "|ifret", "%s F(%s a, %s b) { if (a %s b) return a; return b; }" % (T, T, T, op)
            yield k + "|ifelse", "%s F(%s a, %s b) { %s r; if (a %s b) r = a; else r = b; return r; }" % (T, T, T, T, op)
            yield k + "|ifassign", "%s F(%s a, %s b) { %s r = b; if (a %s b) r = a; return r; }" % (T, T, T, T, op)
            yield k + "|call", "void F(%s a, %s b) { if (a %s b) g0(); }" % (T, T, op)
            yield k + "|call_neg", "void F(%s a, %s b) { if (!(a %s b)) g0(); }" % (T, T, NEG[op])
            yield k + "|callelse", "void F(%s a, %s b) { if (a %s b) g0(); else g1(1); }" % (T, T, op)
            yield k + "|zero", "void F(%s a) { if (a %s 0) g0(); }" % (T, op)
            yield k + "|zero_swap", "void F(%s a) { if (0 %s a) g0(); }" % (T, REL[op])
            yield k + "|earlyret", "void F(%s a, %s b) { if (a %s b) return; g0(); }" % (T, T, op)


def fam_arith():
    ops = ["+", "-", "*", "/", "%", "&", "|", "^", "<<", ">>"]
    for T in INT + FLT:
        for op in ops:
            if T in FLT and op in ("%", "&", "|", "^", "<<", ">>"):
                continue
            k = "arith|%s|%s" % (tid(T), op)
            yield k + "|ret", "%s F(%s a, %s b) { return a %s b; }" % (T, T, T, op)
            yield k + "|compound", "%s F(%s a, %s b) { a %s= b; return a; }" % (T, T, T, op)
            for c in ([1, 2, 3, 4, 7, 8, 16, 255] if T in INT else ["0.5f", "2.0f"] if T == "float" else ["0.5", "2.0"]):
                if T in INT and op in ("<<", ">>") and c in (16, 255):
                    continue
                yield k + "|const%s" % c, "%s F(%s a) { return a %s %s; }" % (T, T, op, c)
        k = "unary|%s" % tid(T)
        yield k + "|neg", "%s F(%s a) { return -a; }" % (T, T)
        if T in INT:
            yield k + "|not", "%s F(%s a) { return ~a; }" % (T, T)
            yield k + "|lnot", "bool F(%s a) { return !a; }" % T
            yield k + "|inc", "%s F(%s a) { return ++a; }" % (T, T)
            yield k + "|add1", "%s F(%s a) { return a + 1; }" % (T, T)
            yield k + "|postinc", "%s F(%s* p) { return (*p)++; }" % (T, T)
            yield k + "|preinc", "%s F(%s* p) { return ++(*p); }" % (T, T)
            yield k + "|pluseq1", "void F(%s* p) { *p += 1; }" % T


def fam_cast():
    for S, T in itertools.product(INT + FLT, INT + FLT):
        if S == T:
            continue
        k = "cast|%s|%s" % (tid(S), tid(T))
        yield k + "|c", "%s F(%s a) { return (%s)a; }" % (T, S, T)
        yield k + "|implicit", "%s F(%s a) { %s r = a; return r; }" % (T, S, T)
        yield k + "|mem", "%s F(%s* p) { return (%s)*p; }" % (T, S, T)


def fam_access():
    fields = [("c", "char"), ("s", "short"), ("i", "int"), ("q", "__int64"), ("f", "float"), ("d", "double"), ("u", "unsigned")]
    for f, t in fields:
        k = "access|%s" % f
        yield k + "|arrow", "%s F(S* p) { return p->%s; }" % (t, f)
        yield k + "|deref", "%s F(S* p) { return (*p).%s; }" % (t, f)
        yield k + "|ref", "%s F(S& r) { return r.%s; }" % (t, f)
        yield k + "|view", "%s F(S* p) { return (&p->%s)[0]; }" % (t, f)
        yield k + "|chain", "%s F(S* p) { return p->p->%s; }" % (t, f)
        yield k + "|store", "void F(S* p, %s v) { p->%s = v; }" % (t, f)
        yield k + "|store_view", "void F(S* p, %s v) { (&p->%s)[0] = v; }" % (t, f)
        yield k + "|copy", "void F(S* p, S* q) { p->%s = q->%s; }" % (f, f)
        yield k + "|copy_tmp", "void F(S* p, S* q) { %s t = q->%s; p->%s = t; }" % (t, f, f)
    for it in ("int", "unsigned", "__int64", "unsigned __int64"):
        k = "index|%s" % tid(it)
        yield k + "|arr", "int F(S* p, %s i) { return p->arr[i]; }" % it
        yield k + "|ptr", "int F(S* p, %s i) { return *(p->arr + i); }" % it
        yield k + "|ptrarr", "int F(int* a, %s i) { return a[i]; }" % it
        yield k + "|struct", "float F(P3* a, %s i) { return a[i].y; }" % it
        yield k + "|structptr", "float F(P3* a, %s i) { return (a + i)->y; }" % it
        yield k + "|guard", "int F(S* p, %s i, %s n) { return i < n ? p->arr[i] : -1; }" % (it, it)
        yield k + "|guardif", "int F(S* p, %s i, %s n) { int r = -1; if (i < n) r = p->arr[i]; return r; }" % (it, it)
    yield "null|ptr|if", "int F(S* p) { if (p) return p->i; return 0; }"
    yield "null|ptr|ifne", "int F(S* p) { if (p != 0) return p->i; return 0; }"
    yield "null|ptr|sel", "int F(S* p) { return p ? p->i : 0; }"
    yield "null|ptr|not", "int F(S* p) { if (!p) return 0; return p->i; }"


def fam_logic():
    T = "int"
    yield "logic|and|if", "void F(int a, int b) { if (a && b) g0(); }"
    yield "logic|and|nested", "void F(int a, int b) { if (a) { if (b) g0(); } }"
    yield "logic|and|early", "void F(int a, int b) { if (!a) return; if (!b) return; g0(); }"
    yield "logic|or|if", "void F(int a, int b) { if (a || b) g0(); }"
    yield "logic|or|split", "void F(int a, int b) { if (a) { g0(); return; } if (b) g0(); }"
    yield "logic|and3|if", "void F(int a, int b, int c) { if (a && b && c) g0(); }"
    yield "logic|andor|if", "void F(int a, int b, int c) { if ((a && b) || c) g0(); }"
    yield "logic|demorgan|if", "void F(int a, int b) { if (!(a || b)) g0(); }"
    yield "logic|demorgan2|if", "void F(int a, int b) { if (!a && !b) g0(); }"
    yield "logic|cmpchain|if", "void F(int a, int b, int c) { if (a < b && b < c) g0(); }"
    yield "logic|range|if", "void F(int a) { if (a >= 7 && a < 21) g0(); }"
    yield "logic|range_u|if", "void F(int a) { if ((unsigned)(a - 7) < 14u) g0(); }"
    yield "logic|bool|and", "bool F(int a, int b) { return a && b; }"
    yield "logic|bool|or", "bool F(int a, int b) { return a || b; }"
    yield "logic|flag|test", "void F(unsigned f) { if (f & 2) g0(); }"
    yield "logic|flag|testne", "void F(unsigned f) { if ((f & 2) != 0) g0(); }"
    yield "logic|flag|bool", "bool F(unsigned f) { return (f & 2) != 0; }"
    yield "logic|flag|shift", "bool F(unsigned f) { return (f >> 1) & 1; }"
    yield "logic|kind|setge", "int F(int t) { int k = 0; if (t >= 7) k = (t >= 21) + 1; return k; }"
    yield "logic|kind|sel", "int F(int t) { return t >= 7 ? (t >= 21 ? 2 : 1) : 0; }"


def fam_loop():
    for it in ("int", "unsigned", "__int64", "unsigned __int64"):
        k = "loop|%s" % tid(it)
        yield k + "|for", "int F(int* a, %s n) { int s = 0; for (%s i = 0; i < n; i++) s += a[i]; return s; }" % (it, it)
        yield k + "|for_pre", "int F(int* a, %s n) { int s = 0; for (%s i = 0; i < n; ++i) s += a[i]; return s; }" % (it, it)
        yield k + "|while", "int F(int* a, %s n) { int s = 0; %s i = 0; while (i < n) { s += a[i]; i++; } return s; }" % (it, it)
        yield k + "|do", "int F(int* a, %s n) { int s = 0; %s i = 0; if (n) do { s += a[i]; } while (++i < n); return s; }" % (it, it)
        yield k + "|ptr", "int F(int* a, %s n) { int s = 0; for (int* e = a + n; a != e; ++a) s += *a; return s; }" % it
        yield k + "|down", "int F(int* a, %s n) { int s = 0; for (%s i = n; i > 0; i--) s += a[i - 1]; return s; }" % (it, it)
        yield k + "|call", "void F(%s n) { for (%s i = 0; i < n; i++) g1((int)i); }" % (it, it)
        yield k + "|break", "int F(int* a, %s n) { for (%s i = 0; i < n; i++) if (a[i] == 0) return (int)i; return -1; }" % (it, it)
    yield "loop|float|carry", "float F(float* a, int n) { float s = 0.0f; for (int i = 0; i < n; i++) s += a[i]; return s; }"
    yield "loop|float|carrymul", "float F(float* a, int n) { float s = 1.0f; for (int i = 0; i < n; i++) s *= a[i]; return s; }"
    yield "loop|float|max", "float F(float* a, int n) { float m = a[0]; for (int i = 1; i < n; i++) if (a[i] > m) m = a[i]; return m; }"


def fam_call():
    yield "call|plain|void", "void F() { g0(); }"
    yield "call|plain|arg", "void F(int a) { g1(a); }"
    yield "call|plain|ret", "int F() { return gi(); }"
    yield "call|plain|retadd", "int F() { return gi() + 1; }"
    yield "call|plain|twice", "int F() { int a = gi(); int b = gi(); return a + b; }"
    yield "call|plain|twice_inline", "int F() { return gi() + gi(); }"
    yield "call|virt|f0", "int F(V* v) { return v->f0(); }"
    yield "call|virt|f1", "int F(V* v, int a) { return v->f1(a); }"
    yield "call|virt|f2", "void F(V* v) { v->f2(); }"
    yield "call|virt|ref", "int F(V& v) { return v.f0(); }"
    yield "call|virt|cmp", "bool F(V* v, int k) { return v->f0() != k; }"
    yield "call|virt|cmp_swap", "bool F(V* v, int k) { return k != v->f0(); }"
    yield "call|fptr|call", "int F(int (*fp)(int), int a) { return fp(a); }"
    yield "call|struct|val", "float F(P3 p); float G(P3* q) { return F(*q); }"
    yield "call|struct|cref", "float F(const P3& p); float G(P3* q) { return F(*q); }"


def fam_switch():
    yield "switch|dense4|ret", "int F(int a) { switch (a) { case 0: return 10; case 1: return 20; case 2: return 30; case 3: return 40; } return 0; }"
    yield "switch|dense8|call", "void F(int a) { switch (a) { case 0: g1(0); break; case 1: g1(5); break; case 2: g1(9); break; case 3: g1(2); break; case 4: g1(7); break; case 5: g1(3); break; case 6: g1(1); break; case 7: g1(8); break; } }"
    yield "switch|sparse|ret", "int F(int a) { switch (a) { case 3: return 1; case 100: return 2; case 1000: return 3; } return 0; }"
    yield "switch|ifchain|ret", "int F(int a) { if (a == 3) return 1; if (a == 100) return 2; if (a == 1000) return 3; return 0; }"


def fam_sse():
    ops = ["add", "sub", "mul", "div", "min", "max", "and", "or", "xor", "andnot", "cmplt", "cmple", "cmpeq", "cmpgt"]
    for o in ops:
        yield "sse|ps|%s" % o, "__m128 F(__m128 a, __m128 b) { return _mm_%s_ps(a, b); }" % o
        yield "sse|ps|%s_swap" % o, "__m128 F(__m128 a, __m128 b) { return _mm_%s_ps(b, a); }" % o
        if o not in ("and", "or", "xor", "andnot"):
            yield "sse|ss|%s" % o, "__m128 F(__m128 a, __m128 b) { return _mm_%s_ss(a, b); }" % o
    for m in (0x00, 0x55, 0xAA, 0xFF, 0x1B, 0x4E, 0xB1, 0xC9, 0xD2):
        yield "sse|shuffle|%02x" % m, "__m128 F(__m128 a, __m128 b) { return _mm_shuffle_ps(a, b, 0x%02x); }" % m
        yield "sse|shuffle_self|%02x" % m, "__m128 F(__m128 a) { return _mm_shuffle_ps(a, a, 0x%02x); }" % m
    for f in ("sqrt_ps", "sqrt_ss", "rsqrt_ps", "rcp_ps", "cvtepi32_ps_i"):
        if f == "cvtepi32_ps_i":
            yield "sse|cvt|epi32_ps", "__m128 F(__m128i a) { return _mm_cvtepi32_ps(a); }"
        else:
            yield "sse|un|%s" % f, "__m128 F(__m128 a) { return _mm_%s(a); }" % f
    yield "sse|load|aligned", "__m128 F(const float* p) { return _mm_load_ps(p); }"
    yield "sse|load|unaligned", "__m128 F(const float* p) { return _mm_loadu_ps(p); }"
    yield "sse|load|ss", "__m128 F(const float* p) { return _mm_load_ss(p); }"
    yield "sse|load|set1", "__m128 F(float f) { return _mm_set1_ps(f); }"
    yield "sse|load|set1mem", "__m128 F(const float* p) { return _mm_set1_ps(*p); }"
    yield "sse|load|zero", "__m128 F() { return _mm_setzero_ps(); }"
    yield "sse|store|aligned", "void F(float* p, __m128 a) { _mm_store_ps(p, a); }"
    yield "sse|store|unaligned", "void F(float* p, __m128 a) { _mm_storeu_ps(p, a); }"
    yield "sse|store|ss", "void F(float* p, __m128 a) { _mm_store_ss(p, a); }"
    yield "sse|cvt|ss_f32", "float F(__m128 a) { return _mm_cvtss_f32(a); }"
    yield "sse|cvt|movemask", "int F(__m128 a) { return _mm_movemask_ps(a); }"
    iops = ["and", "or", "xor", "andnot"]
    for o in iops:
        yield "sse|si128|%s" % o, "__m128i F(__m128i a, __m128i b) { return _mm_%s_si128(a, b); }" % o
    for o in ("add_epi32", "sub_epi32", "cmpeq_epi32", "cmpgt_epi32", "cmplt_epi32"):
        yield "sse|epi|%s" % o, "__m128i F(__m128i a, __m128i b) { return _mm_%s(a, b); }" % o
    for o in ("srli_epi32", "slli_epi32", "srai_epi32"):
        for c in (1, 8, 23, 31):
            yield "sse|shift|%s_%d" % (o, c), "__m128i F(__m128i a) { return _mm_%s(a, %d); }" % (o, c)
    yield "sse|cast|ps_si128", "__m128i F(__m128 a) { return _mm_castps_si128(a); }"
    yield "sse|cast|si128_ps", "__m128 F(__m128i a) { return _mm_castsi128_ps(a); }"
    yield "sse|cvt|cvttps_epi32", "__m128i F(__m128 a) { return _mm_cvttps_epi32(a); }"


def fam_float():
    yield "float|sqrt|libm", "#include <math.h>\nfloat F(float a) { return sqrtf(a); }"
    yield "float|sqrt|libm_d", "#include <math.h>\ndouble F(double a) { return sqrt(a); }"
    yield "float|abs|fabsf", "#include <math.h>\nfloat F(float a) { return fabsf(a); }"
    yield "float|cvt|f2d", "double F(float a) { return a; }"
    yield "float|cvt|d2f", "float F(double a) { return (float)a; }"
    yield "float|cvt|f2i", "int F(float a) { return (int)a; }"
    yield "float|cvt|f2u", "unsigned F(float a) { return (unsigned)a; }"
    yield "float|cvt|f2u8", "unsigned char F(float a) { return (unsigned char)a; }"
    yield "float|cvt|f2u8_via_u32", "unsigned char F(float a) { return (unsigned char)(unsigned)a; }"
    yield "float|cvt|f2u8_via_i64", "unsigned char F(float a) { return (unsigned char)(__int64)a; }"
    yield "float|cvt|i2f", "float F(int a) { return (float)a; }"
    yield "float|cvt|u2f", "float F(unsigned a) { return (float)a; }"
    yield "float|mac|mul_add", "float F(float a, float b, float c) { return a * b + c; }"
    yield "float|mac|add_mul", "float F(float a, float b, float c) { return c + a * b; }"
    yield "float|lerp|form1", "float F(float a, float b, float t) { return a + (b - a) * t; }"
    yield "float|lerp|form2", "float F(float a, float b, float t) { return a * (1.0f - t) + b * t; }"
    yield "float|dot3|struct", "float F(const P3& a, const P3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }"
    yield "float|clamp|if", "float F(float v, float lo, float hi) { if (v < lo) v = lo; if (v > hi) v = hi; return v; }"
    yield "float|clamp|sel", "float F(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }"


def fam_ctx():
    """the same choice inside a context: result stored to a member, narrow result types, reload after a store"""
    E = "struct E { int pad[10]; unsigned index; unsigned pad2; struct Sl { void* sw; int x; unsigned short id; } *slots; unsigned count; };\n"
    for T, init in (("unsigned short", "0xffff"), ("int", "-1"), ("unsigned", "0xffffff")):
        fld = {"unsigned short": "id", "int": "x", "unsigned": "x"}[T]
        k = "ctx|guardstore|%s" % tid(T)
        yield k + "|if", E + "void F(S* self, E& t) { %s v = %s; if (t.index < t.count) v = (%s)t.slots[t.index].%s; self->i = v; }" % (T, init, T, fld)
        yield k + "|sel", E + "void F(S* self, E& t) { self->i = t.index < t.count ? (%s)t.slots[t.index].%s : (%s)%s; }" % (T, fld, T, init)
        yield k + "|seltmp", E + "void F(S* self, E& t) { %s v = t.index < t.count ? (%s)t.slots[t.index].%s : (%s)%s; self->i = v; }" % (T, T, fld, T, init)
        yield k + "|after_store_if", E + "void F(S* self, E& t) { self->u = 1; %s v = %s; if (t.index < t.count) v = (%s)t.slots[t.index].%s; self->i = v; }" % (T, init, T, fld)
        yield k + "|after_store_sel", E + "void F(S* self, E& t) { self->u = 1; self->i = t.index < t.count ? (%s)t.slots[t.index].%s : (%s)%s; }" % (T, fld, T, init)
    for op in ("<", ">=", "!="):
        k = "ctx|callcmp|%s" % op
        yield k + "|first", "void F(V* v, int k) { if (v->f0() %s k) return; g0(); g1(2); }" % op
        yield k + "|second", "void F(V* v, int k) { if (k %s v->f0()) return; g0(); g1(2); }" % REL[op]
        yield k + "|nontail_call", "void F(int a, int b) { if (a %s b) g0(); g1(2); }" % op
        yield k + "|nontail_callneg", "void F(int a, int b) { if (!(a %s b)) g0(); g1(2); }" % NEG[op]


def fam_opt():
    """optimizer decisions across statements: each topic in forms that should and should not trigger it"""
    P = [
        # common subexpression / load reuse across a store (no type-based alias analysis in MSVC)
        ("cse|load_store_other_ptr", "int F(S* p, int* q) { int a = p->i; *q = 1; int b = p->i; return a + b; }"),
        ("cse|load_store_restrict", "int F(S* __restrict p, int* __restrict q) { int a = p->i; *q = 1; int b = p->i; return a + b; }"),
        ("cse|load_store_local", "int F(S* p) { int a = p->i; int t[2]; t[0] = 1; int b = p->i; return a + b + t[0]; }"),
        ("cse|load_store_otherfield", "int F(S* p) { int a = p->i; p->s = 1; int b = p->i; return a + b; }"),
        ("cse|load_store_samefield", "int F(S* p) { int a = p->i; p->i = 1; int b = p->i; return a + b; }"),
        ("cse|load_call", "int F(S* p) { int a = p->i; g0(); int b = p->i; return a + b; }"),
        ("cse|load_twice", "int F(S* p) { return p->i + p->i; }"),
        ("cse|load_tmp", "int F(S* p) { int t = p->i; return t + t; }"),
        ("cse|expr_twice", "int F(int a, int b) { return a * b + (a * b >> 3); }"),
        ("cse|expr_tmp", "int F(int a, int b) { int t = a * b; return t + (t >> 3); }"),
        ("cse|view_twice", "int F(S* p) { return (&p->i)[0] + (&p->i)[0]; }"),
        # copy propagation
        ("copy|tmp", "int F(int a, int b) { int t = a; return t + b; }"),
        ("copy|direct", "int F(int a, int b) { return a + b; }"),
        ("copy|tmp_then_change", "int F(int a, int b) { int t = a; a = b; return t + a; }"),
        # dead stores
        ("dead|field_twice", "void F(S* p) { p->i = 1; p->i = 2; }"),
        ("dead|field_once", "void F(S* p) { p->i = 2; }"),
        ("dead|field_call_between", "void F(S* p) { p->i = 1; g0(); p->i = 2; }"),
        ("dead|local", "int F(int a) { int t = a * 3; t = a + 1; return t; }"),
        # store -> load forwarding
        ("fwd|store_load", "int F(S* p, int v) { p->i = v; return p->i; }"),
        ("fwd|store_ret_v", "int F(S* p, int v) { p->i = v; return v; }"),
        ("fwd|store_view_load", "int F(S* p, int v) { (&p->i)[0] = v; return p->i; }"),
        # loop invariant code / strength reduction
        ("licm|invariant_load", "int F(S* p, int* a, int n) { int s = 0; for (int i = 0; i < n; i++) s += p->i * a[i]; return s; }"),
        ("licm|hoisted_load", "int F(S* p, int* a, int n) { int s = 0; int k = p->i; for (int i = 0; i < n; i++) s += k * a[i]; return s; }"),
        ("sr|index_mul", "int F(int* a, int n) { int s = 0; for (int i = 0; i < n; i++) s += a[i * 3]; return s; }"),
        ("sr|ptr_step", "int F(int* a, int n) { int s = 0; for (int i = 0; i < n; i++, a += 3) s += *a; return s; }"),
        ("unroll|const4", "int F(int* a) { int s = 0; for (int i = 0; i < 4; i++) s += a[i]; return s; }"),
        ("unroll|manual4", "int F(int* a) { return a[0] + a[1] + a[2] + a[3]; }"),
        ("unroll|const8", "int F(int* a) { int s = 0; for (int i = 0; i < 8; i++) s += a[i]; return s; }"),
        # redundant compares / branch structure
        ("rcmp|twice", "void F(int a, int b) { if (a < b) g1(1); if (a < b) g1(2); }"),
        ("rcmp|once", "void F(int a, int b) { if (a < b) { g1(1); g1(2); } }"),
        ("rcmp|else", "void F(int a, int b) { if (a < b) g1(1); else g1(3); if (a < b) g1(2); }"),
        ("tail|same_call", "void F(int a) { if (a) { g1(1); g0(); } else { g1(2); g0(); } }"),
        ("tail|merged", "void F(int a) { g1(a ? 1 : 2); g0(); }"),
        ("tail|ret_same", "int F(int a, int b) { if (a) return b + 1; return b + 1; }"),
        # cmov formation vs branches
        ("cmov|pure", "int F(int a, int b, int c) { return a < b ? c : 0; }"),
        ("cmov|load", "int F(int a, int b, int* p) { return a < b ? *p : 0; }"),
        ("cmov|load_safe", "int F(int a, int b, int* p) { int v = *p; return a < b ? v : 0; }"),
        ("cmov|call", "int F(int a, int b) { return a < b ? gi() : 0; }"),
        # null test then dereference
        ("null|test_deref", "int F(S* p) { if (p && p->i) return p->i; return 0; }"),
        ("null|test_deref_tmp", "int F(S* p) { if (p) { int v = p->i; if (v) return v; } return 0; }"),
        # bit-field style updates
        ("bits|set", "void F(S* p) { p->u |= 4; }"),
        ("bits|clear", "void F(S* p) { p->u &= ~4u; }"),
        ("bits|assign_cond", "void F(S* p, bool b) { if (b) p->u |= 4; else p->u &= ~4u; }"),
        ("bits|assign_expr", "void F(S* p, bool b) { p->u = (p->u & ~4u) | (b ? 4u : 0u); }"),
        # range compare folding
        ("range|two_cmp", "bool F(int a) { return a >= 3 && a <= 9; }"),
        ("range|unsigned", "bool F(int a) { return (unsigned)(a - 3) <= 6u; }"),
        ("range|two_cmp_if", "void F(int a) { if (a >= 3 && a <= 9) g0(); g1(1); }"),
    ]
    for key, body in P:
        yield "opt|" + key, body


def fam_optc():
    """optimizer rules read in the c2.dll code (docs/compiler/gopt.md section 7): each rule's trigger and no-trigger forms"""
    P = [
        # 7.1 invariant code motion (GoptInvariantCodeMotion 1015c7c0): list walks are never vectorized, so the loop is one copy
        ("licm|list_load", "int F(S* p, S* h) { int s = 0; for (S* q = h; q; q = q->p) s += q->i * p->i; return s; }"),
        ("licm|list_load_hand", "int F(S* p, S* h) { int s = 0; int k = p->i; for (S* q = h; q; q = q->p) s += q->i * k; return s; }"),
        ("licm|list_store", "int F(S* p, S* h) { int s = 0; for (S* q = h; q; q = q->p) { s += q->i * p->i; q->s = 1; } return s; }"),
        ("licm|list_store_hand", "int F(S* p, S* h) { int s = 0; int k = p->i; for (S* q = h; q; q = q->p) { s += q->i * k; q->s = 1; } return s; }"),
        ("licm|list_call", "int F(S* p, S* h) { int s = 0; for (S* q = h; q; q = q->p) { s += q->i * p->i; g0(); } return s; }"),
        ("licm|list_cond", "int F(S* p, S* h) { int s = 0; for (S* q = h; q; q = q->p) if (q->c) s += p->i; return s; }"),
        ("licm|list_cond_hand", "int F(S* p, S* h) { int s = 0; int k = p->i; for (S* q = h; q; q = q->p) if (q->c) s += k; return s; }"),
        ("licm|list_expr", "int F(S* h, int a, int b) { int s = 0; for (S* q = h; q; q = q->p) s += q->i * (a * b + 7); return s; }"),
        ("licm|list_expr_hand", "int F(S* h, int a, int b) { int s = 0; int k = a * b + 7; for (S* q = h; q; q = q->p) s += q->i * k; return s; }"),
        ("licm|list_chain", "int F(S* p, S* h) { int s = 0; for (S* q = h; q; q = q->p) s += q->i * p->p->i; return s; }"),
        ("licm|list_volatile", "int F(volatile S* p, S* h) { int s = 0; for (S* q = h; q; q = q->p) s += q->i * p->i; return s; }"),
        # 7.2 load reuse on machine SSA (PpSsaIndirLoad 10073630, PpSsaIndir1Overlaps2 1019ab30, PpSsaIndir1Compatible2 100a3060)
        ("ldre|store_disjoint", "int F(S* p) { int a = p->i; p->c = 1; int b = p->i; return a + b; }"),
        ("ldre|store_overlap", "int F(S* p) { int a = p->i; ((char*)p)[5] = 1; int b = p->i; return a + b; }"),
        ("ldre|store_index", "int F(S* p, int k) { int a = p->i; p->arr[k] = 1; int b = p->i; return a + b; }"),
        ("ldre|store_const_index", "int F(S* p) { int a = p->i; p->arr[3] = 1; int b = p->i; return a + b; }"),
        ("ldre|store_other_base", "int F(S* p, S* q) { int a = p->i; q->c = 1; int b = p->i; return a + b; }"),
        ("ldre|store_derived_base", "int F(S* p) { int a = p->i; S* r = p + 1; r->i = 1; int b = p->i; return a + b; }"),
        ("ldre|store_global", "int F(S* p) { extern int gv; int a = p->i; gv = 1; int b = p->i; return a + b; }"),
        ("fwd|float_int", "int F(S* p, float v) { p->f = v; return *(int*)&p->f; }"),
        ("fwd|wide_narrow", "int F(S* p, int v) { p->i = v; return *(short*)&p->i; }"),
        ("fwd|narrow_wide", "int F(S* p, short v) { p->s = v; return *(int*)&p->s; }"),
        ("fwd|other_base_between", "int F(S* p, S* q, int v) { p->i = v; q->i = 2; return p->i; }"),
        # 7.3 dead stores through pointers (GdfInstrLiveDead 100a0490)
        ("dead|ptr_store_store", "void F(S* p, S* q) { p->i = 1; q->c = 2; p->i = 3; }"),
        ("dead|ptr_load_between", "int F(S* p, S* q) { p->i = 1; int t = q->i; p->i = 3; return t; }"),
        ("dead|ptr_self_load_between", "int F(S* p) { p->i = 1; int t = p->s; p->i = 3; return t; }"),
        # 7.4 tail merge (FgTryTailMerge 100b6d60, FgMdInstrsMatch 100b53a0)
        ("tail|stores_same_order", "void F(S* p, int a) { if (a) { g1(1); p->i = 3; p->s = 4; } else { g1(2); p->i = 3; p->s = 4; } }"),
        ("tail|stores_swapped", "void F(S* p, int a) { if (a) { g1(1); p->i = 3; p->s = 4; } else { g1(2); p->s = 4; p->i = 3; } }"),
        ("tail|stores_once", "void F(S* p, int a) { g1(a ? 1 : 2); p->i = 3; p->s = 4; }"),
        ("tail|ret_after_call", "int F(int a, int b) { if (a) { g0(); return b + 1; } g1(a); return b + 1; }"),
        ("tail|cond_between", "void F(S* p, int a, int b) { if (a) { if (b) g0(); p->i = 3; } else { g1(2); p->i = 3; } }"),
        # 7.4b exit-block duplication (FgEarlyTailDup 1016b3f0): call-free exit block of 1-2 instructions, preds*n <= 8
        ("tail|exit_dup1", "void F(S* p, int a) { if (a) g0(); else g1(2); p->i = 3; }"),
        ("tail|exit_dup2", "void F(S* p, int a) { if (a) g0(); else g1(2); p->i = 3; p->s = 4; }"),
        ("tail|exit_dup3", "void F(S* p, int a) { if (a) g0(); else g1(2); p->i = 3; p->s = 4; p->c = 5; }"),
        ("tail|exit_call", "void F(S* p, int a) { if (a) g0(); else g1(2); g1(p->i); }"),
        ("tail|exit_dup1_4preds", "void F(S* p, int a) { if (a == 1) g0(); else if (a == 2) g1(2); else if (a == 3) g1(3); else g1(4); p->i = 3; }"),
        ("tail|exit_dup2_4preds", "void F(S* p, int a) { if (a == 1) g0(); else if (a == 2) g1(2); else if (a == 3) g1(3); else g1(4); p->i = 3; p->s = 4; }"),
        ("tail|exit_two_int", "void F(S* p, int a) { if (a) g0(); else g1(2); p->i = 3; p->arr[0] = 4; }"),
        ("tail|exit_two_int_3preds", "void F(S* p, int a) { if (a == 1) g0(); else if (a == 2) g1(7); else gi(); p->i = 3; p->arr[0] = 4; }"),
        ("tail|exit_three_int", "void F(S* p, int a) { if (a) g0(); else g1(2); p->i = 3; p->arr[0] = 4; p->arr[1] = 5; }"),
        ("tail|exit_two_reg", "void F(S* p, int a, int v) { if (a) g0(); else g1(2); p->i = v; p->arr[0] = v; }"),
        ("tail|exit_three_reg", "void F(S* p, int a, int v) { if (a) g0(); else g1(2); p->i = v; p->arr[0] = v; p->arr[1] = v; }"),
        ("tail|exit_two_reg_3preds", "void F(S* p, int a, int v) { if (a == 1) g0(); else if (a == 2) g1(7); else gi(); p->i = v; p->arr[0] = v; }"),
        # 7.5 extra compare removal (PpExtraCompare 100b17c0)
        ("ppcmp|and_ne", "int F(int a, int b) { int r = a & b; if (r) g0(); return r; }"),
        ("ppcmp|and_gt", "int F(int a, int b) { int r = a & b; if (r > 0) g0(); return r; }"),
        ("ppcmp|sub_ne", "int F(int a, int b) { int r = a - b; if (r != 0) g0(); return r; }"),
        ("ppcmp|sub_lt", "int F(int a, int b) { int r = a - b; if (r < 0) g0(); return r; }"),
        ("ppcmp|add_eq", "int F(int a, int b) { int r = a + b; if (r == 0) g0(); return r; }"),
        ("ppcmp|imul_ne", "int F(int a, int b) { int r = a * b; if (r) g0(); return r; }"),
        ("ppcmp|shr_ne", "unsigned F(unsigned a) { unsigned r = a >> 3; if (r) g0(); return r; }"),
        ("ppcmp|and_ne_cmp5", "int F(int a, int b) { int r = a & b; if (r != 5) g0(); return r; }"),
    ]
    for key, body in P:
        yield "opt|" + key, body


HAND_DECLS = r'''extern __declspec(thread) int TLSV;
struct TlsScope { int saved; explicit TlsScope(int c) : saved(TLSV) { TLSV = c; } ~TlsScope() { TLSV = saved; } };
extern int GST;
struct HT { int pad; unsigned cap; unsigned free; unsigned size; int pad2[4]; S** entries; };
'''


def fam_hand():
    """Constructs found by the hand-job loop: each answers one real hole of the asm
    reader, so the next function with that asm finds its construct by lookup."""
    # 0x141327e20 lines 490 / 579: thread-local save / set / restore around calls
    yield "hand|tls|raii", "void F() { TlsScope sc(0x12); g0(); g1(1); }"
    yield "hand|tls|direct", "void F() { int old = TLSV; TLSV = 0x12; g0(); g1(1); TLSV = old; }"
    yield "hand|tls|ptr", "void F() { int* p = &TLSV; int old = *p; *p = 0x12; g0(); g1(1); *p = old; }"
    # 0x140e986d0 line 1116: an inlined table clear; the else block is placed cold after the join, jmp back
    yield "hand|layout|cold_else", ("void F(HT* h) { if (h->entries) { unsigned n = h->cap; S** e = h->entries; "
                                     "while (n) { --n; if (*e) g0(); ++e; } } else { h->cap = 0; } "
                                     "h->free = h->cap; h->size = h->cap; g0(); }")
    yield "hand|layout|plain_if", ("void F(HT* h) { if (h->entries) { unsigned n = h->cap; S** e = h->entries; "
                                    "while (n) { --n; if (*e) g0(); ++e; } } "
                                    "h->free = h->cap; h->size = h->cap; g0(); }")
    # 0x140e986d0 line 1116: count decremented at the loop top vs the bottom
    yield "hand|loop|dec_top", "void F(S** e, unsigned n) { while (n) { --n; if (*e) g0(); ++e; } }"
    yield "hand|loop|dec_bottom", "void F(S** e, unsigned n) { while (n) { if (*e) g0(); ++e; --n; } }"
    # 0x1417a50e0 line 890: a fixed-count iteration loop over a carried __m128 (Havok solver iterations)
    body = "x = _mm_max_ps(_mm_min_ps(_mm_mul_ps(_mm_sub_ps(b, _mm_mul_ps(a, x)), a), b), a);"
    for k, head in (("down_ge0", "for (int i = 3; i >= 0; i--) {%s}"), ("up_lt4", "for (int i = 0; i < 4; i++) {%s}"),
                    ("while_postdec", "int n = 4; while (n--) {%s}"), ("do_predec_ge0", "int n = 3; do {%s} while (--n >= 0);"),
                    ("do_postdec", "int n = 4; do {%s} while (--n);")):
        yield "hand|loop|m128_" + k, ("void F(__m128* p, const __m128* pa, const __m128* pb) { __m128 x = *p, a = *pa, "
                                       "b = *pb; " + head % body + " *p = x; }")
    # 0x1417a50e0 line 866: hkVector4f::setNeg<3> (Havok 2014 hkSseVector4.inl: insert_epi16 0x8000 + shuffle 0x40)
    yield "hand|sse|setneg3", ("void F(__m128* p) { __m128i m = _mm_insert_epi16(_mm_setzero_si128(), 0x8000, 0x1); "
                               "m = _mm_shuffle_epi32(m, 0x40); *p = _mm_xor_ps(*p, _mm_castsi128_ps(m)); }")
    # 0x141752840 line 254: an __m128i element read by index (hkIntVector::getU32): stored to a stack temp, movzx back
    yield "hand|sse|elem_u32_to_u8", ("void F(S* p, const __m128i* a, const __m128i* b) { __m128i v = _mm_add_epi32(*a, *b); "
                                      "p->c = (char)v.m128i_u32[0]; }")
    yield "hand|sse|elem_cvtsi", ("void F(S* p, const __m128i* a, const __m128i* b) { __m128i v = _mm_add_epi32(*a, *b); "
                                  "p->c = (char)_mm_cvtsi128_si32(v); }")
    # 0x141752840 line 238: two overlapping 16-byte loads of one packed struct (hknpSolverSumVelocity::getVelocities)
    yield "hand|sse|overlap_loads", ("void F(const float* p, __m128* lin, __m128* ang) { *lin = _mm_load_ps(p); "
                                     "*ang = _mm_castsi128_ps(_mm_srli_si128(_mm_slli_si128(_mm_castps_si128(_mm_loadu_ps(p + 3)), 4), 4)); }")
    # 0x141327e20 line 534: init-once guard of a global int state passed by address
    yield "hand|global|addr_and_int", "void F() { if (GST != 2) g1((int)(__int64)&GST); }"


def fam_reg():
    """register allocation: two or three values live across calls compete for callee-saved registers; each probe
    changes ONE thing (declaration order, use count, loop use, struct wrap, a float in the function, which value is a
    parameter, temp vs direct) so the table shows which source change moves which value into which register"""
    base = "int F(int a, int b) { int x = a * 3; int y = b * 5; g0(); g1(x); g0(); g1(y); return x + y; }"
    yield "reg|base|xy", base
    yield "reg|order|yx_decl", "int F(int a, int b) { int y = b * 5; int x = a * 3; g0(); g1(x); g0(); g1(y); return x + y; }"
    yield "reg|order|use_yx", "int F(int a, int b) { int x = a * 3; int y = b * 5; g0(); g1(y); g0(); g1(x); return x + y; }"
    yield "reg|order|ret_yx", "int F(int a, int b) { int x = a * 3; int y = b * 5; g0(); g1(x); g0(); g1(y); return y + x; }"
    yield "reg|uses|x_more", "int F(int a, int b) { int x = a * 3; int y = b * 5; g0(); g1(x); g1(x); g0(); g1(y); return x + y; }"
    yield "reg|uses|y_more", "int F(int a, int b) { int x = a * 3; int y = b * 5; g0(); g1(x); g0(); g1(y); g1(y); return x + y; }"
    yield "reg|uses|x_extra_add", "int F(int a, int b) { int x = a * 3; int y = b * 5; g0(); g1(x + 1); g0(); g1(y); return x + y; }"
    yield "reg|loop|x_in_loop", "int F(int a, int b, int n) { int x = a * 3; int y = b * 5; for (int i = 0; i < n; i++) g1(x); g0(); g1(y); return x + y; }"
    yield "reg|loop|y_in_loop", "int F(int a, int b, int n) { int x = a * 3; int y = b * 5; g0(); g1(x); for (int i = 0; i < n; i++) g1(y); return x + y; }"
    yield "reg|live|x_dies_early", "int F(int a, int b) { int x = a * 3; int y = b * 5; g0(); g1(x); g0(); g1(y); return y; }"
    yield "reg|live|y_dies_early", "int F(int a, int b) { int x = a * 3; int y = b * 5; g0(); g1(y); g0(); g1(x); return x; }"
    yield "reg|scope|x_block", "int F(int a, int b) { int r; int y = b * 5; { int x = a * 3; g0(); g1(x); r = x; } g0(); g1(y); return r + y; }"
    yield "reg|param|x_is_param", "int F(int x, int b) { int y = b * 5; g0(); g1(x); g0(); g1(y); return x + y; }"
    yield "reg|param|both_params", "int F(int x, int y) { g0(); g1(x); g0(); g1(y); return x + y; }"
    yield "reg|param|both_params_swapped", "int F(int y, int x) { g0(); g1(x); g0(); g1(y); return x + y; }"
    yield "reg|struct|x_wrapped", "struct W1 { int v; };\nint F(int a, int b) { W1 x; x.v = a * 3; int y = b * 5; g0(); g1(x.v); g0(); g1(y); return x.v + y; }"
    yield "reg|float|unused_float", "int F(int a, int b) { float f = 0.0f; int x = a * 3; int y = b * 5; g0(); g1(x); g0(); g1(y); return x + y + (int)f; }"
    yield "reg|type|x_i64", "__int64 F(__int64 a, int b) { __int64 x = a * 3; int y = b * 5; g0(); g1((int)x); g0(); g1(y); return x + y; }"
    yield "reg|type|x_unsigned", "unsigned F(unsigned a, int b) { unsigned x = a * 3; int y = b * 5; g0(); g1((int)x); g0(); g1(y); return x + y; }"
    yield "reg|ptr|x_ptr", "int F(int* a, int b) { int* x = a + 3; int y = b * 5; g0(); g1(*x); g0(); g1(y); return *x + y; }"
    yield "reg|three|xyz", "int F(int a, int b, int c) { int x = a * 3; int y = b * 5; int z = c * 7; g0(); g1(x); g0(); g1(y); g0(); g1(z); return x + y + z; }"
    yield "reg|three|zyx_decl", "int F(int a, int b, int c) { int z = c * 7; int y = b * 5; int x = a * 3; g0(); g1(x); g0(); g1(y); g0(); g1(z); return x + y + z; }"
    yield "reg|three|z_more_uses", "int F(int a, int b, int c) { int x = a * 3; int y = b * 5; int z = c * 7; g0(); g1(x); g0(); g1(y); g0(); g1(z); g1(z); return x + y + z; }"
    yield "reg|tmp|x_tmp_copy", "int F(int a, int b) { int t = a * 3; int x = t; int y = b * 5; g0(); g1(x); g0(); g1(y); return x + y; }"


def fam_regx():
    """scratch registers (rax rcx rdx r8 r9 r10 r11), rules of docs/compiler/regalloc_sched.md: NColor processes local
    lifetimes shortest first (ties: the symbol met first in the code), a scratch register needs >= 1 free tuple before
    the value's first tuple (the gap test), preferences (copy to / from a physical register: call argument, return,
    call result, parameter) are tried before the order. Pairs: base / one change; the verdict is the flip."""
    yield "regx|order|one", "void F(int* p, int* q) { q[0] = p[0] * p[1]; }"
    yield "regx|short|ab", "void F(int* p, int* q) { int a = p[0]; int b = p[1]; q[0] = a + b; q[1] = a - b; }"
    yield "regx|short|ba_decl", "void F(int* p, int* q) { int b = p[1]; int a = p[0]; q[0] = a + b; q[1] = a - b; }"
    yield "regx|tie|ab_store", "void F(int* p, int* q, int* r) { int a = p[0]; int b = r[0]; q[0] = a; q[1] = b; }"
    yield "regx|tie|ba_store", "void F(int* p, int* q, int* r) { int a = p[0]; int b = r[0]; q[1] = b; q[0] = a; }"
    yield "regx|tie|ba_def", "void F(int* p, int* q, int* r) { int b = r[0]; int a = p[0]; q[0] = a; q[1] = b; }"
    yield "regx|three|abc", "void F(int* p, int* q) { int a = p[0]; int b = p[1]; int c = p[2]; q[0] = a; q[1] = b; q[2] = c; q[3] = a + b + c; }"
    yield "regx|three|cba_decl", "void F(int* p, int* q) { int c = p[2]; int b = p[1]; int a = p[0]; q[0] = a; q[1] = b; q[2] = c; q[3] = a + b + c; }"
    yield "regx|gap|after_call", "void F(int* q) { int a = gi(); int b = a * 3; q[0] = b; q[1] = 0; }"
    yield "regx|gap|after_call_ret", "int F(int* q) { int a = gi(); int b = a * 3; q[0] = 0; return b; }"
    yield "regx|gap|param_dies", "void F(int x, int* q) { int a = x * 3; q[0] = a; q[1] = a; }"
    yield "regx|pref|arg1", "void F(int a, int b) { int t = a * b; g1(t); g0(); }"
    yield "regx|pref|arg1_late", "void F(int a, int b, int* q) { int t = a * b; q[0] = 1; g1(t); g0(); }"
    yield "regx|pref|ret", "int F(int* p) { int t = p[0] + p[1]; p[2] = 0; return t; }"
    yield "regx|pref|none", "void F(int* p) { int t = p[0] + p[1]; p[2] = 0; p[3] = t; }"
    yield "regx|ptr|two_ptrs", "void F(S* p) { S* a = p->p; S* b = a->p; b->i = a->i; }"
    yield "regx|ptr|two_ptrs_swap", "void F(S* p) { S* a = p->p; S* b = a->p; int t = a->i; b->i = t; }"
    yield "regx|window|param_live", "void F(int* p, int* q, int* r) { int b = r[0]; int a = p[0]; q[0] = a; q[1] = b; q[2] = 1; }"
    yield "regx|window|param_copied", "void F(int* p, int* q, int* r) { int* qq = q; int b = r[0]; int a = p[0]; qq[0] = a; qq[1] = b; }"
    yield "regx|gap|after_call_used", "void F(int* q) { int a = gi(); int b = a * 3; q[0] = b; q[1] = a; }"
    yield "regx|float|ab","float F(float* p) { float a = p[0] * p[1]; float b = p[2] * p[3]; return a * a + b; }"
    yield "regx|float|ba_decl", "float F(float* p) { float b = p[2] * p[3]; float a = p[0] * p[1]; return a * a + b; }"


def fam_sched():
    """instruction order inside a block (Schedule 100bf7e0, after register allocation): static priority = B (sets
    the final jcc's flags) << 23 + L (reads memory) << 15 + successors << 10 + height << 5 + critical << 1; ready list
    by priority, ties by the IL (source) order; a fusible cmp/test/add/sub/and/inc/dec feeding only the region's jcc
    is held until right before the jcc; calls / labels / branches are walls."""
    yield "sched|tie|xy", "int F(int a, int b, int c, int d) { int x = a ^ b; int y = c & d; return x | y; }"
    yield "sched|tie|yx", "int F(int a, int b, int c, int d) { int y = c & d; int x = a ^ b; return x | y; }"
    yield "sched|load|alu_first", "int F(int* p, int a, int b) { int x = a ^ b; int y = p[0]; return x + y; }"
    yield "sched|load|load_first", "int F(int* p, int a, int b) { int y = p[0]; int x = a ^ b; return x + y; }"
    yield "sched|height|short_first", "int F(int a, int b, int c, int d, int e) { int x = d ^ e; int y = ((a & b) | c) ^ d; return x + y; }"
    yield "sched|height|long_first", "int F(int a, int b, int c, int d, int e) { int y = ((a & b) | c) ^ d; int x = d ^ e; return x + y; }"
    yield "sched|succ|xy", "void F(int a, int b, int c, int d, int* p) { int x = a ^ b; int y = c ^ d; p[0] = x; p[1] = y; p[2] = y; }"
    yield "sched|succ|xy_one", "void F(int a, int b, int c, int d, int* p) { int x = a ^ b; int y = c ^ d; p[0] = x; p[1] = y; }"
    yield "sched|fuse|cmp_early", "int F(int a, int b, int c) { bool k = a < b; int t = c ^ 5; if (k) g1(t); return t; }"
    yield "sched|fuse|cmp_late", "int F(int a, int b, int c) { int t = c ^ 5; if (a < b) g1(t); return t; }"
    yield "sched|fuse|test", "int F(int a, int c) { bool k = (a & 8) != 0; int t = c ^ 5; if (k) g1(t); return t; }"
    yield "sched|fuse|cmp_global", "int F(int a, int c) { extern int gv; bool k = a < gv; int t = c ^ 5; if (k) g1(t); return t; }"
    yield "sched|fuse|cmp_imm_mem", "int F(int* a, int c) { bool k = *a < 5; int t = c ^ 5; if (k) g1(t); return t; }"
    yield "sched|store|xy", "void F(int* p, int* q, int a, int b) { p[0] = a; q[0] = b; }"
    yield "sched|store|yx", "void F(int* p, int* q, int a, int b) { q[0] = b; p[0] = a; }"
    yield "sched|store|load_after_store", "int F(int* p, int* q, int a) { p[0] = a; return q[0]; }"
    yield "sched|load|alu_first2", "int F(int* p, int a, int b) { int x = a * b; int y = p[0]; return x + y * y; }"
    yield "sched|load|load_first2", "int F(int* p, int a, int b) { int y = p[0]; int x = a * b; return x + y * y; }"
    yield "sched|flags|mem_cmp_lea", "int F(int* a, int c) { bool k = *a < 5; int t = c + 5; if (k) g1(t); return t; }"
    yield "sched|flags|mem_cmp_lea_late", "int F(int* a, int c) { int t = c + 5; if (*a < 5) g1(t); return t; }"
    yield "sched|flags|reg_cmp_lea", "int F(int a, int b, int c) { bool k = a < b; int t = c + 5; if (k) g1(t); return t; }"
    yield "sched|twice|xy", "void F(int a, int b, int c, int d, int* p) { int x = a ^ b; int y = c & d; p[0] = x + y; p[1] = x - y; }"
    yield "sched|twice|yx", "void F(int a, int b, int c, int d, int* p) { int y = c & d; int x = a ^ b; p[0] = x + y; p[1] = x - y; }"
    yield "sched|twice|lea_xy", "void F(int a, int b, int c, int d, int* p) { int x = a + 4; int y = c + 8; p[0] = x * y; p[1] = x - y; }"
    yield "sched|twice|lea_yx", "void F(int a, int b, int c, int d, int* p) { int y = c + 8; int x = a + 4; p[0] = x * y; p[1] = x - y; }"
    yield "sched|wall|call","int F(int a, int b) { int x = a ^ 7; g0(); int y = b ^ 9; return x + y; }"


def fam_zreg():
    """a zero held in a register vs an immediate 0 (nearfix 2026-12-19, 0x141a33e40): when NColor gives the constant 0
    a register (zero stores through memory are worth 1 each, c2scope immcand.md 7.2), LateGlobalOptimize rewrites EVERY
    later immediate 0 it dominates to that register, compares included (`cmp byte [m], sil`, `cmp qword [m], rsi`);
    a compare BEFORE the register's first definition stays `cmp [m], 0` (st0x3_after). Measured: many0_* use the
    register, few0_* / st0x* (stores before any call) keep immediates."""
    H = "#include <string.h>\n"
    body = lambda mid: H + ("void F(S* p, char* s, unsigned __int64* n) { g0(); p->i = 0; g0(); p->u = 0; g0(); "
                            "p->q = 0; " + mid + " g0(); p->i = 0; g1(0); }")
    yield "zreg|many0|strlen", body("g1((int)strlen(s));")
    yield "zreg|many0|loop", body("for (unsigned __int64 i = 0; i < *n; ++i) g1((int)i);")
    yield "zreg|many0|ifcmp", body("if (*n > 0) g0();")
    yield "zreg|many0|strloop", body("__int64 k = -1; do ++k; while (s[k] != 0); g1((int)k);")
    yield "zreg|few0|strlen", H + "void F(S* p, char* s, unsigned __int64* n) { g0(); p->i = 0; g1((int)strlen(s)); }"
    yield "zreg|st0x3|before", H + ("void F(S* p, char* s, unsigned __int64* n) { p->i = 0; g0(); p->u = 0; g0(); "
                                    "p->i = 0; g0(); g1((int)strlen(s)); if (*n > 0) g0(); }")
    yield "zreg|st0x3|after", H + ("void F(S* p, char* s, unsigned __int64* n) { g0(); g1((int)strlen(s)); "
                                   "if (*n > 0) g0(); p->i = 0; g0(); p->u = 0; g0(); p->i = 0; g0(); }")
    yield "zreg|ptr0|loops", H + ("void F(S* p, char* s, unsigned __int64* n) { S* t = p->i ? p->p : 0; g0(); gp(t); "
                                  "g1((int)strlen(s)); if (*n > 0) g0(); for (unsigned __int64 i = 0; i < *n; ++i) "
                                  "g1((int)i); for (int j = 0; j < p->i; ++j) g1(j); }")


def fam_mulord():
    """which operand of a commutative SSE op is copied (`movaps d, X; mulps d, Y`) when both stay live (nearfix
    2026-12-19): the intrinsic's operand order does NOT matter (ab == ba); the copied one is the operand DEFINED LATER
    in IL order (ab_both_live: b, ab_bdef_first: a). Lever for `movaps x, A; mulps x, B` vs the game's `movaps x, B;
    mulps x, A`: swap the definition order of A and B (statement order / evaluation order), not the call's operands.
    c2 reading (2026-12-19, porting doc 13.1): LoLegalize 10145ae0 copies the FIRST source; PpCommutativePeep 10199810
    (addps/mulps/ss/sd only) swaps `r = A; d = r op B` to fold a load; the first-source order follows symbol creation:
    on real drafts a dead local (key `mulord|dead`, why.py lever expr:mulord) flips it; statement order did not
    (0x141e4ce80 matched that way)."""
    H = "#include <xmmintrin.h>\n"
    use = "return _mm_add_ps(_mm_add_ps(r, a), b);"
    a_ = "__m128 a = _mm_add_ps(p[0], p[2]); "
    b_ = "__m128 b = _mm_sub_ps(p[1], p[3]); "
    yield "mulord|ab|a_first", H + "__m128 F(const __m128* p) { " + a_ + b_ + "__m128 r = _mm_mul_ps(a, b); " + use + " }"
    yield "mulord|ba|a_first", H + "__m128 F(const __m128* p) { " + a_ + b_ + "__m128 r = _mm_mul_ps(b, a); " + use + " }"
    yield "mulord|ab|b_first", H + "__m128 F(const __m128* p) { " + b_ + a_ + "__m128 r = _mm_mul_ps(a, b); " + use + " }"
    yield "mulord|ba|b_first", H + "__m128 F(const __m128* p) { " + b_ + a_ + "__m128 r = _mm_mul_ps(b, a); " + use + " }"
    yield "mulord|ab|a_live", H + "__m128 F(const __m128* p) { " + a_ + b_ + "__m128 r = _mm_mul_ps(a, b); return _mm_add_ps(r, a); }"
    yield "mulord|ab|b_live", H + "__m128 F(const __m128* p) { " + a_ + b_ + "__m128 r = _mm_mul_ps(a, b); return _mm_add_ps(r, b); }"
    yield "mulord|load|w_after_v", H + ("void F(__m128* p) { __m128 v = _mm_add_ps(p[0], p[1]); p[2] = v; __m128 w = p[5]; "
                                        "p[3] = _mm_mul_ps(v, w); p[4] = _mm_add_ps(v, w); }")
    yield "mulord|load|w_before_v", H + ("void F(__m128* p) { __m128 w = p[5]; __m128 v = _mm_add_ps(p[0], p[1]); p[2] = v; "
                                         "p[3] = _mm_mul_ps(v, w); p[4] = _mm_add_ps(v, w); }")


def fam_storebase():
    """S6 store-base lever (nearfix 2026-12-19, matched 0x14171ed10): two stores to one object through the same base
    with constant offsets are disambiguated (no edge: the scheduler may hoist the second one, and a load through
    another pointer that follows it); the same store written through a reference (another IL base) gets the edge and
    keeps the source order. These int probes give the same code all ways (one register chain leaves the scheduler no
    choice); the lever is measured on the real draft only (why.py sched:refstore: plain swap 4 rows, swap + ref 0)."""
    pre = "int F(S* p, S* q, int a, int b) { p->i = ((a * b + 7) * a) ^ b; "
    yield "storebase|same|plain", pre + "p->q = b; return q->arr[1] * a; }"
    yield "storebase|same|ref", pre + "__int64& r = p->q; r = b; return q->arr[1] * a; }"
    yield "storebase|same|ptr", pre + "__int64* r = &p->q; *r = b; return q->arr[1] * a; }"
    yield "storebase|swap|plain", "int F(S* p, S* q, int a, int b) { p->q = b; p->i = ((a * b + 7) * a) ^ b; return q->arr[1] * a; }"
    yield "storebase|swap|ref", ("int F(S* p, S* q, int a, int b) { __int64& r = p->q; r = b; p->i = ((a * b + 7) * a) ^ b; "
                                 "return q->arr[1] * a; }")


def fam_slots():
    """stack slots of locals that stay in memory (StackPack 100e1b40): elements visited by size ascending, then use
    count descending, then the one that reached its count first; a local joins the NEWEST colour it does not
    conflict with, else opens a new one; colours keep creation order (sorted by 1000 * uses / size only when the
    frame is over 128 bytes or has a /GS cookie); offsets ascend from the outgoing-argument area in colour order."""
    yield "slots|order|ab", "void F() { int a = 1; int b = 2; gp(&a); gp(&b); }"
    yield "slots|order|ba_decl", "void F() { int b = 2; int a = 1; gp(&a); gp(&b); }"
    yield "slots|order|ba_init", "void F() { int a; int b; b = 2; a = 1; gp(&a); gp(&b); }"
    yield "slots|uses|b_more", "void F() { int a = 1; int b = 2; gp(&a); gp(&b); gp(&b); }"
    yield "slots|size|i64_int", "void F() { __int64 a = 1; int b = 2; gp(&a); gp(&b); }"
    yield "slots|size|char_int", "void F() { int a = 1; char b = 2; gp(&a); gp(&b); }"
    yield "slots|scope|blocks", "void F() { { int a = 1; gp(&a); } { int b = 2; gp(&b); } }"
    yield "slots|scope|function", "void F() { int a = 1; gp(&a); int b = 2; gp(&b); }"
    yield "slots|struct|two", "void F() { P3 a; a.x = 1; P3 b; b.x = 2; gp(&a); gp(&b); }"
    yield "slots|struct|two_swap", "void F() { P3 b; b.x = 2; P3 a; a.x = 1; gp(&a); gp(&b); }"
    yield "slots|big|sorted", "void F() { int a = 1; char buf[160]; int b = 2; gp(&a); gp(buf); gp(&b); gp(&b); gp(&b); }"
    yield "slots|big|sorted_a", "void F() { int a = 1; char buf[160]; int b = 2; gp(&a); gp(&a); gp(&a); gp(buf); gp(&b); }"


def fam_licm():
    """loop-invariant load of a stack object's member (2026-12-19 sweep 61-150, 0x140f64c80 / 0x140f65360 /
    0x140481c80: the game compares `cmp rax, qword ptr [rbp - 0x60]` INSIDE the hash-chain loop, ours hoists the
    load of key.pData into a register before the loop). Which construct keeps the read in the loop? The key lives in
    memory (its address goes to gp) and the loop walks a chain."""
    st = "struct E ; struct K { const char* p; bool operator==(const K& o) const { return p == o.p; } }; " \
         "struct E { K k; E* n; int v; };\n"         # one line starting "struct E ": _unit puts it in the prelude once
    pre = "int F(E* e, E* t) { K key; key.p = (const char*)gi(); gp(&key); "
    yield "licm|dowhile|member", st + pre + "do { if (e->k.p == key.p) return e->v; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|op", st + pre + "do { if (e->k == key) return e->v; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|ref", st + pre + "const K& r = key; do { if (e->k.p == r.p) return e->v; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|while|member", st + pre + "while (e && e != t) { if (e->k.p == key.p) return e->v; e = e->n; } return 0; }"
    yield "licm|for|break", st + pre + "E* r = 0; for (; e && e != t; e = e->n) { if (e->k.p == key.p) { r = e; break; } } return r ? r->v : 0; }"
    yield "licm|dowhile|result", st + pre + "E* r = 0; do { if (e->k.p == key.p) { r = e; break; } e = e->n; } while (e && e != t); return r ? r->v : 0; }"
    yield "licm|dowhile|store", st + pre + "do { if (e->k.p == key.p) return e->v; e->v++; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|ptrparam", st + "int F(E* e, E* t, const K* pk) { do { if (e->k.p == pk->p) return e->v; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|refparam", st + "int F(E* e, E* t, const K& key) { do { if (e->k.p == key.p) return e->v; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|refparam_op", st + "int F(E* e, E* t, const K& key) { do { if (e->k == key) return e->v; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|call", st + pre + "do { if (e->k.p == key.p) return e->v; g0(); e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|ptrstore", st + "int F(E* e, E* t, E** out) { K key; key.p = (const char*)gi(); gp(&key); do { if (e->k.p == key.p) return e->v; *out = e; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|qstore", st + pre + "do { if (e->k.p == key.p) return e->v; e->k.p = 0; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|charstore", st + pre + "do { if (e->k.p == key.p) return e->v; *(char*)e->n = 0; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|nostackaddr", st + "int F(E* e, E* t) { K key; key.p = (const char*)gi(); do { if (e->k.p == key.p) return e->v; e = e->n; } while (e && e != t); return 0; }"
    yield "licm|dowhile|nested", st + pre + "if (e && e->n) { do { if (e->k.p == key.p) return e->v; e = e->n; } while (e && e != t); } return 0; }"


FAMILIES = {"licm": fam_licm, "reg": fam_reg, "regx": fam_regx, "sched": fam_sched, "slots": fam_slots,"cmp": fam_cmp, "arith": fam_arith, "cast": fam_cast, "access": fam_access, "logic": fam_logic,
            "loop": fam_loop, "call": fam_call, "switch": fam_switch, "sse": fam_sse, "float": fam_float, "ctx": fam_ctx, "opt": fam_opt,
            "optc": fam_optc, "hand": fam_hand, "zreg": fam_zreg, "mulord": fam_mulord,
            "storebase": fam_storebase}


def probes(fams):
    for f in fams:
        for key, body in FAMILIES[f]():
            if body:
                yield f, key, body


def _unit(items):
    """one TU: prelude + every probe renamed to extern "C" P<n> (each its own function, never called)"""
    out, names = [PRELUDE], []
    if any(it[0] == "hand" for it in items):
        out[0] += HAND_DECLS
    for n, (fam, key, body) in enumerate(items):
        inc = ""
        if body.startswith("struct W1 ") and "struct W1 " not in out[0]:
            st, body = body.split("\n", 1)
            out[0] = out[0] + st + "\n"
        elif body.startswith("struct W1 "):
            body = body.split("\n", 1)[1]
        if body.startswith("struct E ") and "struct E " not in out[0]:
            st, body = body.split("\n", 1)
            out[0] = out[0] + st + "\n"
        elif body.startswith("struct E "):
            body = body.split("\n", 1)[1]
        if body.startswith("#include"):
            inc, body = body.split("\n", 1)
            if inc not in out[0]:
                out[0] = inc + "\n" + out[0]
        nm = "P%d" % n
        # the probed function is the LAST "F(" definition in the body (helpers like G() wrap a call to F)
        if "G(" in body:
            body = re.sub(r"\bF\(", "F_%d(" % n, body)
            body = body.replace("float G(", 'extern "C" float %s(' % nm, 1)
        else:
            body = 'extern "C" ' + body.replace(" F(", " %s(" % nm, 1)
        out.append(body)
        names.append(nm)
    return "\n".join(out) + "\n", names


LINE = re.compile(r"^\s+[0-9a-f]{5}\s+(?:[0-9a-f]{2}\s)+\s*(\S.*)$")


def parse_cod(text, frames=None):
    """{function name: [instruction text, ...]} from a /FAc listing. Long instructions wrap their bytes: the first line
    has the offset and some bytes only, the next line the remaining bytes and the instruction. frames (a dict, optional)
    gets {function name: {"a$": 48, ...}}: the listing's frame-offset lines before each PROC (stack slots)."""
    funcs, cur, pend = {}, None, {}
    for ln in text.splitlines():
        m = re.match(r"^(\w+\$\d*)\s+=\s+(-?\d+)\s*$", ln)
        if m and not cur:
            pend[m.group(1)] = int(m.group(2))
            continue
        m = re.match(r"^(\w+)\s+PROC", ln)
        if m:
            cur = m.group(1)
            funcs[cur] = []
            if frames is not None:
                frames[cur] = pend
            pend = {}
            continue
        if cur and re.match(r"^%s\s+ENDP" % re.escape(cur), ln):
            cur = None
            continue
        if not cur or not ln.startswith((" ", "\t")):
            continue
        body = ln.split(";")[0]
        m = re.match(r"^\s+[0-9a-f]{5}\t", body)
        if m:
            body = body[m.end():]
        elif not re.match(r"^\t+[0-9a-f]{2}[ \t]", body):
            continue
        parts = body.split("\t")
        # bytes column first, then the instruction (mnemonic \t operands)
        rest = [x for x in parts if x.strip()]
        if not rest:
            continue
        if re.fullmatch(r"(?:[0-9a-f]{2}\s*)+", rest[0].strip()):
            rest = rest[1:]
        ins = re.sub(r"\s+", " ", " ".join(rest)).strip()
        if not ins or re.fullmatch(r"(?:[0-9a-f]{2}\s*)+", ins):
            continue
        ins = re.sub(r"^fatret\b", "ret", ins)
        funcs[cur].append(ins)
    return funcs


def norm(ins):
    """stable text: local labels and data symbols abstracted, numbers kept"""
    s = re.sub(r"\$L[NL]\d+@\w+", "L", ins)
    s = re.sub(r"__real@[0-9a-f]+", "CONST", s)
    s = re.sub(r"\b(?:SHORT|DWORD PTR|QWORD PTR|WORD PTR|BYTE PTR|XMMWORD PTR|FLAT:)\s*", lambda m: m.group(0).lower(), s)
    return s


def compile_batch(items, procs=2):
    p = in_project("local/f4check")
    if p not in sys.path:
        sys.path.append(p)
    import rccl  # noqa: F401  (sets the compiler's folder)
    import msvc11
    src, names = _unit(items)
    with tempfile.TemporaryDirectory(prefix="cppprobe_") as d:
        with open(os.path.join(d, "u.cpp"), "w", encoding="utf-8") as fh:
            fh.write(src)
        rc, out = msvc11.run(["/c", "/nologo", "/FAc", "/Fau.cod", "/w"] + FLAGS + ["u.cpp", "/Fou.obj"], cwd=d)
        cod = "" if rc else open(os.path.join(d, "u.cod"), encoding="latin-1").read()
    if rc:
        if len(items) == 1:
            return [{"key": items[0][1], "family": items[0][0], "src": items[0][2], "asm": None,
                     "error": (out or "").strip().splitlines()[-1][:200] if out else "?"}]
        return [r for it in items for r in compile_batch([it], procs)]      # one bad construct must not lose the batch
    frames = {}
    funcs = parse_cod(cod, frames)
    res = []
    for (fam, key, body), nm in zip(items, names):
        asm = funcs.get(nm)
        res.append({"key": key, "family": fam, "src": body, "asm": [norm(x) for x in asm] if asm is not None else None})
        if fam == "slots":
            res[-1]["frame"] = frames.get(nm, {})
    return res


def run(fams, batch=400, procs=2):
    items = list(probes(fams))
    chunks = [items[i:i + batch] for i in range(0, len(items), batch)]
    t0, n = time.time(), 0
    with open(PROBES, "a", encoding="utf-8") as fh, ThreadPoolExecutor(procs) as ex:
        for res in ex.map(compile_batch, chunks):
            for r in res:
                r["t"] = time.time()
                fh.write(json.dumps(r) + "\n")
                n += 1
    print("probes %d in %d batches, %.0f s" % (n, len(chunks), time.time() - t0))
    index()


def index():
    by = collections.defaultdict(list)
    rows = []
    os.makedirs(os.path.dirname(INDEX), exist_ok=True)
    for ln in open(PROBES, encoding="utf-8"):
        r = json.loads(ln)
        if not r.get("asm"):
            continue
        sig = " | ".join(r["asm"])
        by[sig].append(r["key"])
        rows.append(r)
    idx = {"by_asm": {s: sorted(set(k)) for s, k in by.items()}}
    json.dump(idx, open(INDEX, "w", encoding="utf-8"), indent=0)
    cls = [v for v in idx["by_asm"].values() if len(v) > 1]
    print("probes with code %d, distinct code %d, equivalence classes %d (constructs in them %d)" % (
        len(rows), len(by), len(cls), sum(len(v) for v in cls)))


def table():
    if not os.path.exists(INDEX) or os.path.getmtime(INDEX) < os.path.getmtime(PROBES):
        index()
    return json.load(open(INDEX, encoding="utf-8"))["by_asm"]


def show(text):
    last = {}
    for ln in open(PROBES, encoding="utf-8"):
        r = json.loads(ln)
        if text in r["key"]:
            last[r["key"]] = r
    for k, r in last.items():
        print("%s\n    %s\n    -> %s" % (k, r["src"].replace("\n", " "), " | ".join(r["asm"]) if r.get("asm") else r.get("error")))


def stats():
    idx = table()
    fam = collections.Counter()
    for s, ks in idx.items():
        for k in ks:
            fam[k.split("|")[0]] += 1
    print("constructs per family:", dict(fam))
    big = sorted(idx.items(), key=lambda kv: -len(kv[1]))[:12]
    for s, ks in big:
        print("%3d constructs | %s\n      e.g. %s" % (len(ks), s[:110], ", ".join(ks[:5])))


def lookup(asm):
    idx = table()
    q = " | ".join(norm(x.strip()) for x in asm.split("|"))
    print(idx.get(q) or "no construct produces exactly this code")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--families", default=",".join(FAMILIES))
    ap.add_argument("--batch", type=int, default=400)
    ap.add_argument("--procs", type=int, default=2)
    a = ap.parse_args()
    if a.cmd == "run":
        run(a.families.split(","), a.batch, a.procs)
    elif a.cmd == "index":
        index()
    elif a.cmd == "stats":
        stats()
    elif a.cmd == "show":
        show(a.arg)
    elif a.cmd == "lookup":
        lookup(a.arg)
