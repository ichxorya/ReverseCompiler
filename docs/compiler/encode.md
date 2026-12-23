# c2.dll 17.00.61030 x64 encoder: decision table (stage 3 of c2_inverse_plan.md)

Source: Ghidra decompile fn/, data tables read straight from bin/c2.dll (PE32, base 0x10000000) with PDB public
addresses. Marks: [C] read in code, [I] inferred. The generator is not kept in the repo; every table below is
re-derivable from the VAs given.

## 1. Where the encoder is

The encoder is **table driven**, not a per-opcode switch. The "IL machine opcode" the encoder sees is the machine
opcode number in `tuple+8` (0..0x4f4, 1269 entries: the x86/x64 mnemonic space, e.g. 0x3 = add, 0x13b = mov, 0x114 = lea,
0x2d6 = vaddpd). Everything above 0x4f4 in `tuple+8` is an operand-kind opcode (OPREG 0x4fb, OPICONST 0x4f7, ...) [C].

- `Encode` 100c0a30 [C]: walks the function's tuple list (`tuple+4` = next, start `**(func+8)+0x1c`). Per tuple it
  sets the line-number state, then switches on the tuple kind byte (`tuple+0xc`): kinds 0xc..0x15 and 0x1f call
  `decode()` (100c0f50) (or `WvmDecode` 100c42b0 when the WVM/managed target flag `tls+0x123f4` is set); kind 0x16
  (opcode 0x59f) ends the function; kind 0x17 = function ENTRY (symbol, pads to the symbol offset with 0xCC
  (x64) or 0, writes the function header for WVM); kind 0x1a = LABEL (sets the running offset from the
  label). The `decode()` result (byte count 0..0x40) is copied into the COFF DATABUF (`coffemit.c:0xc68` asserts
  space) and the running offset advances [C]. Encode never chooses forms; `EncSetOffsets`/`EncLengthenBranches` (1011bd10,
  1011b560) pick short/long branch lengths before it by setting the branch tuple's size field (`tuple+0x10`) [I from names; not
  read in detail].
- `decode(tagFUNC*, Tuple*, char* out, long off, int fixups, tagSYMBOL*, DATABUF*)` 100c0f50, 2845 B [C]. The
  big function: prefix selection, REX computation, template walk, ModRM/SIB (`makeEA` 100c2d20), immediates
  (`immed` 100c36d0, `value` 100c3f00, `immedcall` 100c45f0, `labelimagebase` 100c3f80), COFF relocs
  (`CoffGetNextRelocCommon`). If the tuple kind (`tuple+0xc`) is not 0xc (plain instruction) it first jumps via
  `jt 0x100c2858[kind-0xc]` (0xe CALL-ish 100c165f, 0xf RETURN-ish 100c1aa2, 0x11 BRANCH-ish 100c1984, 0x12 100c1192,
  0x13/0x14 102d7ec9/102d7e40, 0x15 100c118b) [C jump table; target roles I].
- `MapOpcode` 100c0750 [C]: if the AVX flag (`tls+0x850 -> +0x364`) is set, replaces a legacy SSE opcode n by
  `Vex_Opcodes[n]` (int table 0x1000c788; 287 pairs, e.g. addpd 4 -> vaddpd 0x2d6). Full list: vex_map.json.
  decode() calls it again to rewrite opcodes inside special cases (0x328, 0x33d).

## 2. Per-opcode data (all [C], read from the DLL)

| table | VA | stride | meaning |
|---|---|---|---|
| `Opcode_name` | 0x100226e8 | 4 (char*) | mnemonic string (used by MdPrintOpcode 10251e10) |
| `Opcode_dope` | 0x10009fd8 | 8 (int64) | flags, see below |
| `Opcode_oprnum` | 0x1000db60 | 1 | number of operands (source+dest as listed in the tuple) |
| `Opcode_numdsts` | 0x1000e058 | 1 | number of destinations (100 = none/special) |
| `Opcode_byte2` | 0x1000e550 | 1 | second opcode byte or the ModRM /digit (stored <<3 as "ext") or trailing imm predicate |
| `Opcode_form` | 0x1000ea48 | 6 (FORM_TEMPLATE) | up to 5 template form bytes, tried in order |
| `Opcode_opbyte` | 0x10010810 | 6 (OPBYTE_TEMPLATE) | the opcode byte belonging to each template |
| `Vex_Opcodes` | 0x1000c788 | 4 | legacy -> VEX opcode (MapOpcode) |

Templates: for opcode n, `decode` starts at `form[6n]/opbyte[6n]`, runs the form handler selected by `form & 0x1f`; if the
handler's operand-kind test fails it does `form++, opbyte++` and retries (`goto LAB_100c12ba`) [C]. The first
template whose test passes is emitted; form 0x01 (general ModRM) accepts anything, so it is the last resort. 1208 of the
1269 opcodes have at least one template; the other 61 are abstract pseudo-ops that never reach decode (_first, _emit,
_cmppd, _addxd, cmov, fcmov, LDZERO..., esc, _jmp1632) [I]. Their names are in the per-opcode table's omitted rows.

Template distribution (first template): form 0x01 (modrm general) 773 ops, 0x07 (no operands) 111, 0x0d (opcode-specific)
134, 0x17 (SSE cmp predicate) 64, 0x14 (acc,imm) 15, 0x16 (SSE shift imm) 20, the rest 1-17 each.

Form byte bits: 0x1f = form code, 0x80 = "w": `opcode |= 1` when operand size != 1 and not `dope&1` (end of
decode, LAB_100c13d8) [C]; 0x40 = form specific (direction bit |=2 in form 0x01: reg operand is destination;
selects the 16-bit variant in forms 0x0f / 0x15) [C]; 0x20 = form specific (imm8 sign-extension allowed in forms
0x02 / 0x14) [C].

### dope (low dword = `Opcode_dope[2n]`, high dword = `DAT_10009fdc[8n]`)

Low: 0x1 byte-only / no w-bit, skip 66 [C]; 0x10 `0F` escape [C]; 0x20 no-66-for-16-bit [C]; 0x200 x87 WAIT (9B) prefix [C]; 0x800 operands stored
reversed in the tuple (src list at +0x34/+0x30 swapped; lea, mov) [C]; 0x8000 `F3 0F`; 0x100000 `66 0F`; 0x200000 `F2 0F`;
0x20000 `0F 0F` + suffix opcode byte (3DNow) [C]; 0x80000 `0F 38` or `0F 3A` (the 0F 3A set is the op list
0x23d..0x256, 0x26e..0x275, 0x2d4/2d5 [C]); 0x2000000 `0F 01` [C]; 0x10000 LOCK (F0) [C]; 0x400000 emit 66 unless the register
operand is MMX (ids 0x68..0x6f) [C]; 0x4000000 VEX encoding (`encodeAVXPrefix`) [C]; 0x8000000 reorder operand list for VEX 3-operand
(oprnum-1, shift pointers) [C].
High: 0x1 VEX [C]; 0x8 commutative: if src1 is not a register swap the two sources (decode start) [C]; 0x20 not encodable -> error stub [C];
0x40 VEX.L = 1 (256-bit) [C]; 0x100 two opcode bytes (opbyte then `Opcode_byte2`) [C]; 0x200 HLE prefix: F2 (xacquire, op < 0x4ec) or F3 (xrelease) [C].

### Prefixes, REX, operand size (decode head) [C]

- Size = tuple type word `tuple+0x10 & 0xfff`. Size 2 and not (dope & 0x21) -> emit 66.
- Segment override from `tuple.operand+0x1c >> 10 & 7` -> 26/2E/36/3E/64/65.
- REX base 0x40 in `tls+0x115cc`. Size 8 gives REX.W (0x48) for every op in the generic path except the exempt set (default-64-bit ops:
  0x74, 0xe7, 0xe9, 0x11a, 0x160 -> none; 0xe8, 0xea, 0x2c5..0x2c7 -> plain 0x08/0x40 form); float types (type class 5 / 0xc..0xe with size < 0x11) get no W except ops 0x13e/0x328 and the 0x13f..0x255 range. Exact rule is the switch at 100c168b (index table 0x100c2880 = op-0x74, jt 0x100c2870) plus the type test at 100c1640.
- Extended registers: `register id` (+0x2c per entry in the reg table `tls+0x113f4`, stride 100) 8..15 sets REX.B (0x01) / REX.R (0x04) / REX.X (0x02) in makeEA and forms 5/6; ids >= 0xf (xmm8+) use 0x40.

## 3. Form handlers (the decision conditions) [C unless marked]

Dispatch: `switch(form & 0x1f)` at 100c12fe, `jmp [eax*4 + 0x100c26b8]`.

| form | name | condition / emission |
|---|---|---|
| 0x00 | invalid | halt_baddata (no template) |
| 0x01 | modrm general | oprnum==1: modrm, reg field=byte2>>3 (opcode extension); else if dst is OPREG(0x4fb): modrm(rm=src, reg=dst); if form&0x40 opcode/=2 (direction bit). else modrm(rm=dst, reg=src). Always matches (last resort). |
| 0x02 | modrm + imm | applies only when src is ICONST(kind 7), CODEADDR(4), DATAADDR(3, op!=0x4fc) or EA op 0x502/0x503; modrm(rm=dst, reg=byte2>>3) then immed(); size clamped to 4 for 64-bit (imm32 sign-ext), except mov(0x13b) with dst non-register; form&0x20 lets immed() shrink to imm8 sign-extended (80/83 group). |
| 0x03 | moffs / A0-A3 | dst is accumulator-class reg (parent reg id 1, !=0x41) and src is EA op 0x504 (or reverse) -> FUN_102d8014/8042 (mov al/ax/eax/rax,[abs]) |
| 0x04 | push imm | dst kind in {ICONST,CODEADDR,DATAADDR(!=0x4fc)}: immed(dst); EA kind 5 -> FUN_102d7ffe |
| 0x05 | reg,imm opcode+r | dst is OPREG 0x4fb: opbyte/=reg&7 (REX.B if reg>=8, REX bit 0x40 if r>=0xf), /8 if size>1, imm via immed(); mov r64,imm: if size 8 and imm is a sign-extended int32 it breaks to the next template (C7 /0), else imm64 |
| 0x06 | opcode+r | dst is OPREG, size!=1: opbyte/=reg&7 (+REX.B for r8-r15); no modrm (bswap, push/pop r, xchg) |
| 0x07 | no operands | opcode bytes only; if byte2!=0 FUN_102d8b06 (second byte) |
| 0x08 | rel8 | size==1 and operand kind CODEADDR(4)/op 0x508: immed(...,1,-1) (short jmp/jcc/loop); op 0x502 remapped via MapOpcode(0x507) first; otherwise next template |
| 0x09 | rel32 | size<5, operand CODEADDR/0x508: rel32; if EXTERNAL(0x505,sym kind 4) or INTERNAL(0x506, other function) emits COFF REL32 reloc (type 4) via CoffGetNextRelocCommon, else immed(...,4,0); op 0x502 -> FUN_102d8392 |
| 0x0a | far ptr16:32 | size==6 -> FUN_102d8196 |
| 0x0b | mov sreg | dst OPREG with id 0x45..0x4a (segment regs): makeEA(rm=src, reg=sreg&7), opcode/=2; or src sreg -> FUN_102d80e5 |
| 0x0c | push/pop sreg | operand OPREG id>0x44 -> FUN_102d8112 |
| 0x0d | opcode-specific | sub-switch on opcode number (tables A/B/S1, see below) |
| 0x0e | x87 modrm/st | oprnum==1: modrm reg=byte2>>3; else if src is OPREG: modrm(reg=byte2>>3) with st(i) in rm; else general |
| 0x0f | x87 mem/st 2-op | like 0xe but both operands OPREG -> modrm; else if form&0x40: size==2 -> opcode/=4 else size==8 -> /=4 |
| 0x10 | x87 memory | modrm(rm=op0, reg=byte2>>3) |
| 0x11 | opcode+byte2 | emits Opcode_byte2 right after the opcode byte (rep-prefixed string ops: F3 A4 etc.) |
| 0x12 | shift group | modrm(rm=op0, reg=byte2>>3); count: OPREG(CL) -> opcode/=opbyte[1]; ICONST 1 -> /=0x10 (D0/D1 form); else imm8 |
| 0x13 | unary group F6/F7 | modrm(rm=op0, reg=byte2>>3), no second operand (mul/div/imul-1op/cmpxchg8b) |
| 0x14 | acc,imm short | dst OPREG of accumulator family (parent reg id 1, !=0x41) and src ICONST/CODEADDR/DATAADDR: immed(src) directly (add eax,imm32 = 05 id); if form&0x20 and src is ICONST fitting int8 and size>=4 (or 2 w/o flag 0x40) -> next template (83 /0 ib shorter); EA src -> FUN_102d7fbe |
| 0x15 | x87 st(0) op | dst reg id 0x4b (st0): src reg id !=0x4b -> opcode/=4 variants (d8/dc), swaps; falls to 0x10 modrm path |
| 0x16 | SSE shift imm | src ICONST: modrm(rm=op0, reg=byte2>>3) + imm8 (opbyte[1] variant used when src is not ICONST: register-count form) |
| 0x17 | SSE cmp predicate | modrm(rm=op0,reg=op1) then Opcode_byte2 emitted as trailing imm8 predicate (cmpeqpd etc. -> cmppd+imm) |
| 0x18 | S: modrm rm=op1 reg=op1reg | pTVar15=reg(op1); makeEA(op1 as rm) |
| 0x19 | S: modrm(op0 rm, op1 reg)+imm(op2) | makeEA(rm=op0, reg=op1reg) then immed(op2 as imm8) (shld/ pshuf/ palignr...) |
| 0x1a | S: modrm(op1 rm, op0 reg)+imm | makeEA(rm=op1, reg=op0reg) then immed(second src) (imul r,r/m,imm style) |
| 0x1b | jcc/setcc-by-opcode | opbyte/= (opcode+0x8a)&0xff  (condition-code derived from the opcode number), then general modrm |
| 0x1c | S: modrm + shift count | makeEA(rm=op0, reg=op1reg); count: OPREG -> opcode/=1 else imm8 appended (shld/shrd) |
| 0x1d | S: modrm(op0 rm, reg=op1 reg) | store direction general: reg field = register number of op1 |
| 0x1e | movzx/movsx style | size!=1: reg,reg combos set REX bits (0x44 etc.), reg number of src into reg field, else falls to 1 |
| 0x1f | general + trailing byte | a flag is set: after modrm emit byte from src list (+4 tuple); then form 1 |

Operand kind tests used in the conditions: kind byte `tuple+0xc`: 1 = REG, 3 = DATAADDR, 4 = CODEADDR, 5 = EA, 7 = ICONST [I from il_tuple.md,
confirmed by use]; operand opcode `tuple+8`: 0x4fb = machine register operand (id at `[tuple+0x28]+0x20`, hardware number at `[..]+0x2c`), 0x4f7 = integer
constant (value at +0x28), 0x4fc = local/based symbol (not an immediate), 0x502/0x503 = symbol-offset immediates (0x502 <-> 0x507 via MapOpcode), 0x504 = absolute memory,
0x505 = external code symbol, 0x506 = internal code symbol, 0x508 = label-relative [I]. Register ids: 1..: GPR families (parent id at `[reg+0xc]+0x20`,
id 1 = accumulator family), 0x45..0x4a segment regs, 0x4b x87 st0, 0x53..0x67 x87/MMX, 0x68..0x6f MMX, 0x70..0x7f / 0x90..0x15f xmm/ymm [I].

## 4. Form 0x0d sub-dispatch (opcode specific)

For each opcode whose first template is form 0x0d the handler indexes a byte table by opcode number [C addresses, case semantics C/I]:
- op in 0x54..0xff: byte `0x100c2b02+op` -> jt 0x100c2ad0 (table A; value > 0xf = default -> next template);
- op 0x121: form 0x1d; 0x100/0x212: special-cased before (0x100 -> `rst`-style imm5 into opcode, 0x212 = ret, CoIsLoneRet);
- op in 0x122..0x22c: byte `0x100c287e+op` -> jt 0x100c2970 (table B; value 0xc = default);
- op 0x22d: form 0x18; op in 0x247..0x374: byte `0x100c2511+op` -> jt 0x100c2714 (table S, 16 cases; 0x10 = default -> next template);
- op 0x375..0x377 and 0x379, 0x475: form 0x19; 0x46d/0x46e: modrm(reg=byte2>>3)+imm32; 0x46f..0x4e9: form 0x18; 0x4ea/0x4eb: form 0x1d; 0x4ed..0x4f4 (xrelease, xbegin, xabort, xend, xtest): jt 0x102d8ea8 [target roles I];
- ops 0x12..0x17 (bt, btc, btr, bts, lock_btr, lock_bts) are outside table A's range, so they fall to their second template (0F A3 /r style) [I; the BA /n ib imm form is not produced through this path - unresolved].

Table A (jt 0x100c2ad0):
| case | meaning |
|---|---|
| A0 | case0: src ICONST(7)->modrm+imm8 else template+1 (opbyte[1]) with reg=src reg |
| A1 | modrm(rm=op0, reg=reg(op1)) [form 1d] |
| A2 | general (form 1) |
| A3 | imm operand: CODEADDR pair->span()/labelimagebase else value(imm,size) (enter/int/ret imm16) |
| A4 | value(imm16) then imm8 (enter) |
| A5 | ret: CoIsLoneRet -> opcode|=1 if lone ret w/o pop else value(imm16,2) |
| A6 | size 8: |=4 (REX) [x87/ fild-like size select] |
| A7 | size 8: |=4 + modrm(ext=byte2|0x28>>3) |
| A8 | size!=8: |=2 ; modrm ext path (fistp/fld sizes) |
| A9 | op0 is OPREG: modrm rm=op0 reg=4 |
| Aa | op0 OPREG: |=4 then modrm ext path |
| Ab | src ICONST: modrm + imm packed into opcode (|=imm) e.g. int3/imm forms |
| Ac | modrm(rm=op1, reg=reg(op0)) + imm8 (3-op) |
| Ad | op1 opcode 0x4f7(iconst): opbyte=opbyte[1], emit byte; (lock/rep style) |
| Ae | op0 imm !=3: |=1, emit imm8 (int n) |
| Af | two-byte 0F + opbyte[1]|(op reg&0x1f), call/jmp near indirect via immedcall (reloc) else immed() |

Table B (jt 0x100c2970):
| case | meaning |
|---|---|
| B0 | modrm(op0 rm, reg=reg(op1)) [form 1d] |
| B1 | |=1 unless op0 is xmm/ymm (0x90..0x15f) |
| B2 | SSE movd/movq pick: xmm src -> |=0x10 etc (LAB_100c20dd) |
| B3 | |=0x10 unless op0 is xmm |
| B4 | movd/movq xmm<->gpr: rex.W 0x48 + 0F 6E/7E if 64-bit, F3 0F 7E (movq) otherwise, D6 for store |
| B5 | x87/MMX reg-reg: reg ids 0x53..0x67; |=2 / REX bits; builds modrm byte inline |
| B6 | NOP/padding: size n -> multi-byte NOP sequences (66 66 0F 1F 84 .. up to 15 B), memcpy from NopTable |
| B7 | if op0 is iconst-reg 0x4f7: opbyte[1], emit imm8 |
| B8 | modrm(rm=op1, reg=reg(op0)) + imm(op2) |
| B9 | modrm(rm=op1, reg=reg(op0)) + imm(op2), imm(op3) |
| Ba | emit F3 C3 (rep ret) via value(0xc3f3,2) |
| Bb | opcode|=8 then switchD_100c1c18::caseD_5 |

Table S (jt 0x100c2714):
| case | meaning |
|---|---|
| S0 | form18 |
| S1 | form19 |
| S2 | form1a |
| S3 | form1b |
| S4 | form1c |
| S5 | form1d |
| S6 | form1e |
| S7 | form1f |
| S8 | modrm(op0, reg0)+imm8(op1)+imm8(op2) (extrq/insertq imm) |
| S9 | modrm(op1 rm, reg=reg(op0)) +imm(op2)+imm(op3) |
| Sa | op0 not reg: opcode+=2 (store dir) (needs xmm src) |
| Sb | opcode+=1 unless op0 is xmm |
| Sc | movq/movd rex.W selection (0x48), then xmm checks |
| Sd | |=0x10 unless op0 is xmm |
| Se | as B case 1 |
| Sf | movd/movq with MapOpcode(0x328)/(0x33d) rewrite |

## 5. Tail of decode [C]

After the template emits: (a) if dope low & 0x20000: append `opbyte` as a suffix byte; (b) if that flag is set: append the trailing imm byte from the source list; (c) for VEX ops
(`dope&0x4000000` or `hi&1`): `encodeAVXPrefix(tuple, out, REXbits&0xf, L)`, then an imm8/reg-in-imm byte for op sets {0x2e1,0x371,0x373,0x3ab}, 0x2e6.. (imm8 from src list), 0x41c/0x41d (`reg<<4 | reg2`),
0x41e..0x447 (`reg<<4`), 0x47c (imm32); (d) with fixups enabled, sets the relocation record size field (`tuple+8` of reloc 1..9 = 1..5 byte) and bumps the function's size counters; (e) REX byte is emitted last into place
(template with form code 0x11: REX goes after the first byte, else OR-ed into the REX slot) and the buffer is copied out.

## 6. Unresolved / caveats

- Forms 0x03, 0x04, 0x0a, 0x0b, 0x0c, 0x0d cases that jump into FUN_102d7ffe / 102d8014 / 102d8042 / 102d8093 / 102d80e5 / 102d8112 / 102d8196 / 102d8392 / 102d8b06 / 102d7fbe / 102d8afa (outlined parts of decode that the decompile
  split off): behavior inferred from names/neighbours [I], not read.
- Table S cases 0x0c..0x0f and A cases 6..8, 0xb..0xf descriptions are summaries of the decompiled lines, exact REX bit math not transcribed.
- jt 0x102d8ea8 targets (xbegin, xabort, xend, xtest, xrelease prefix ops) not dumped.
- The REX.W exemption list above is exact only for the 0x74..0x1d4 range; ranges 0x1d5.. (0x28e.., 0x2c4..0x2cb, 0x4e8) are summarized.
- Branch length selection (EncSetOffsets / EncLengthenBranches) and the call/jump fixup decision (form 0x08 vs 0x09, which only differ by `size`) were not read: the tuple's size word chooses rel8 vs rel32.
- IL level above this (which front/mid-end tuple opcode becomes which machine opcode) is isel, not the encoder; see pipeline.md.

## 7. Per-opcode table (generated, 1208 opcodes with templates)

Columns: opcode | name | oprnum/numdsts(-1 = special) | prefixes | templates as `form[+W D S flags]/opbyte` in try order | extra dope flags.

| op | name | n/d | prefix | templates | flags |
|---|---|---|---|---|---|
| 0x002 | adc | 2/1 |  | 0x14+WS/14 ; 0x02+WS/80 ; 0x01+WD/10 |  |
| 0x003 | add | 2/1 |  | 0x14+WS/04 ; 0x02+WS/80 ; 0x01+WD/00 |  |
| 0x004 | addpd | 2/1 | 66 0F | 0x01/58 |  |
| 0x005 | addps | 2/1 | 0F | 0x01/58 |  |
| 0x006 | addsd | 2/1 | F2 0F | 0x01/58 |  |
| 0x007 | addss | 2/1 | F3 0F | 0x01/58 |  |
| 0x008 | addsubpd | 2/1 | 66 0F | 0x01/d0 |  |
| 0x009 | addsubps | 2/1 | F2 0F | 0x01/d0 |  |
| 0x00a | and | 2/1 |  | 0x14+WS/24 ; 0x02+WS/80 ; 0x01+WD/20 |  |
| 0x00b | andnpd | 2/1 | 66 0F | 0x01/55 |  |
| 0x00c | andnps | 2/1 | 0F | 0x01/55 |  |
| 0x00d | andpd | 2/1 | 66 0F | 0x01/54 |  |
| 0x00e | andps | 2/1 | 0F | 0x01/54 |  |
| 0x00f | bsf | 2/-1 | 0F | 0x01/bc | operands reversed in tuple |
| 0x010 | bsr | 2/-1 | 0F | 0x01/bd | operands reversed in tuple |
| 0x011 | bswap | 1/1 | 0F | 0x06/c8 |  |
| 0x012 | bt | 2/-1 | 0F | 0x0d/ba->no sub-case ; 0x01/a3 |  |
| 0x013 | btc | 2/-1 | 0F | 0x0d/ba->no sub-case ; 0x01/bb |  |
| 0x014 | btr | 2/-1 | 0F | 0x0d/ba->no sub-case ; 0x01/b3 |  |
| 0x015 | bts | 2/-1 | 0F | 0x0d/ba->no sub-case ; 0x01/ab |  |
| 0x016 | lock_btr | 2/-1 | F0 0F | 0x0d/ba->no sub-case ; 0x01/b3 |  |
| 0x017 | lock_bts | 2/-1 | F0 0F | 0x0d/ba->no sub-case ; 0x01/ab |  |
| 0x018 | call | 1/-1 |  | 0x09/e8 ; 0x0a/9a ; 0x01/ff |  |
| 0x019 | cbw | 0/1 |  | 0x07/66 |  |
| 0x01a | cdq | 0/2 |  | 0x07/99 |  |
| 0x01b | cdqe | 0/2 |  | 0x07/98 |  |
| 0x01c | clc | 0/-1 |  | 0x07/f8 |  |
| 0x01d | cld | 0/-1 |  | 0x07/fc |  |
| 0x01e | clflush | 1/1 | 0F 38/3A | 0x01/ae |  |
| 0x01f | cli | 0/-1 |  | 0x07/fa |  |
| 0x020 | clts | 0/-1 | 0F | 0x07/06 |  |
| 0x021 | cmc | 0/-1 |  | 0x07/f5 |  |
| 0x022 | cmovo | 2/1 | 0F | 0x01/40 | operands reversed in tuple |
| 0x023 | cmovno | 2/1 | 0F | 0x01/41 | operands reversed in tuple |
| 0x024 | cmovb | 2/1 | 0F | 0x01/42 | operands reversed in tuple |
| 0x025 | cmovae | 2/1 | 0F | 0x01/43 | operands reversed in tuple |
| 0x026 | cmove | 2/1 | 0F | 0x01/44 | operands reversed in tuple |
| 0x027 | cmovne | 2/1 | 0F | 0x01/45 | operands reversed in tuple |
| 0x028 | cmovbe | 2/1 | 0F | 0x01/46 | operands reversed in tuple |
| 0x029 | cmova | 2/1 | 0F | 0x01/47 | operands reversed in tuple |
| 0x02a | cmovs | 2/1 | 0F | 0x01/48 | operands reversed in tuple |
| 0x02b | cmovns | 2/1 | 0F | 0x01/49 | operands reversed in tuple |
| 0x02c | cmovp | 2/1 | 0F | 0x01/4a | operands reversed in tuple |
| 0x02d | cmovnp | 2/1 | 0F | 0x01/4b | operands reversed in tuple |
| 0x02e | cmovl | 2/1 | 0F | 0x01/4c | operands reversed in tuple |
| 0x02f | cmovge | 2/1 | 0F | 0x01/4d | operands reversed in tuple |
| 0x030 | cmovle | 2/1 | 0F | 0x01/4e | operands reversed in tuple |
| 0x031 | cmovg | 2/1 | 0F | 0x01/4f | operands reversed in tuple |
| 0x032 | cmp | 2/0 |  | 0x14+WS/3c ; 0x02+WS/80 ; 0x01+WD/38 |  |
| 0x033 | cmpeqpd | 2/1 | 66 0F | 0x17/c2 |  |
| 0x034 | cmpeqps | 2/1 | 0F | 0x17/c2 |  |
| 0x035 | cmpeqsd | 2/1 | F2 0F | 0x17/c2 |  |
| 0x036 | cmpeqss | 2/1 | F3 0F | 0x17/c2 |  |
| 0x037 | cmplepd | 2/1 | 66 0F | 0x17/c2 |  |
| 0x038 | cmpleps | 2/1 | 0F | 0x17/c2 |  |
| 0x039 | cmplesd | 2/1 | F2 0F | 0x17/c2 |  |
| 0x03a | cmpless | 2/1 | F3 0F | 0x17/c2 |  |
| 0x03b | cmpltpd | 2/1 | 66 0F | 0x17/c2 |  |
| 0x03c | cmpltps | 2/1 | 0F | 0x17/c2 |  |
| 0x03d | cmpltsd | 2/1 | F2 0F | 0x17/c2 |  |
| 0x03e | cmpltss | 2/1 | F3 0F | 0x17/c2 |  |
| 0x03f | cmpneqpd | 2/1 | 66 0F | 0x17/c2 |  |
| 0x040 | cmpneqps | 2/1 | 0F | 0x17/c2 |  |
| 0x041 | cmpneqsd | 2/1 | F2 0F | 0x17/c2 |  |
| 0x042 | cmpneqss | 2/1 | F3 0F | 0x17/c2 |  |
| 0x043 | cmpnlepd | 2/1 | 66 0F | 0x17/c2 |  |
| 0x044 | cmpnleps | 2/1 | 0F | 0x17/c2 |  |
| 0x045 | cmpnlesd | 2/1 | F2 0F | 0x17/c2 |  |
| 0x046 | cmpnless | 2/1 | F3 0F | 0x17/c2 |  |
| 0x047 | cmpnltpd | 2/1 | 66 0F | 0x17/c2 |  |
| 0x048 | cmpnltps | 2/1 | 0F | 0x17/c2 |  |
| 0x049 | cmpnltsd | 2/1 | F2 0F | 0x17/c2 |  |
| 0x04a | cmpnltss | 2/1 | F3 0F | 0x17/c2 |  |
| 0x04b | cmpordpd | 2/1 | 66 0F | 0x17/c2 |  |
| 0x04c | cmpordps | 2/1 | 0F | 0x17/c2 |  |
| 0x04d | cmpordsd | 2/1 | F2 0F | 0x17/c2 |  |
| 0x04e | cmpordss | 2/1 | F3 0F | 0x17/c2 |  |
| 0x04f | cmps | 0/-1 |  | 0x07+W/a6 |  |
| 0x050 | cmpunordpd | 2/1 | 66 0F | 0x17/c2 |  |
| 0x051 | cmpunordps | 2/1 | 0F | 0x17/c2 |  |
| 0x052 | cmpunordsd | 2/1 | F2 0F | 0x17/c2 |  |
| 0x053 | cmpunordss | 2/1 | F3 0F | 0x17/c2 |  |
| 0x054 | cmpxchg | 2/2 | 0F | 0x0d/b0->A1 |  |
| 0x055 | cmpxchg8b | 1/3 | 0F | 0x13/c7 |  |
| 0x056 | cmpxchg16b | 1/3 | 0F | 0x13/c7 |  |
| 0x057 | comisd | 2/1 | 66 0F | 0x01/2f |  |
| 0x058 | comiss | 2/1 | 0F | 0x01/2f |  |
| 0x059 | cpuid | 0/4 | 0F | 0x07/a2 |  |
| 0x05a | cvtdq2pd | 2/1 | F3 0F | 0x01/e6 | operands reversed in tuple |
| 0x05b | cvtdq2ps | 2/1 | 0F 38/3A | 0x01/5b | operands reversed in tuple |
| 0x05c | cvtpd2dq | 2/1 | F2 0F | 0x01/e6 | operands reversed in tuple |
| 0x05d | cvtpd2pi | 2/1 | 66 0F | 0x01/2d | operands reversed in tuple |
| 0x05e | cvtpd2ps | 2/1 | 66 0F | 0x01/5a | operands reversed in tuple |
| 0x05f | cvtpi2pd | 2/1 | 66 0F | 0x01/2a | operands reversed in tuple |
| 0x060 | cvtpi2ps | 2/1 | 0F | 0x01/2a | operands reversed in tuple |
| 0x061 | cvtps2dq | 2/1 | 66 0F | 0x01/5b | operands reversed in tuple |
| 0x062 | cvtps2pd | 2/1 | 0F 38/3A | 0x01/5a | operands reversed in tuple |
| 0x063 | cvtps2pi | 2/1 | 0F | 0x01/2d | operands reversed in tuple |
| 0x064 | cvtsd2si | 2/1 | F2 0F | 0x01/2d | operands reversed in tuple |
| 0x065 | cvtsd2ss | 2/1 | F2 0F | 0x01/5a | operands reversed in tuple |
| 0x066 | cvtsi2sd | 2/1 | F2 0F | 0x01/2a | operands reversed in tuple |
| 0x067 | cvtsi2ss | 2/1 | F3 0F | 0x01/2a | operands reversed in tuple |
| 0x068 | cvtss2sd | 2/1 | F3 0F | 0x01/5a | operands reversed in tuple |
| 0x069 | cvtss2si | 2/1 | F3 0F | 0x01/2d | operands reversed in tuple |
| 0x06a | cvttpd2dq | 2/1 | 66 0F | 0x01/e6 | operands reversed in tuple |
| 0x06b | cvttpd2pi | 2/1 | 66 0F | 0x01/2c | operands reversed in tuple |
| 0x06c | cvttps2dq | 2/1 | F3 0F | 0x01/5b | operands reversed in tuple |
| 0x06d | cvttps2pi | 2/1 | 0F | 0x01/2c | operands reversed in tuple |
| 0x06e | cvttsd2si | 2/1 | F2 0F | 0x01/2c | operands reversed in tuple |
| 0x06f | cvttss2si | 2/1 | F3 0F | 0x01/2c | operands reversed in tuple |
| 0x070 | cwd | 0/2 |  | 0x07/66 |  |
| 0x071 | cwde | 0/2 |  | 0x07/98 |  |
| 0x072 | daa | 0/-1 |  | 0x07/27 |  |
| 0x073 | das | 0/-1 |  | 0x07/2f |  |
| 0x074 | _data | 1/-1 |  | 0x0d/00->A3 |  |
| 0x075 | dec | 1/1 |  | 0x01+W/fe |  |
| 0x076 | div | 1/2 |  | 0x13+W/f6 |  |
| 0x077 | divpd | 2/1 | 66 0F | 0x01/5e |  |
| 0x078 | divps | 2/1 | 0F | 0x01/5e |  |
| 0x079 | divsd | 2/1 | F2 0F | 0x01/5e |  |
| 0x07a | divss | 2/1 | F3 0F | 0x01/5e |  |
| 0x07c | _efwait | 0/-1 |  | 0x07/9b |  |
| 0x07d | emms | 0/0 | 0F | 0x07/77 |  |
| 0x07e | _emov | 2/1 |  | 0x0b+D/8c ; 0x03+W/a0 ; 0x05/b0 ; 0x02+W/c6 ; 0x01+WD/88 | operands reversed in tuple |
| 0x07f | enter | 2/2 |  | 0x0d/c8->A4 |  |
| 0x080 | _epop | 1/2 |  | 0x0c/07 ; 0x04+S/00 ; 0x06/58 ; 0x01/8f | operands reversed in tuple |
| 0x081 | _epush | 1/1 |  | 0x0c/06 ; 0x04+S/68 ; 0x06/50 ; 0x01/ff |  |
| 0x082 | _eret | 1/0 |  | 0x0d/00->A5 |  |
| 0x084 | f2xm1 | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x085 | fabs | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x086 | fadd | 2/0 |  | 0x15/d8 | byte-only(no w-bit) |
| 0x087 | faddp | 2/0 |  | 0x15+S/da | byte-only(no w-bit) |
| 0x088 | fbld | 1/0 |  | 0x10/df | byte-only(no w-bit) |
| 0x089 | fbstp | 1/0 |  | 0x10/df | byte-only(no w-bit); operands reversed in tuple |
| 0x08a | fchs | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x08b | fclex | 0/0 | 9B | 0x07/db | byte-only(no w-bit) |
| 0x08c | fcmovb | 1/0 |  | 0x0e/da | byte-only(no w-bit) |
| 0x08d | fcmovbe | 1/0 |  | 0x0e/da | byte-only(no w-bit) |
| 0x08e | fcmove | 1/0 |  | 0x0e/da | byte-only(no w-bit) |
| 0x08f | fcmovb | 1/0 |  | 0x0e/db | byte-only(no w-bit) |
| 0x090 | fcmovnbe | 1/0 |  | 0x0e/db | byte-only(no w-bit) |
| 0x091 | fcmovne | 1/0 |  | 0x0e/db | byte-only(no w-bit) |
| 0x092 | fcmovnu | 1/0 |  | 0x0e/db | byte-only(no w-bit) |
| 0x093 | fcmovu | 1/0 |  | 0x0e/da | byte-only(no w-bit) |
| 0x094 | fcom | 2/0 |  | 0x0e/d8 | byte-only(no w-bit) |
| 0x095 | fcomi | 1/0 |  | 0x0e/db | byte-only(no w-bit) |
| 0x096 | fcomip | 1/0 |  | 0x0e+S/df | byte-only(no w-bit) |
| 0x097 | fcomp | 2/0 |  | 0x0e/d8 | byte-only(no w-bit) |
| 0x098 | fcompp | 0/0 |  | 0x07/de | byte-only(no w-bit) |
| 0x099 | fcos | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x09a | fdecstp | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x09b | fdisi | 0/0 | 9B | 0x07/db | byte-only(no w-bit) |
| 0x09c | fdiv | 2/0 |  | 0x15/d8 | byte-only(no w-bit) |
| 0x09d | fdivp | 2/0 |  | 0x15+S/de | byte-only(no w-bit) |
| 0x09e | fdivr | 2/0 |  | 0x15/d8 | byte-only(no w-bit) |
| 0x09f | fdivrp | 2/0 |  | 0x15+S/de | byte-only(no w-bit) |
| 0x0a0 | femms | 0/0 | 0F | 0x07/0e |  |
| 0x0a1 | feni | 0/0 | 9B | 0x07/db | byte-only(no w-bit) |
| 0x0a2 | ffree | 1/0 |  | 0x0e+S/dd | byte-only(no w-bit) |
| 0x0a3 | ffreep | 1/0 |  | 0x0e+S/df | byte-only(no w-bit) |
| 0x0a4 | fiadd | 2/0 |  | 0x0f+D/da | byte-only(no w-bit) |
| 0x0a5 | ficom | 2/0 |  | 0x0f+D/da | byte-only(no w-bit) |
| 0x0a6 | ficomp | 2/0 |  | 0x0f+D/da | byte-only(no w-bit) |
| 0x0a7 | fidiv | 2/0 |  | 0x0f+D/da | byte-only(no w-bit) |
| 0x0a8 | fidivr | 2/0 |  | 0x0f+D/da | byte-only(no w-bit) |
| 0x0a9 | fild | 2/0 |  | 0x0d/df->A6 ; 0x0f+D/db | byte-only(no w-bit); operands reversed in tuple |
| 0x0aa | fimul | 2/0 |  | 0x0f+D/da | byte-only(no w-bit) |
| 0x0ab | fincstp | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0ac | finit | 0/0 | 9B | 0x07/db | byte-only(no w-bit) |
| 0x0ad | fist | 2/0 |  | 0x0f+D/db | byte-only(no w-bit); operands reversed in tuple |
| 0x0ae | fistp | 2/0 |  | 0x0d/df->A7 ; 0x0f+D/db | byte-only(no w-bit); operands reversed in tuple |
| 0x0af | fisttp | 2/0 |  | 0x0d/df->no sub-case ; 0x0f+D/db | byte-only(no w-bit); operands reversed in tuple |
| 0x0b0 | fisub | 2/0 |  | 0x0f+D/da | byte-only(no w-bit) |
| 0x0b1 | fisubr | 2/0 |  | 0x0f+D/da | byte-only(no w-bit) |
| 0x0b2 | fld | 2/0 |  | 0x0d/d9->A8 ; 0x0f/d9 | byte-only(no w-bit); operands reversed in tuple |
| 0x0b3 | fld1 | 0/1 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0b4 | fldcw | 1/0 |  | 0x10/d9 | byte-only(no w-bit) |
| 0x0b5 | fldenv | 1/0 |  | 0x10/d9 | byte-only(no w-bit) |
| 0x0b6 | fldl2e | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0b7 | fldl2t | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0b8 | fldlg2 | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0b9 | fldln2 | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0ba | fldpi | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0bc | fldz | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0bd | fmul | 2/0 |  | 0x15/d8 | byte-only(no w-bit) |
| 0x0be | fmulp | 2/0 |  | 0x15+S/da | byte-only(no w-bit) |
| 0x0bf | fnclex | 0/0 |  | 0x07/db | byte-only(no w-bit) |
| 0x0c0 | fndisi | 0/0 |  | 0x07/db | byte-only(no w-bit) |
| 0x0c1 | fneni | 0/0 |  | 0x07/db | byte-only(no w-bit) |
| 0x0c2 | fninit | 0/0 |  | 0x07/db | byte-only(no w-bit) |
| 0x0c3 | fnop | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0c4 | fnsave | 1/0 |  | 0x10/dd | byte-only(no w-bit); operands reversed in tuple |
| 0x0c5 | fnstcw | 1/0 |  | 0x10/d9 | byte-only(no w-bit); operands reversed in tuple |
| 0x0c6 | fnstenv | 1/1 |  | 0x10/d9 | byte-only(no w-bit); operands reversed in tuple |
| 0x0c7 | fnstsw | 1/1 |  | 0x0d/df->A9 ; 0x10/dd | byte-only(no w-bit); operands reversed in tuple |
| 0x0c8 | fpatan | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0c9 | fprem | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0ca | fprem1 | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0cb | fptan | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0cc | frndint | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0cd | frstor | 1/0 |  | 0x10/dd | byte-only(no w-bit) |
| 0x0ce | fsave | 1/0 | 9B | 0x10/dd | byte-only(no w-bit); operands reversed in tuple |
| 0x0cf | fscale | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0d1 | fsin | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0d2 | fsincos | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0d3 | fsqrt | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0d4 | fst | 2/0 |  | 0x0d/d9->Aa ; 0x0f/d9 | byte-only(no w-bit); operands reversed in tuple |
| 0x0d5 | fstcw | 1/0 | 9B | 0x10/d9 | byte-only(no w-bit); operands reversed in tuple |
| 0x0d6 | fstenv | 1/0 | 9B | 0x10/d9 | byte-only(no w-bit); operands reversed in tuple |
| 0x0d7 | fstp | 2/0 |  | 0x0d/d9->Aa ; 0x0f/d9 | byte-only(no w-bit); operands reversed in tuple |
| 0x0d8 | fstsw | 1/1 | 9B | 0x0d/df->A9 ; 0x10/dd | byte-only(no w-bit); operands reversed in tuple |
| 0x0da | fsub | 2/0 |  | 0x15/d8 | byte-only(no w-bit) |
| 0x0db | fsubp | 2/0 |  | 0x15+S/de | byte-only(no w-bit) |
| 0x0dc | fsubr | 2/0 |  | 0x15/d8 | byte-only(no w-bit) |
| 0x0dd | fsubrp | 2/0 |  | 0x15+S/de | byte-only(no w-bit) |
| 0x0de | ftst | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0df | fucom | 2/0 |  | 0x15/dd | byte-only(no w-bit) |
| 0x0e0 | fucomi | 1/0 |  | 0x0e/db | byte-only(no w-bit) |
| 0x0e1 | fucomip | 1/0 |  | 0x0e+S/df | byte-only(no w-bit) |
| 0x0e2 | fucomp | 2/0 |  | 0x15/dd | byte-only(no w-bit) |
| 0x0e3 | fucompp | 0/0 |  | 0x07/da | byte-only(no w-bit) |
| 0x0e4 | fwait | 0/0 |  | 0x07/9b | byte-only(no w-bit) |
| 0x0e5 | fxam | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0e6 | fxch | 1/0 |  | 0x0e+S/d9 | byte-only(no w-bit) |
| 0x0e7 | fxrstor | 1/0 | 0F | 0x01/ae |  |
| 0x0e8 | fxrstor64 | 1/0 | 0F | 0x01/ae |  |
| 0x0e9 | fxsave | 1/0 | 0F | 0x01/ae | operands reversed in tuple |
| 0x0ea | fxsave64 | 1/0 | 0F | 0x01/ae | operands reversed in tuple |
| 0x0eb | fxtract | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0ec | fyl2x | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0ed | fyl2xp1 | 0/0 |  | 0x07/d9 | byte-only(no w-bit) |
| 0x0ee | haddpd | 2/1 | 66 0F | 0x01/7c |  |
| 0x0ef | haddps | 2/1 | F2 0F | 0x01/7c |  |
| 0x0f0 | hsubpd | 2/1 | 66 0F | 0x01/7d |  |
| 0x0f1 | hsubps | 2/1 | F2 0F | 0x01/7d |  |
| 0x0f2 | hlt | 0/-1 |  | 0x07/f4 |  |
| 0x0f3 | idiv | 1/2 |  | 0x13+W/f6 |  |
| 0x0f4 | imul | 1/2 |  | 0x13+W/f6 |  |
| 0x0f5 | _imul2 | 2/1 | 0F | 0x0d/69->Ab ; 0x01/af |  |
| 0x0f6 | _imul3 | 2/1 |  | 0x0d/69->Ac | operands reversed in tuple |
| 0x0f7 | inc | 1/1 |  | 0x01+W/fe |  |
| 0x0f8 | in | 2/1 |  | 0x0d/ec->Ad | operands reversed in tuple |
| 0x0f9 | ins | 0/-1 |  | 0x07+W/6c |  |
| 0x0fa | int | 1/-1 |  | 0x0d/cc->Ae |  |
| 0x0fb | rgn_int | 1/-1 |  | 0x0d/cc->Ae |  |
| 0x0fc | invd | 0/-1 | 0F | 0x07/08 |  |
| 0x0fd | invlpg | 1/-1 | 0F | 0x01/01 |  |
| 0x0fe | iret | 0/-1 |  | 0x07/cf |  |
| 0x0ff | _jcc | 1/0 |  | 0x0d/70->Af |  |
| 0x100 | _jcc | 1/0 |  | 0x0d/70->no sub-case |  |
| 0x101 | jcxz | 1/-1 |  | 0x08/e3 |  |
| 0x102 | jecxz | 1/0 |  | 0x08/e3 |  |
| 0x103 | jmp | 1/0 |  | 0x08/eb ; 0x09/e9 ; 0x0a/ea ; 0x01/ff |  |
| 0x104 | rex_jmp | 1/0 |  | 0x08/eb ; 0x09/e9 ; 0x0a/ea ; 0x01/ff |  |
| 0x107 | jmp | 1/0 |  | 0x08/eb ; 0x09/e9 ; 0x0a/ea ; 0x01/ff |  |
| 0x108 | lar | 2/-1 | 0F | 0x01/02 | operands reversed in tuple |
| 0x10d | lddqu | 2/1 | F2 0F | 0x01/f0 | operands reversed in tuple |
| 0x10e | ldmxcsr | 1/1 | 0F | 0x01/ae |  |
| 0x114 | lea | 2/1 |  | 0x01/8d | operands reversed in tuple |
| 0x115 | leave | 0/2 |  | 0x07/c9 |  |
| 0x116 | lfence | 0/0 | 0F 38/3A | 0x07/ae |  |
| 0x117 | lfs | 2/-1 | 0F | 0x01/b4 | operands reversed in tuple |
| 0x118 | lgdt | 1/-1 | 0F | 0x01/01 |  |
| 0x119 | lgs | 2/-1 | 0F | 0x01/b5 | operands reversed in tuple |
| 0x11a | lidt | 1/-1 | 0F | 0x01/01 |  |
| 0x11c | lldt | 1/-1 | 0F | 0x01/00 |  |
| 0x11d | lmsw | 1/-1 | 0F | 0x01/01 |  |
| 0x11e | lock | 0/-1 |  | 0x07/f0 |  |
| 0x11f | lock add | 2/1 | F0 | 0x14+WS/04 ; 0x02+WS/80 ; 0x01+WD/00 |  |
| 0x120 | lock and | 2/1 | F0 | 0x14+WS/24 ; 0x02+WS/80 ; 0x01+WD/20 |  |
| 0x121 | lock cmpxchg | 2/2 | F0 0F | 0x0d/b0->S1d |  |
| 0x122 | lock cmpxchg16b | 1/3 | F0 0F | 0x13/c7 |  |
| 0x123 | lock inc | 1/1 | F0 | 0x01+W/fe |  |
| 0x124 | lock dec | 1/1 | F0 | 0x01+W/fe |  |
| 0x125 | lock or | 2/1 | F0 | 0x14+WS/0c ; 0x02+WS/80 ; 0x01+WD/08 |  |
| 0x126 | lock xadd | 2/2 | F0 0F | 0x0d/c0->B0 |  |
| 0x127 | lock xor | 2/1 | F0 | 0x14+WS/34 ; 0x02+WS/80 ; 0x01+WD/30 |  |
| 0x128 | lods | 0/-1 |  | 0x07+W/ac |  |
| 0x129 | loop | 1/-1 |  | 0x08/e2 |  |
| 0x12a | loopnz | 1/-1 |  | 0x08/e0 |  |
| 0x12b | loopz | 1/-1 |  | 0x08/e1 |  |
| 0x12c | lsl | 2/-1 | 0F | 0x01/03 | operands reversed in tuple |
| 0x12d | lss | 2/-1 | 0F | 0x01/b2 | operands reversed in tuple |
| 0x12e | ltr | 1/-1 | 0F | 0x01/00 |  |
| 0x12f | maskmovdqu | 2/1 | 66 0F | 0x01/f7 |  |
| 0x130 | maskmovq | 2/1 | 0F | 0x01/f7 |  |
| 0x131 | maxpd | 2/1 | 66 0F | 0x01/5f |  |
| 0x132 | maxps | 2/1 | 0F | 0x01/5f |  |
| 0x133 | maxsd | 2/1 | F2 0F | 0x01/5f |  |
| 0x134 | maxss | 2/1 | F3 0F | 0x01/5f |  |
| 0x135 | mfence | 0/0 | 0F 38/3A | 0x07/ae |  |
| 0x136 | minpd | 2/1 | 66 0F | 0x01/5d |  |
| 0x137 | minps | 2/1 | 0F | 0x01/5d |  |
| 0x138 | minsd | 2/1 | F2 0F | 0x01/5d |  |
| 0x139 | minss | 2/1 | F3 0F | 0x01/5d |  |
| 0x13a | monitor | 0/1 | 0F 01 | 0x07/c8 |  |
| 0x13b | mov | 2/1 |  | 0x0b+D/8c ; 0x03+W/a0 ; 0x05/b0 ; 0x02+W/c6 ; 0x01+WD/88 | operands reversed in tuple |
| 0x13c | movapd | 2/1 | 66 0F | 0x0d/28->B1 | operands reversed in tuple |
| 0x13d | movaps | 2/1 | 0F | 0x0d/28->B1 | operands reversed in tuple |
| 0x13e | movd | 2/1 | [66 unless MMX reg] 0F | 0x0d/6e->B2 | operands reversed in tuple |
| 0x13f | movddup | 2/1 | F2 0F | 0x01/12 | operands reversed in tuple |
| 0x140 | movdq2q | 2/1 | F2 0F | 0x01/d6 | operands reversed in tuple |
| 0x141 | _emovdqa | 2/1 | 0F | 0x0d/28->B1 | operands reversed in tuple |
| 0x142 | movdqa | 2/1 | 66 0F | 0x0d/6f->B3 | operands reversed in tuple |
| 0x143 | movdqu | 2/1 | F3 0F | 0x0d/6f->B3 | operands reversed in tuple |
| 0x144 | movhlps | 2/1 | 0F | 0x01/12 | operands reversed in tuple |
| 0x145 | movhpd | 2/1 | 66 0F | 0x0d/16->B1 | operands reversed in tuple |
| 0x146 | movhps | 2/1 | 0F | 0x0d/16->B1 | operands reversed in tuple |
| 0x147 | movlhps | 2/1 | 0F | 0x01/16 | operands reversed in tuple |
| 0x148 | movlpd | 2/1 | 66 0F | 0x0d/12->B1 | operands reversed in tuple |
| 0x149 | movlps | 2/1 | 0F | 0x0d/12->B1 | operands reversed in tuple |
| 0x14a | movmskpd | 2/1 | 66 0F | 0x01/50 | operands reversed in tuple |
| 0x14b | movmskps | 2/1 | 0F | 0x01/50 | operands reversed in tuple |
| 0x14c | movntdq | 2/1 | 66 0F | 0x01/e7 | operands reversed in tuple |
| 0x14d | movnti | 2/1 | 0F 38/3A | 0x01/c3 | operands reversed in tuple |
| 0x14e | movntpd | 2/1 | 66 0F | 0x01/2b | operands reversed in tuple |
| 0x14f | movntps | 2/1 | 0F | 0x01/2b | operands reversed in tuple |
| 0x150 | movntq | 2/1 | 0F | 0x01/e7 | operands reversed in tuple |
| 0x151 | movq | 2/1 | [66 unless MMX reg] 0F | 0x0d/6f->B4 | operands reversed in tuple |
| 0x152 | movq2dq | 2/1 | F3 0F | 0x01/d6 | operands reversed in tuple |
| 0x153 | movs | 0/-1 |  | 0x07+W/a4 |  |
| 0x154 | movsdx | 2/1 | F2 0F | 0x0d/10->B1 | operands reversed in tuple |
| 0x155 | _movsd | 2/1 | F2 0F | 0x0d/10->B1 | operands reversed in tuple |
| 0x156 | movshdup | 2/1 | F3 0F | 0x01/16 | operands reversed in tuple |
| 0x157 | movsldup | 2/1 | F3 0F | 0x01/12 | operands reversed in tuple |
| 0x158 | _movsr | 2/1 | 0F | 0x0d/20->B5 | operands reversed in tuple |
| 0x159 | movss | 2/1 | F3 0F | 0x0d/10->B1 | operands reversed in tuple |
| 0x15a | _movss | 2/1 | F3 0F | 0x0d/10->B1 | operands reversed in tuple |
| 0x15b | movsx | 2/1 | 0F | 0x01/be | operands reversed in tuple |
| 0x15c | movsxd | 2/1 |  | 0x01/63 | operands reversed in tuple |
| 0x15d | _movsxw | 2/1 | 0F | 0x01/bf | operands reversed in tuple |
| 0x15e | movupd | 2/1 | 66 0F | 0x0d/10->B1 | operands reversed in tuple |
| 0x15f | movups | 2/1 | 0F | 0x0d/10->B1 | operands reversed in tuple |
| 0x160 | movzx | 2/1 | 0F | 0x01/b6 | operands reversed in tuple |
| 0x161 | movzxd | 2/1 |  | 0x0b+D/8c ; 0x03+W/a0 ; 0x05/b0 ; 0x02+W/c6 ; 0x01+WD/88 | operands reversed in tuple |
| 0x162 | _movzxw | 2/1 | 0F | 0x01/b7 | operands reversed in tuple |
| 0x163 | mul | 1/2 |  | 0x13+W/f6 |  |
| 0x164 | mulpd | 2/1 | 66 0F | 0x01/59 |  |
| 0x165 | mulps | 2/1 | 0F | 0x01/59 |  |
| 0x166 | mulsd | 2/1 | F2 0F | 0x01/59 |  |
| 0x167 | mulss | 2/1 | F3 0F | 0x01/59 |  |
| 0x168 | mwait | 0/1 | 0F 01 | 0x07/c9 |  |
| 0x169 | neg | 1/1 |  | 0x01+W/f6 |  |
| 0x16a | nop | 0/0 |  | 0x0d/90->B6 |  |
| 0x16b | rgn_nop | 0/0 |  | 0x0d/90->B6 |  |
| 0x16c | not | 1/1 |  | 0x01+W/f6 |  |
| 0x16d | or | 2/1 |  | 0x14+WS/0c ; 0x02+WS/80 ; 0x01+WD/08 |  |
| 0x16e | orpd | 2/1 | 66 0F | 0x01/56 |  |
| 0x16f | orps | 2/1 | 0F | 0x01/56 |  |
| 0x170 | out | 2/1 |  | 0x0d/ee->B7 |  |
| 0x171 | outs | 0/-1 |  | 0x07+W/6e |  |
| 0x196 | _scc | 1/-1 | 0F | 0x0d/90->no sub-case | operands reversed in tuple |
| 0x19b | packssdw | 2/1 | [66 unless MMX reg] 0F | 0x01/6b |  |
| 0x19c | packsswb | 2/1 | [66 unless MMX reg] 0F | 0x01/63 |  |
| 0x19d | packuswb | 2/1 | [66 unless MMX reg] 0F | 0x01/67 |  |
| 0x19e | paddb | 2/1 | [66 unless MMX reg] 0F | 0x01/fc |  |
| 0x19f | paddd | 2/1 | [66 unless MMX reg] 0F | 0x01/fe |  |
| 0x1a0 | paddq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/d4 |  |
| 0x1a1 | paddsb | 2/1 | [66 unless MMX reg] 0F | 0x01/ec |  |
| 0x1a2 | paddsw | 2/1 | [66 unless MMX reg] 0F | 0x01/ed |  |
| 0x1a3 | paddusb | 2/1 | [66 unless MMX reg] 0F | 0x01/dc |  |
| 0x1a4 | paddusw | 2/1 | [66 unless MMX reg] 0F | 0x01/dd |  |
| 0x1a5 | paddw | 2/1 | [66 unless MMX reg] 0F | 0x01/fd |  |
| 0x1a6 | pand | 2/1 | [66 unless MMX reg] 0F | 0x01/db |  |
| 0x1a7 | pandn | 2/1 | [66 unless MMX reg] 0F | 0x01/df |  |
| 0x1a8 | pause | 0/0 |  | 0x07/f3 |  |
| 0x1a9 | pavgb | 2/1 | [66 unless MMX reg] 0F | 0x01/e0 |  |
| 0x1aa | pavgusb | 2/1 | 0F 0F ..suffix | 0x01/bf |  |
| 0x1ab | pavgw | 2/1 | [66 unless MMX reg] 0F | 0x01/e3 |  |
| 0x1ac | pcmpeqb | 2/1 | [66 unless MMX reg] 0F | 0x01/74 |  |
| 0x1ad | pcmpeqd | 2/1 | [66 unless MMX reg] 0F | 0x01/76 |  |
| 0x1ae | pcmpeqw | 2/1 | [66 unless MMX reg] 0F | 0x01/75 |  |
| 0x1af | pcmpgtb | 2/1 | [66 unless MMX reg] 0F | 0x01/64 |  |
| 0x1b0 | pcmpgtd | 2/1 | [66 unless MMX reg] 0F | 0x01/66 |  |
| 0x1b1 | pcmpgtw | 2/1 | [66 unless MMX reg] 0F | 0x01/65 |  |
| 0x1b2 | pextrw | 3/1 | [66 unless MMX reg] 0F | 0x0d/c5->B8 | operands reversed in tuple |
| 0x1b3 | pf2id | 2/1 | 0F 0F ..suffix | 0x01/1d | operands reversed in tuple |
| 0x1b4 | pf2iw | 2/1 | 0F 0F ..suffix | 0x01/1c | operands reversed in tuple |
| 0x1b5 | pfacc | 2/1 | 0F 0F ..suffix | 0x01/ae |  |
| 0x1b6 | pfadd | 2/1 | 0F 0F ..suffix | 0x01/9e |  |
| 0x1b7 | pfcmpeq | 2/1 | 0F 0F ..suffix | 0x01/b0 |  |
| 0x1b8 | pfcmpge | 2/1 | 0F 0F ..suffix | 0x01/90 |  |
| 0x1b9 | pfcmpgt | 2/1 | 0F 0F ..suffix | 0x01/a0 |  |
| 0x1ba | pfmax | 2/1 | 0F 0F ..suffix | 0x01/a4 |  |
| 0x1bb | pfmin | 2/1 | 0F 0F ..suffix | 0x01/94 |  |
| 0x1bc | pfmul | 2/1 | 0F 0F ..suffix | 0x01/b4 |  |
| 0x1bd | pfnacc | 2/1 | 0F 0F ..suffix | 0x01/8a |  |
| 0x1be | pfpnacc | 2/1 | 0F 0F ..suffix | 0x01/8e |  |
| 0x1bf | pfrcp | 2/1 | 0F 0F ..suffix | 0x01/96 | operands reversed in tuple |
| 0x1c0 | pfrcpit1 | 2/1 | 0F 0F ..suffix | 0x01/a6 |  |
| 0x1c1 | pfrcpit2 | 2/1 | 0F 0F ..suffix | 0x01/b6 |  |
| 0x1c2 | pfrsqit1 | 2/1 | 0F 0F ..suffix | 0x01/a7 |  |
| 0x1c3 | pfrsqrt | 2/1 | 0F 0F ..suffix | 0x01/97 | operands reversed in tuple |
| 0x1c4 | pfsub | 2/1 | 0F 0F ..suffix | 0x01/9a |  |
| 0x1c5 | pfsubr | 2/1 | 0F 0F ..suffix | 0x01/aa |  |
| 0x1c6 | pi2fd | 2/1 | 0F 0F ..suffix | 0x01/0d | operands reversed in tuple |
| 0x1c7 | pi2fw | 2/1 | 0F 0F ..suffix | 0x01/0c | operands reversed in tuple |
| 0x1c8 | pinsrw | 3/1 | [66 unless MMX reg] 0F | 0x0d/c4->B9 |  |
| 0x1c9 | pmaddwd | 2/1 | [66 unless MMX reg] 0F | 0x01/f5 |  |
| 0x1ca | pmaxsw | 2/1 | [66 unless MMX reg] 0F | 0x01/ee |  |
| 0x1cb | pmaxub | 2/1 | [66 unless MMX reg] 0F | 0x01/de |  |
| 0x1cc | pminsw | 2/1 | [66 unless MMX reg] 0F | 0x01/ea |  |
| 0x1cd | pminub | 2/1 | [66 unless MMX reg] 0F | 0x01/da |  |
| 0x1ce | pmovmskb | 2/1 | [66 unless MMX reg] 0F | 0x01/d7 | operands reversed in tuple |
| 0x1cf | pmulhrw | 2/1 | 0F 0F ..suffix | 0x01/b7 |  |
| 0x1d0 | pmulhuw | 2/1 | [66 unless MMX reg] 0F | 0x01/e4 |  |
| 0x1d1 | pmulhw | 2/1 | [66 unless MMX reg] 0F | 0x01/e5 |  |
| 0x1d2 | pmullw | 2/1 | [66 unless MMX reg] 0F | 0x01/d5 |  |
| 0x1d3 | pmuludq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/f4 |  |
| 0x1d4 | pop | 1/2 |  | 0x0c/07 ; 0x04+S/00 ; 0x06/58 ; 0x01/8f | operands reversed in tuple |
| 0x1d5 | popf | 0/-1 |  | 0x07/9d |  |
| 0x1d6 | por | 2/1 | [66 unless MMX reg] 0F | 0x01/eb |  |
| 0x1d7 | prefetch | 1/0 | 0F | 0x01/0d |  |
| 0x1d8 | prefetchnta | 1/1 | 0F | 0x01/18 |  |
| 0x1d9 | prefetcht0 | 1/1 | 0F | 0x01/18 |  |
| 0x1da | prefetcht1 | 1/1 | 0F | 0x01/18 |  |
| 0x1db | prefetcht2 | 1/1 | 0F | 0x01/18 |  |
| 0x1dc | prefetchw | 1/0 | 0F | 0x01/0d |  |
| 0x1dd | psadbw | 2/1 | [66 unless MMX reg] 0F | 0x01/f6 |  |
| 0x1de | pshufd | 3/1 | 66 0F | 0x0d/70->B8 | operands reversed in tuple |
| 0x1df | pshufhw | 3/1 | F3 0F | 0x0d/70->B8 | operands reversed in tuple |
| 0x1e0 | pshuflw | 3/1 | F2 0F | 0x0d/70->B8 | operands reversed in tuple |
| 0x1e1 | pshufw | 3/1 | 0F | 0x0d/70->B8 | operands reversed in tuple |
| 0x1e2 | pslld | 2/1 | [66 unless MMX reg] 0F | 0x16/72 |  |
| 0x1e3 | pslldq | 2/1 | 66 0F | 0x16/73 |  |
| 0x1e4 | psllq | 2/1 | [66 unless MMX reg] 0F | 0x16/73 |  |
| 0x1e5 | psllw | 2/1 | [66 unless MMX reg] 0F | 0x16/71 |  |
| 0x1e6 | psrad | 2/1 | [66 unless MMX reg] 0F | 0x16/72 |  |
| 0x1e7 | psraw | 2/1 | [66 unless MMX reg] 0F | 0x16/71 |  |
| 0x1e8 | psrld | 2/1 | [66 unless MMX reg] 0F | 0x16/72 |  |
| 0x1e9 | psrldq | 2/1 | 66 0F | 0x16/73 |  |
| 0x1ea | psrlq | 2/1 | [66 unless MMX reg] 0F | 0x16/73 |  |
| 0x1eb | psrlw | 2/1 | [66 unless MMX reg] 0F | 0x16/71 |  |
| 0x1ec | psubb | 2/1 | [66 unless MMX reg] 0F | 0x01/f8 |  |
| 0x1ed | psubd | 2/1 | [66 unless MMX reg] 0F | 0x01/fa |  |
| 0x1ee | psubq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/fb |  |
| 0x1ef | psubsb | 2/1 | [66 unless MMX reg] 0F | 0x01/e8 |  |
| 0x1f0 | psubsw | 2/1 | [66 unless MMX reg] 0F | 0x01/e9 |  |
| 0x1f1 | psubusb | 2/1 | [66 unless MMX reg] 0F | 0x01/d8 |  |
| 0x1f2 | psubusw | 2/1 | [66 unless MMX reg] 0F | 0x01/d9 |  |
| 0x1f3 | psubw | 2/1 | [66 unless MMX reg] 0F | 0x01/f9 |  |
| 0x1f4 | pswapd | 2/1 | 0F 0F ..suffix | 0x01/bb | operands reversed in tuple |
| 0x1f5 | punpckhbw | 2/1 | [66 unless MMX reg] 0F | 0x01/68 |  |
| 0x1f6 | punpckhdq | 2/1 | [66 unless MMX reg] 0F | 0x01/6a |  |
| 0x1f7 | punpckhqdq | 2/1 | 66 0F | 0x01/6d |  |
| 0x1f8 | punpckhwd | 2/1 | [66 unless MMX reg] 0F | 0x01/69 |  |
| 0x1f9 | punpcklbw | 2/1 | [66 unless MMX reg] 0F | 0x01/60 |  |
| 0x1fa | punpckldq | 2/1 | [66 unless MMX reg] 0F | 0x01/62 |  |
| 0x1fb | punpcklqdq | 2/1 | 66 0F | 0x01/6c |  |
| 0x1fc | punpcklwd | 2/1 | [66 unless MMX reg] 0F | 0x01/61 |  |
| 0x1fd | push | 1/1 |  | 0x0c/06 ; 0x04+S/68 ; 0x06/50 ; 0x01/ff |  |
| 0x1fe | pushf | 0/1 |  | 0x07/9c |  |
| 0x1ff | pxor | 2/1 | [66 unless MMX reg] 0F | 0x01/ef |  |
| 0x200 | rcl | 2/1 |  | 0x12+W/c0 |  |
| 0x201 | rcpps | 2/1 | 0F | 0x01/53 | operands reversed in tuple |
| 0x202 | rcpss | 2/1 | F3 0F | 0x01/53 | operands reversed in tuple |
| 0x203 | rcr | 2/1 |  | 0x12+W/c0 |  |
| 0x204 | rdmsr | 0/2 | 0F | 0x07/32 |  |
| 0x205 | _rdxmsr | 0/2 | 0F | 0x07/32 |  |
| 0x206 | rdpmc | 0/2 | 0F | 0x07/33 |  |
| 0x207 | rdtsc | 0/2 | 0F | 0x07/31 |  |
| 0x208 | rep | 0/-1 |  | 0x07/f3 |  |
| 0x209 | repe cmps | 0/-1 |  | 0x11+W/f3 |  |
| 0x20a | rep ins | 0/-1 |  | 0x11+W/f3 |  |
| 0x20b | rep lods | 0/-1 |  | 0x11+W/f3 |  |
| 0x20c | rep movs | 0/-1 |  | 0x11+W/f3 |  |
| 0x20d | rep outs | 0/-1 |  | 0x11+W/f3 |  |
| 0x20e | repne scas | 0/-1 |  | 0x11+W/f2 |  |
| 0x20f | rep stos | 0/-1 |  | 0x11+W/f3 |  |
| 0x210 | repnz | 0/-1 |  | 0x07/f2 |  |
| 0x211 | repz | 0/-1 |  | 0x07/f3 |  |
| 0x212 | ret | 1/-1 |  | 0x0d/c2->no sub-case |  |
| 0x213 | fatret | 1/-1 |  | 0x0d/c2->Ba |  |
| 0x214 | retf | 1/-1 |  | 0x0d/c2->Bb |  |
| 0x215 | rol | 2/1 |  | 0x12+W/c0 |  |
| 0x216 | ror | 2/1 |  | 0x12+W/c0 |  |
| 0x218 | rsqrtps | 2/1 | 0F | 0x01/52 | operands reversed in tuple |
| 0x219 | rsqrtss | 2/1 | F3 0F | 0x01/52 | operands reversed in tuple |
| 0x21a | sar | 2/1 |  | 0x12+W/c0 |  |
| 0x21b | sbb | 2/1 |  | 0x14+WS/1c ; 0x02+WS/80 ; 0x01+WD/18 |  |
| 0x21c | scas | 0/-1 |  | 0x07+W/ae |  |
| 0x21d | cmps | 2/-1 |  | 0x07+W/a6 |  |
| 0x21f | clgi | 0/-1 | 0F 01 | 0x07/dd |  |
| 0x220 | invlpga | 2/-1 | 0F 01 | 0x07/df |  |
| 0x221 | skinit | 1/-1 | 0F 01 | 0x07/de |  |
| 0x222 | stgi | 0/-1 | 0F 01 | 0x07/dc |  |
| 0x223 | vmload | 1/-1 | 0F 01 | 0x07/da |  |
| 0x224 | vmrun | 1/-1 | 0F 01 | 0x07/d8 |  |
| 0x225 | vmsave | 1/-1 | 0F 01 | 0x07/db |  |
| 0x226 | vmxon | 1/-1 | F3 0F | 0x01/c7 |  |
| 0x227 | vmclear | 1/-1 | 66 0F | 0x01/c7 |  |
| 0x228 | vmptrld | 1/-1 | 0F | 0x01/c7 |  |
| 0x229 | vmptrst | 1/-1 | 0F | 0x01/c7 | operands reversed in tuple |
| 0x22a | vmxoff | 0/-1 | 0F 01 | 0x07/c4 |  |
| 0x22b | vmlaunch | 0/-1 | 0F 01 | 0x07/c2 |  |
| 0x22c | vmresume | 0/-1 | 0F 01 | 0x07/c3 |  |
| 0x22d | vmread | 2/-1 | 0F | 0x0d/78->form 0x18 -> S | operands reversed in tuple |
| 0x22e | vmwrite | 2/-1 | 0F | 0x01/79 |  |
| 0x22f | invept | 2/-1 | 66 0F | 0x01/38 | 2nd opcode byte 0x80 |
| 0x230 | invvpid | 2/-1 | 66 0F | 0x01/38 | 2nd opcode byte 0x81 |
| 0x231 | phaddw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/01 |  |
| 0x232 | phaddd | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/02 |  |
| 0x233 | phaddsw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/03 |  |
| 0x234 | phsubw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/05 |  |
| 0x235 | phsubd | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/06 |  |
| 0x236 | phsubsw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/07 |  |
| 0x237 | pmaddubsw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/04 |  |
| 0x238 | pmulhrsw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/0b |  |
| 0x239 | pshufb | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/00 |  |
| 0x23a | psignb | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/08 |  |
| 0x23b | psignw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/09 |  |
| 0x23c | psignd | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/0a |  |
| 0x23d | palignr | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/0f |  |
| 0x23e | pabsb | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/1c | operands reversed in tuple |
| 0x23f | pabsw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/1d | operands reversed in tuple |
| 0x240 | pabsd | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/1e | operands reversed in tuple |
| 0x241 | blendpd | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/0d |  |
| 0x242 | blendps | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/0c |  |
| 0x243 | blendvpd | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/15 |  |
| 0x244 | blendvps | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/14 |  |
| 0x245 | dppd | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/41 |  |
| 0x246 | dpps | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/40 |  |
| 0x247 | extractps | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x0d/17->S0 | operands reversed in tuple |
| 0x248 | insertps | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/21 |  |
| 0x249 | movntdqa | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/2a | operands reversed in tuple |
| 0x24a | mpsadbw | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/42 |  |
| 0x24b | packusdw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/2b |  |
| 0x24c | pblendvb | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/10 |  |
| 0x24d | pblendw | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/0e |  |
| 0x24e | pcmpeqq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/29 |  |
| 0x24f | pcmpgtq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/37 |  |
| 0x250 | pextrb | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x0d/14->S1 | operands reversed in tuple |
| 0x251 | pextrd | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x0d/16->S1 | operands reversed in tuple |
| 0x252 | pextrq | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x0d/16->S1 | operands reversed in tuple |
| 0x253 | phminposuw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/41 | operands reversed in tuple |
| 0x254 | pinsrb | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x0d/20->S2 |  |
| 0x255 | pinsrd | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x0d/22->S2 |  |
| 0x256 | pinsrq | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x0d/22->S2 |  |
| 0x257 | pmaxsb | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/3c |  |
| 0x258 | pmaxsd | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/3d |  |
| 0x259 | pmaxud | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/3f |  |
| 0x25a | pmaxuw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/3e |  |
| 0x25b | pminsb | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/38 |  |
| 0x25c | pminsd | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/39 |  |
| 0x25d | pminud | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/3b |  |
| 0x25e | pminuw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/3a |  |
| 0x25f | pmovsxbw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/20 | operands reversed in tuple |
| 0x260 | pmovsxbd | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/21 | operands reversed in tuple |
| 0x261 | pmovsxbq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/22 | operands reversed in tuple |
| 0x262 | pmovsxwd | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/23 | operands reversed in tuple |
| 0x263 | pmovsxwq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/24 | operands reversed in tuple |
| 0x264 | pmovsxdq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/25 | operands reversed in tuple |
| 0x265 | pmovzxbw | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/30 | operands reversed in tuple |
| 0x266 | pmovzxbd | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/31 | operands reversed in tuple |
| 0x267 | pmovzxbq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/32 | operands reversed in tuple |
| 0x268 | pmovzxwd | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/33 | operands reversed in tuple |
| 0x269 | pmovzxwq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/34 | operands reversed in tuple |
| 0x26a | pmovzxdq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/35 | operands reversed in tuple |
| 0x26b | pmuldq | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/28 |  |
| 0x26c | pmulld | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/40 |  |
| 0x26d | ptest | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/17 |  |
| 0x26e | roundpd | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/09 | operands reversed in tuple |
| 0x26f | roundps | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/08 | operands reversed in tuple |
| 0x270 | roundsd | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/0b |  |
| 0x271 | roundss | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/0a |  |
| 0x272 | pcmpistri | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/63 |  |
| 0x273 | pcmpistrm | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/62 |  |
| 0x274 | pcmpestri | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/61 |  |
| 0x275 | pcmpestrm | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/60 |  |
| 0x276 | seto | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x277 | setno | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x278 | setb | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x279 | setae | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x27a | sete | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x27b | setne | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x27c | setbe | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x27d | seta | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x27e | sets | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x27f | setns | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x280 | setp | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x281 | setnp | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x282 | setl | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x283 | setge | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x284 | setle | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x285 | setg | 1/1 | 0F | 0x0d/90->S3 | operands reversed in tuple |
| 0x286 | sfence | 0/1 | 0F | 0x07/ae |  |
| 0x287 | sgdt | 1/-1 | 0F | 0x01/01 | operands reversed in tuple |
| 0x288 | shl | 2/1 |  | 0x12+W/c0 |  |
| 0x289 | shld | 3/1 | 0F | 0x0d/a4->S4 |  |
| 0x28a | shr | 2/1 |  | 0x12+W/c0 |  |
| 0x28b | shrd | 3/1 | 0F | 0x0d/ac->S4 |  |
| 0x28c | shufpd | 3/1 | 66 0F | 0x0d/c6->S2 |  |
| 0x28d | shufps | 3/1 | 0F | 0x0d/c6->S2 |  |
| 0x28e | sidt | 1/-1 | 0F | 0x01/01 | operands reversed in tuple |
| 0x28f | sldt | 1/-1 | 0F | 0x01/00 | operands reversed in tuple |
| 0x290 | lods | 1/-1 |  | 0x07+W/ac |  |
| 0x291 | movs | 2/-1 |  | 0x07+W/a4 | operands reversed in tuple |
| 0x292 | smsw | 1/-1 | 0F | 0x01/01 | operands reversed in tuple |
| 0x293 | outs | 2/-1 |  | 0x07+W/6e |  |
| 0x294 | sqrtpd | 2/1 | 66 0F | 0x01/51 | operands reversed in tuple |
| 0x295 | sqrtps | 2/1 | 0F | 0x01/51 | operands reversed in tuple |
| 0x296 | sqrtsd | 2/1 | F2 0F | 0x01/51 | operands reversed in tuple |
| 0x297 | sqrtss | 2/1 | F3 0F | 0x01/51 | operands reversed in tuple |
| 0x298 | stc | 0/-1 |  | 0x07/f9 |  |
| 0x299 | std | 0/-1 |  | 0x07/fd |  |
| 0x29a | sti | 0/-1 |  | 0x07/fb |  |
| 0x29b | stmxcsr | 1/1 | 0F | 0x01/ae | operands reversed in tuple |
| 0x29c | stos | 0/-1 |  | 0x07+W/aa |  |
| 0x29d | str | 1/-1 | 0F | 0x01/00 | operands reversed in tuple |
| 0x29e | sub | 2/1 |  | 0x14+WS/2c ; 0x02+WS/80 ; 0x01+WD/28 |  |
| 0x29f | subpd | 2/1 | 66 0F | 0x01/5c |  |
| 0x2a0 | subps | 2/1 | 0F | 0x01/5c |  |
| 0x2a1 | subsd | 2/1 | F2 0F | 0x01/5c |  |
| 0x2a2 | subss | 2/1 | F3 0F | 0x01/5c |  |
| 0x2a3 | xlat | 1/-1 |  | 0x07/d7 |  |
| 0x2a4 | test | 2/0 |  | 0x14+W/a8 ; 0x02+W/f6 ; 0x01+W/84 |  |
| 0x2a5 | ucomisd | 2/1 | 66 0F | 0x01/2e |  |
| 0x2a6 | ucomiss | 2/1 | 0F | 0x01/2e |  |
| 0x2a7 | ud2 | 0/0 | 0F | 0x07/0b |  |
| 0x2a8 | unpckhpd | 2/1 | 66 0F | 0x01/15 |  |
| 0x2a9 | unpckhps | 2/1 | 0F | 0x01/15 |  |
| 0x2aa | unpcklpd | 2/1 | 66 0F | 0x01/14 |  |
| 0x2ab | unpcklps | 2/1 | 0F | 0x01/14 |  |
| 0x2ac | verr | 1/-1 | 0F | 0x01/00 |  |
| 0x2ad | verw | 1/-1 | 0F | 0x01/00 |  |
| 0x2ae | wait | 0/-1 |  | 0x07/9b |  |
| 0x2af | wbinvd | 0/-1 | 0F | 0x07/09 |  |
| 0x2b0 | wrmsr | 0/0 | 0F | 0x07/30 |  |
| 0x2b1 | _wrxmsr | 0/0 | 0F | 0x07/30 |  |
| 0x2b2 | xadd | 2/2 | 0F | 0x0d/c0->S5 |  |
| 0x2b3 | xchg | 2/2 |  | 0x0d/90->S6 ; 0x01+W/86 |  |
| 0x2b4 | xlat | 0/-1 |  | 0x07/d7 |  |
| 0x2b5 | xor | 2/1 |  | 0x14+WS/34 ; 0x02+WS/80 ; 0x01+WD/30 |  |
| 0x2b6 | xorpd | 2/1 | 66 0F | 0x01/57 |  |
| 0x2b7 | xorps | 2/1 | 0F | 0x01/57 |  |
| 0x2b8 | cmppd | 3/1 | 66 0F | 0x0d/c2->S7 |  |
| 0x2b9 | cmpps | 3/1 | 0F 38/3A | 0x0d/c2->S7 |  |
| 0x2ba | cmpsd | 3/1 | F2 0F | 0x0d/c2->S7 |  |
| 0x2bb | cmpss | 3/1 | F3 0F | 0x0d/c2->S7 |  |
| 0x2bc | check | 2/1 |  | 0x0b+D/8c ; 0x03+W/a0 ; 0x05/b0 ; 0x02+W/c6 ; 0x01+WD/88 | operands reversed in tuple |
| 0x2bd | extrq | 2/-1 | 66 0F | 0x01/79 |  |
| 0x2be | extrq | 3/-1 | 66 0F | 0x0d/78->S8 |  |
| 0x2bf | insertq | 2/-1 | F2 0F | 0x01/79 |  |
| 0x2c0 | insertq | 4/-1 | F2 0F | 0x0d/78->S9 |  |
| 0x2c1 | lzcnt | 2/1 | F3 0F | 0x01/bd | operands reversed in tuple |
| 0x2c2 | movntsd | 2/1 | F2 0F | 0x01/2b | operands reversed in tuple |
| 0x2c3 | movntss | 2/1 | F3 0F | 0x01/2b | operands reversed in tuple |
| 0x2c4 | rdtscp | 0/3 | 0F 01 | 0x07/f9 |  |
| 0x2c5 | xrstor | 1/0 | 0F | 0x01/ae |  |
| 0x2c6 | xsave | 1/0 | 0F | 0x01/ae | operands reversed in tuple |
| 0x2c7 | xsaveopt | 1/0 | 0F | 0x01/ae | operands reversed in tuple |
| 0x2c8 | xrstor64 | 1/0 | 0F | 0x01/ae |  |
| 0x2c9 | xsave64 | 1/0 | 0F | 0x01/ae | operands reversed in tuple |
| 0x2ca | xsaveopt64 | 1/0 | 0F | 0x01/ae | operands reversed in tuple |
| 0x2cb | xgetbv | 0/0 | 0F 01 | 0x07/d0 |  |
| 0x2cc | xsetbv | 0/0 | 0F 01 | 0x07/d1 |  |
| 0x2cd | popcnt | 2/1 | F3 0F | 0x01/b8 | operands reversed in tuple |
| 0x2ce | crc32 | 2/1 | F2 0F | 0x01+W/38 | 2nd opcode byte 0xf0 |
| 0x2cf | aesenc | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/dc |  |
| 0x2d0 | aesenclast | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/dd |  |
| 0x2d1 | aesdec | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/de |  |
| 0x2d2 | aesdeclast | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/df |  |
| 0x2d3 | aesimc | 2/1 | [66 unless MMX reg] 0F 38/3A | 0x01/db | operands reversed in tuple |
| 0x2d4 | aeskeygenassist | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/df | operands reversed in tuple |
| 0x2d5 | pclmulqdq | 3/1 | [66 unless MMX reg] 0F 38/3A | 0x01/44 |  |
| 0x2d6 | vaddpd | 3/1 | VEX 66 0F | 0x01/58 | operands reversed in tuple |
| 0x2d7 | vaddps | 3/1 | VEX 0F | 0x01/58 | operands reversed in tuple |
| 0x2d8 | vaddsd | 3/1 | VEX F2 0F | 0x01/58 | operands reversed in tuple |
| 0x2d9 | vaddss | 3/1 | VEX F3 0F | 0x01/58 | operands reversed in tuple |
| 0x2da | vaddsubpd | 3/1 | VEX 66 0F | 0x01/d0 | operands reversed in tuple |
| 0x2db | vaddsubps | 3/1 | VEX F2 0F | 0x01/d0 | operands reversed in tuple |
| 0x2dc | vaesdec | 3/1 | VEX 66 0F | 0x01/de | operands reversed in tuple |
| 0x2dd | vaesdeclast | 3/1 | VEX 66 0F | 0x01/df | operands reversed in tuple |
| 0x2de | vaesenc | 3/1 | VEX 66 0F | 0x01/dc | operands reversed in tuple |
| 0x2df | vaesenclast | 3/1 | VEX 66 0F | 0x01/dd | operands reversed in tuple |
| 0x2e0 | vaesimc | 2/1 | VEX 66 0F | 0x01/db | operands reversed in tuple |
| 0x2e1 | vaeskeygenassist | 3/1 | VEX 66 0F | 0x01/df | operands reversed in tuple |
| 0x2e2 | vandnpd | 3/1 | VEX 66 0F | 0x01/55 | operands reversed in tuple |
| 0x2e3 | vandnps | 3/1 | VEX 0F | 0x01/55 | operands reversed in tuple |
| 0x2e4 | vandpd | 3/1 | VEX 66 0F | 0x01/54 | operands reversed in tuple |
| 0x2e5 | vandps | 3/1 | VEX 0F | 0x01/54 | operands reversed in tuple |
| 0x2e6 | vblendpd | 4/1 | VEX 66 0F | 0x01/0d | operands reversed in tuple |
| 0x2e7 | vblendps | 4/1 | VEX 66 0F | 0x01/0c | operands reversed in tuple |
| 0x2e8 | vblendvpd | 4/1 | VEX 66 0F | 0x01/4b | operands reversed in tuple |
| 0x2e9 | vblendvps | 4/1 | VEX 66 0F | 0x01/4a | operands reversed in tuple |
| 0x2ea | vbroadcastf128 | 2/1 | VEX 66 0F | 0x01/1a | operands reversed in tuple |
| 0x2eb | vbroadcastsd | 2/1 | VEX 66 0F | 0x01/19 | operands reversed in tuple |
| 0x2ec | vbroadcastss | 2/1 | VEX 66 0F | 0x01/18 | operands reversed in tuple |
| 0x2ed | vcmppd | 4/1 | VEX 66 0F | 0x01/c2 | operands reversed in tuple |
| 0x2ee | vcmpps | 4/1 | VEX 0F | 0x01/c2 | operands reversed in tuple |
| 0x2ef | vcmpsd | 4/1 | VEX F2 0F | 0x01/c2 | operands reversed in tuple |
| 0x2f0 | vcmpss | 4/1 | VEX F3 0F | 0x01/c2 | operands reversed in tuple |
| 0x2f1 | vcomisd | 2/1 | VEX 66 0F | 0x01/2f |  |
| 0x2f2 | vcomiss | 2/1 | VEX 0F | 0x01/2f |  |
| 0x2f3 | vcvtdq2pd | 2/1 | VEX F3 0F | 0x01/e6 | operands reversed in tuple |
| 0x2f4 | vcvtdq2ps | 2/1 | VEX 0F | 0x01/5b | operands reversed in tuple |
| 0x2f5 | vcvtpd2dq | 2/1 | VEX F2 0F | 0x01/e6 | operands reversed in tuple |
| 0x2f6 | vcvtpd2pi | 2/1 | VEX 66 0F | 0x01/2d | operands reversed in tuple |
| 0x2f7 | vcvtpd2ps | 2/1 | VEX 66 0F | 0x01/5a | operands reversed in tuple |
| 0x2f8 | vcvtpi2pd | 2/1 | VEX 66 0F | 0x01/2a | operands reversed in tuple |
| 0x2f9 | vcvtpi2ps | 2/1 | VEX 0F | 0x01/2a | operands reversed in tuple |
| 0x2fa | vcvtps2dq | 2/1 | VEX 66 0F | 0x01/5b | operands reversed in tuple |
| 0x2fb | vcvtps2pd | 2/1 | VEX 0F | 0x01/5a | operands reversed in tuple |
| 0x2fc | vcvtps2pi | 2/1 | VEX 0F | 0x01/2d | operands reversed in tuple |
| 0x2fd | vcvtsd2si | 2/1 | VEX F2 0F | 0x01/2d | operands reversed in tuple |
| 0x2fe | vcvtsd2ss | 3/1 | VEX F2 0F | 0x01/5a | operands reversed in tuple |
| 0x2ff | vcvtsi2sd | 3/1 | VEX F2 0F | 0x01/2a | operands reversed in tuple |
| 0x300 | vcvtsi2ss | 3/1 | VEX F3 0F | 0x01/2a | operands reversed in tuple |
| 0x301 | vcvtss2sd | 3/1 | VEX F3 0F | 0x01/5a | operands reversed in tuple |
| 0x302 | vcvtss2si | 2/1 | VEX F3 0F | 0x01/2d | operands reversed in tuple |
| 0x303 | vcvttpd2dq | 2/1 | VEX 66 0F | 0x01/e6 | operands reversed in tuple |
| 0x304 | vcvttpd2pi | 2/1 | VEX 66 0F | 0x01/2c | operands reversed in tuple |
| 0x305 | vcvttps2dq | 2/1 | VEX F3 0F | 0x01/5b | operands reversed in tuple |
| 0x306 | vcvttps2pi | 2/1 | VEX 0F | 0x01/2c | operands reversed in tuple |
| 0x307 | vcvttsd2si | 2/1 | VEX F2 0F | 0x01/2c | operands reversed in tuple |
| 0x308 | vcvttss2si | 2/1 | VEX F3 0F | 0x01/2c | operands reversed in tuple |
| 0x309 | vdivpd | 3/1 | VEX 66 0F | 0x01/5e | operands reversed in tuple |
| 0x30a | vdivps | 3/1 | VEX 0F | 0x01/5e | operands reversed in tuple |
| 0x30b | vdivsd | 3/1 | VEX F2 0F | 0x01/5e | operands reversed in tuple |
| 0x30c | vdivss | 3/1 | VEX F3 0F | 0x01/5e | operands reversed in tuple |
| 0x30d | vdppd | 4/1 | VEX 66 0F | 0x01/41 | operands reversed in tuple |
| 0x30e | vdpps | 4/1 | VEX 66 0F | 0x01/40 | operands reversed in tuple |
| 0x30f | vextractf128 | 3/1 | VEX 66 0F | 0x0d/19->S0 | operands reversed in tuple |
| 0x310 | vextractps | 3/1 | VEX 66 0F | 0x0d/17->S0 | operands reversed in tuple |
| 0x311 | vhaddpd | 3/1 | VEX 66 0F | 0x01/7c | operands reversed in tuple |
| 0x312 | vhaddps | 3/1 | VEX F2 0F | 0x01/7c | operands reversed in tuple |
| 0x313 | vhsubpd | 3/1 | VEX 66 0F | 0x01/7d | operands reversed in tuple |
| 0x314 | vhsubps | 3/1 | VEX F2 0F | 0x01/7d | operands reversed in tuple |
| 0x315 | vinsertf128 | 4/1 | VEX 66 0F | 0x01/18 | operands reversed in tuple |
| 0x316 | vinsertps | 4/1 | VEX 66 0F | 0x01/21 | operands reversed in tuple |
| 0x317 | vlddqu | 2/1 | VEX F2 0F | 0x01/f0 | operands reversed in tuple |
| 0x318 | vldmxcsr | 1/1 | VEX 0F | 0x01/ae |  |
| 0x319 | vmaskmovdqu | 2/1 | VEX 66 0F | 0x01/f7 |  |
| 0x31a | vmaskmovpd | 3/1 | VEX 66 0F | 0x0d/2d->Sa | operands reversed in tuple |
| 0x31b | _vmovpdmem | 3/1 | VEX 66 0F | 0x01/2f | operands reversed in tuple |
| 0x31c | vmaskmovps | 3/1 | VEX 66 0F | 0x0d/2c->Sa | operands reversed in tuple |
| 0x31d | _vmovpsmem | 3/1 | VEX 66 0F | 0x01/2e | operands reversed in tuple |
| 0x31e | vmaxpd | 3/1 | VEX 66 0F | 0x01/5f | operands reversed in tuple |
| 0x31f | vmaxps | 3/1 | VEX 0F | 0x01/5f | operands reversed in tuple |
| 0x320 | vmaxsd | 3/1 | VEX F2 0F | 0x01/5f | operands reversed in tuple |
| 0x321 | vmaxss | 3/1 | VEX F3 0F | 0x01/5f | operands reversed in tuple |
| 0x322 | vminpd | 3/1 | VEX 66 0F | 0x01/5d | operands reversed in tuple |
| 0x323 | vminps | 3/1 | VEX 0F | 0x01/5d | operands reversed in tuple |
| 0x324 | vminsd | 3/1 | VEX F2 0F | 0x01/5d | operands reversed in tuple |
| 0x325 | vminss | 3/1 | VEX F3 0F | 0x01/5d | operands reversed in tuple |
| 0x326 | vmovapd | 2/1 | VEX 66 0F | 0x0d/28->Sb | operands reversed in tuple |
| 0x327 | vmovaps | 2/1 | VEX 0F | 0x0d/28->Sb | operands reversed in tuple |
| 0x328 | vmovd | 2/1 | VEX 66 0F | 0x0d/6e->Sc | operands reversed in tuple |
| 0x329 | vmovddup | 2/1 | VEX F2 0F | 0x01/12 | operands reversed in tuple |
| 0x32a | vmovdqa | 2/1 | VEX 66 0F | 0x0d/6f->Sd | operands reversed in tuple |
| 0x32b | vmovdqu | 2/1 | VEX F3 0F | 0x0d/6f->Sd | operands reversed in tuple |
| 0x32c | vmovhlps | 3/1 | VEX 0F | 0x01/12 | operands reversed in tuple |
| 0x32d | vmovhpd | 2/1 | VEX 66 0F | 0x0d/16->Se | operands reversed in tuple |
| 0x32e | vmovhpd | 3/1 | VEX 66 0F | 0x01/16 | operands reversed in tuple |
| 0x32f | vmovhps | 2/1 | VEX 0F | 0x0d/16->Sb | operands reversed in tuple |
| 0x330 | vmovhps | 3/1 | VEX 0F | 0x01/16 | operands reversed in tuple |
| 0x331 | vmovlhps | 3/1 | VEX 0F | 0x01/16 | operands reversed in tuple |
| 0x332 | vmovlpd | 2/1 | VEX 66 0F | 0x0d/12->Se | operands reversed in tuple |
| 0x333 | vmovlpd | 3/1 | VEX 66 0F | 0x01/12 | operands reversed in tuple |
| 0x334 | vmovlps | 2/1 | VEX 0F | 0x0d/12->Sb | operands reversed in tuple |
| 0x335 | vmovlps | 3/1 | VEX 0F | 0x01/12 | operands reversed in tuple |
| 0x336 | vmovmskpd | 2/1 | VEX 66 0F | 0x01/50 | operands reversed in tuple |
| 0x337 | vmovmskps | 2/1 | VEX 0F | 0x01/50 | operands reversed in tuple |
| 0x338 | vmovntdq | 2/1 | VEX 66 0F | 0x01/e7 | operands reversed in tuple |
| 0x339 | vmovntdqa | 2/1 | VEX 66 0F | 0x01/2a | operands reversed in tuple |
| 0x33a | vmovntpd | 2/1 | VEX 66 0F | 0x01/2b | operands reversed in tuple |
| 0x33b | vmovntps | 2/1 | VEX 0F | 0x01/2b | operands reversed in tuple |
| 0x33c | vmovq | 2/1 | VEX F3 0F | 0x0d/7e->Sf | operands reversed in tuple |
| 0x33d | vmovq | 2/1 | VEX 66 0F | 0x01/d6 | operands reversed in tuple |
| 0x33e | vmovsd | 2/1 | VEX F2 0F | 0x0d/10->Sb | operands reversed in tuple |
| 0x33f | vmovsd | 3/1 | VEX F2 0F | 0x01/10 | operands reversed in tuple |
| 0x340 | vmovshdup | 2/1 | VEX F3 0F | 0x01/16 | operands reversed in tuple |
| 0x341 | vmovsldup | 2/1 | VEX F3 0F | 0x01/12 | operands reversed in tuple |
| 0x342 | vmovss | 2/1 | VEX F3 0F | 0x0d/10->Sb | operands reversed in tuple |
| 0x343 | vmovss | 3/1 | VEX F3 0F | 0x01/10 | operands reversed in tuple |
| 0x344 | vmovupd | 2/1 | VEX 66 0F | 0x0d/10->Sb | operands reversed in tuple |
| 0x345 | vmovups | 2/1 | VEX 0F | 0x0d/10->Sb | operands reversed in tuple |
| 0x346 | vmpsadbw | 4/1 | VEX 66 0F | 0x01/42 | operands reversed in tuple |
| 0x347 | vmulpd | 3/1 | VEX 66 0F | 0x01/59 | operands reversed in tuple |
| 0x348 | vmulps | 3/1 | VEX 0F | 0x01/59 | operands reversed in tuple |
| 0x349 | vmulsd | 3/1 | VEX F2 0F | 0x01/59 | operands reversed in tuple |
| 0x34a | vmulss | 3/1 | VEX F3 0F | 0x01/59 | operands reversed in tuple |
| 0x34b | vorpd | 3/1 | VEX 66 0F | 0x01/56 | operands reversed in tuple |
| 0x34c | vorps | 3/1 | VEX 0F | 0x01/56 | operands reversed in tuple |
| 0x34d | vpabsb | 2/1 | VEX 66 0F | 0x01/1c | operands reversed in tuple |
| 0x34e | vpabsd | 2/1 | VEX 66 0F | 0x01/1e | operands reversed in tuple |
| 0x34f | vpabsw | 2/1 | VEX 66 0F | 0x01/1d | operands reversed in tuple |
| 0x350 | vpackssdw | 3/1 | VEX 66 0F | 0x01/6b | operands reversed in tuple |
| 0x351 | vpacksswb | 3/1 | VEX 66 0F | 0x01/63 | operands reversed in tuple |
| 0x352 | vpackusdw | 3/1 | VEX 66 0F | 0x01/2b | operands reversed in tuple |
| 0x353 | vpackuswb | 3/1 | VEX 66 0F | 0x01/67 | operands reversed in tuple |
| 0x354 | vpaddb | 3/1 | VEX 66 0F | 0x01/fc | operands reversed in tuple |
| 0x355 | vpaddd | 3/1 | VEX 66 0F | 0x01/fe | operands reversed in tuple |
| 0x356 | vpaddq | 3/1 | VEX 66 0F | 0x01/d4 | operands reversed in tuple |
| 0x357 | vpaddsb | 3/1 | VEX 66 0F | 0x01/ec | operands reversed in tuple |
| 0x358 | vpaddsw | 3/1 | VEX 66 0F | 0x01/ed | operands reversed in tuple |
| 0x359 | vpaddusb | 3/1 | VEX 66 0F | 0x01/dc | operands reversed in tuple |
| 0x35a | vpaddusw | 3/1 | VEX 66 0F | 0x01/dd | operands reversed in tuple |
| 0x35b | vpaddw | 3/1 | VEX 66 0F | 0x01/fd | operands reversed in tuple |
| 0x35c | vpalignr | 4/1 | VEX 66 0F | 0x01/0f | operands reversed in tuple |
| 0x35d | vpand | 3/1 | VEX 66 0F | 0x01/db | operands reversed in tuple |
| 0x35e | vpandn | 3/1 | VEX 66 0F | 0x01/df | operands reversed in tuple |
| 0x35f | vpavgb | 3/1 | VEX 66 0F | 0x01/e0 | operands reversed in tuple |
| 0x360 | vpavgw | 3/1 | VEX 66 0F | 0x01/e3 | operands reversed in tuple |
| 0x361 | vpblendvb | 4/1 | VEX 66 0F | 0x01/4c | operands reversed in tuple |
| 0x362 | vpblendw | 4/1 | VEX 66 0F | 0x01/0e | operands reversed in tuple |
| 0x363 | vpclmulqdq | 4/1 | VEX 66 0F | 0x01/44 | operands reversed in tuple |
| 0x364 | vpcmpeqb | 3/1 | VEX 66 0F | 0x01/74 | operands reversed in tuple |
| 0x365 | vpcmpeqd | 3/1 | VEX 66 0F | 0x01/76 | operands reversed in tuple |
| 0x366 | vpcmpeqq | 3/1 | VEX 66 0F | 0x01/29 | operands reversed in tuple |
| 0x367 | vpcmpeqw | 3/1 | VEX 66 0F | 0x01/75 | operands reversed in tuple |
| 0x368 | vpcmpestri | 3/1 | VEX 66 0F | 0x01/61 |  |
| 0x369 | vpcmpestrm | 3/1 | VEX 66 0F | 0x01/60 |  |
| 0x36a | vpcmpgtb | 3/1 | VEX 66 0F | 0x01/64 | operands reversed in tuple |
| 0x36b | vpcmpgtd | 3/1 | VEX 66 0F | 0x01/66 | operands reversed in tuple |
| 0x36c | vpcmpgtq | 3/1 | VEX 66 0F | 0x01/37 | operands reversed in tuple |
| 0x36d | vpcmpgtw | 3/1 | VEX 66 0F | 0x01/65 | operands reversed in tuple |
| 0x36e | vpcmpistri | 3/1 | VEX 66 0F | 0x01/63 |  |
| 0x36f | vpcmpistrm | 3/1 | VEX 66 0F | 0x01/62 |  |
| 0x370 | vperm2f128 | 4/1 | VEX 66 0F | 0x01/06 | operands reversed in tuple |
| 0x371 | vpermilpd | 3/1 | VEX 66 0F | 0x01/05 | operands reversed in tuple |
| 0x372 | vpermilpd | 3/1 | VEX 66 0F | 0x01/0d | operands reversed in tuple |
| 0x373 | vpermilps | 3/1 | VEX 66 0F | 0x01/04 | operands reversed in tuple |
| 0x374 | vpermilps | 3/1 | VEX 66 0F | 0x01/0c | operands reversed in tuple |
| 0x375 | vpextrb | 3/1 | VEX 66 0F | 0x0d/14->form 0x19 -> S | operands reversed in tuple |
| 0x376 | vpextrd | 3/1 | VEX 66 0F | 0x0d/16->form 0x19 -> S | operands reversed in tuple |
| 0x377 | vpextrq | 3/1 | VEX 66 0F | 0x0d/16->form 0x19 -> S | operands reversed in tuple |
| 0x378 | vpextrw | 3/1 | VEX 66 0F | 0x01/c5 | operands reversed in tuple |
| 0x379 | vpextrw | 3/1 | VEX 66 0F | 0x0d/15->form 0x19 -> S | operands reversed in tuple |
| 0x37a | vphaddd | 3/1 | VEX 66 0F | 0x01/02 | operands reversed in tuple |
| 0x37b | vphaddsw | 3/1 | VEX 66 0F | 0x01/03 | operands reversed in tuple |
| 0x37c | vphaddw | 3/1 | VEX 66 0F | 0x01/01 | operands reversed in tuple |
| 0x37d | vphminposuw | 2/1 | VEX 66 0F | 0x01/41 | operands reversed in tuple |
| 0x37e | vphsubd | 3/1 | VEX 66 0F | 0x01/06 | operands reversed in tuple |
| 0x37f | vphsubsw | 3/1 | VEX 66 0F | 0x01/07 | operands reversed in tuple |
| 0x380 | vphsubw | 3/1 | VEX 66 0F | 0x01/05 | operands reversed in tuple |
| 0x381 | vpinsrb | 4/1 | VEX 66 0F | 0x0d/20->form 0x1a -> S | operands reversed in tuple |
| 0x382 | vpinsrd | 4/1 | VEX 66 0F | 0x0d/22->form 0x1a -> S | operands reversed in tuple |
| 0x383 | vpinsrq | 4/1 | VEX 66 0F | 0x0d/22->form 0x1a -> S | VEX.L=1(256); operands reversed in tuple |
| 0x384 | vpinsrw | 4/1 | VEX 66 0F | 0x0d/c4->form 0x1a -> S | operands reversed in tuple |
| 0x385 | vpmaddubsw | 3/1 | VEX 66 0F | 0x01/04 | operands reversed in tuple |
| 0x386 | vpmaddwd | 3/1 | VEX 66 0F | 0x01/f5 | operands reversed in tuple |
| 0x387 | vpmaxsb | 3/1 | VEX 66 0F | 0x01/3c | operands reversed in tuple |
| 0x388 | vpmaxsd | 3/1 | VEX 66 0F | 0x01/3d | operands reversed in tuple |
| 0x389 | vpmaxsw | 3/1 | VEX 66 0F | 0x01/ee | operands reversed in tuple |
| 0x38a | vpmaxub | 3/1 | VEX 66 0F | 0x01/de | operands reversed in tuple |
| 0x38b | vpmaxud | 3/1 | VEX 66 0F | 0x01/3f | operands reversed in tuple |
| 0x38c | vpmaxuw | 3/1 | VEX 66 0F | 0x01/3e | operands reversed in tuple |
| 0x38d | vpminsb | 3/1 | VEX 66 0F | 0x01/38 | operands reversed in tuple |
| 0x38e | vpminsd | 3/1 | VEX 66 0F | 0x01/39 | operands reversed in tuple |
| 0x38f | vpminsw | 3/1 | VEX 66 0F | 0x01/ea | operands reversed in tuple |
| 0x390 | vpminub | 3/1 | VEX 66 0F | 0x01/da | operands reversed in tuple |
| 0x391 | vpminud | 3/1 | VEX 66 0F | 0x01/3b | operands reversed in tuple |
| 0x392 | vpminuw | 3/1 | VEX 66 0F | 0x01/3a | operands reversed in tuple |
| 0x393 | vpmovmskb | 2/1 | VEX 66 0F | 0x01/d7 | operands reversed in tuple |
| 0x394 | vpmovsxbd | 2/1 | VEX 66 0F | 0x01/21 | operands reversed in tuple |
| 0x395 | vpmovsxbq | 2/1 | VEX 66 0F | 0x01/22 | operands reversed in tuple |
| 0x396 | vpmovsxbw | 2/1 | VEX 66 0F | 0x01/20 | operands reversed in tuple |
| 0x397 | vpmovsxdq | 2/1 | VEX 66 0F | 0x01/25 | operands reversed in tuple |
| 0x398 | vpmovsxwd | 2/1 | VEX 66 0F | 0x01/23 | operands reversed in tuple |
| 0x399 | vpmovsxwq | 2/1 | VEX 66 0F | 0x01/24 | operands reversed in tuple |
| 0x39a | vpmovzxbd | 2/1 | VEX 66 0F | 0x01/31 | operands reversed in tuple |
| 0x39b | vpmovzxbq | 2/1 | VEX 66 0F | 0x01/32 | operands reversed in tuple |
| 0x39c | vpmovzxbw | 2/1 | VEX 66 0F | 0x01/30 | operands reversed in tuple |
| 0x39d | vpmovzxdq | 2/1 | VEX 66 0F | 0x01/35 | operands reversed in tuple |
| 0x39e | vpmovzxwd | 2/1 | VEX 66 0F | 0x01/33 | operands reversed in tuple |
| 0x39f | vpmovzxwq | 2/1 | VEX 66 0F | 0x01/34 | operands reversed in tuple |
| 0x3a0 | vpmuldq | 3/1 | VEX 66 0F | 0x01/28 | operands reversed in tuple |
| 0x3a1 | vpmulhrsw | 3/1 | VEX 66 0F | 0x01/0b | operands reversed in tuple |
| 0x3a2 | vpmulhrw | 3/1 | VEX 66 0F | 0x01/b7 | operands reversed in tuple |
| 0x3a3 | vpmulhuw | 3/1 | VEX 66 0F | 0x01/e4 | operands reversed in tuple |
| 0x3a4 | vpmulhw | 3/1 | VEX 66 0F | 0x01/e5 | operands reversed in tuple |
| 0x3a5 | vpmulld | 3/1 | VEX 66 0F | 0x01/40 | operands reversed in tuple |
| 0x3a6 | vpmullw | 3/1 | VEX 66 0F | 0x01/d5 | operands reversed in tuple |
| 0x3a7 | vpmuludq | 3/1 | VEX 66 0F | 0x01/f4 | operands reversed in tuple |
| 0x3a8 | vpor | 3/1 | VEX 66 0F | 0x01/eb | operands reversed in tuple |
| 0x3a9 | vpsadbw | 3/1 | VEX 66 0F | 0x01/f6 | operands reversed in tuple |
| 0x3aa | vpshufb | 3/1 | VEX 66 0F | 0x01/00 | operands reversed in tuple |
| 0x3ab | vpshufd | 3/1 | VEX 66 0F | 0x01/70 | operands reversed in tuple |
| 0x3ac | vpshufhw | 3/1 | VEX F3 0F | 0x01/70 | operands reversed in tuple |
| 0x3ad | vpshuflw | 3/1 | VEX F2 0F | 0x01/70 | operands reversed in tuple |
| 0x3ae | vpsignb | 3/1 | VEX 66 0F | 0x01/08 | operands reversed in tuple |
| 0x3af | vpsignd | 3/1 | VEX 66 0F | 0x01/0a | operands reversed in tuple |
| 0x3b0 | vpsignw | 3/1 | VEX 66 0F | 0x01/09 | operands reversed in tuple |
| 0x3b1 | vpslld | 3/1 | VEX 66 0F | 0x16/72 | operands reversed in tuple |
| 0x3b2 | vpslldq | 3/1 | VEX 66 0F | 0x16/73 | operands reversed in tuple |
| 0x3b3 | vpsllq | 3/1 | VEX 66 0F | 0x16/73 | operands reversed in tuple |
| 0x3b4 | vpsllw | 3/1 | VEX 66 0F | 0x16/71 | operands reversed in tuple |
| 0x3b5 | vpsrad | 3/1 | VEX 66 0F | 0x16/72 | operands reversed in tuple |
| 0x3b6 | vpsraw | 3/1 | VEX 66 0F | 0x16/71 | operands reversed in tuple |
| 0x3b7 | vpsrld | 3/1 | VEX 66 0F | 0x16/72 | operands reversed in tuple |
| 0x3b8 | vpsrldq | 3/1 | VEX 66 0F | 0x16/73 | operands reversed in tuple |
| 0x3b9 | vpsrlq | 3/1 | VEX 66 0F | 0x16/73 | operands reversed in tuple |
| 0x3ba | vpsrlw | 3/1 | VEX 66 0F | 0x16/71 | operands reversed in tuple |
| 0x3bb | vpsubb | 3/1 | VEX 66 0F | 0x01/f8 | operands reversed in tuple |
| 0x3bc | vpsubd | 3/1 | VEX 66 0F | 0x01/fa | operands reversed in tuple |
| 0x3bd | vpsubq | 3/1 | VEX 66 0F | 0x01/fb | operands reversed in tuple |
| 0x3be | vpsubsb | 3/1 | VEX 66 0F | 0x01/e8 | operands reversed in tuple |
| 0x3bf | vpsubsw | 3/1 | VEX 66 0F | 0x01/e9 | operands reversed in tuple |
| 0x3c0 | vpsubusb | 3/1 | VEX 66 0F | 0x01/d8 | operands reversed in tuple |
| 0x3c1 | vpsubusw | 3/1 | VEX 66 0F | 0x01/d9 | operands reversed in tuple |
| 0x3c2 | vpsubw | 3/1 | VEX 66 0F | 0x01/f9 | operands reversed in tuple |
| 0x3c3 | vptest | 2/1 | VEX 66 0F | 0x01/17 |  |
| 0x3c4 | vpunpckhbw | 3/1 | VEX 66 0F | 0x01/68 | operands reversed in tuple |
| 0x3c5 | vpunpckhdq | 3/1 | VEX 66 0F | 0x01/6a | operands reversed in tuple |
| 0x3c6 | vpunpckhqdq | 3/1 | VEX 66 0F | 0x01/6d | operands reversed in tuple |
| 0x3c7 | vpunpckhwd | 3/1 | VEX 66 0F | 0x01/69 | operands reversed in tuple |
| 0x3c8 | vpunpcklbw | 3/1 | VEX 66 0F | 0x01/60 | operands reversed in tuple |
| 0x3c9 | vpunpckldq | 3/1 | VEX 66 0F | 0x01/62 | operands reversed in tuple |
| 0x3ca | vpunpcklqdq | 3/1 | VEX 66 0F | 0x01/6c | operands reversed in tuple |
| 0x3cb | vpunpcklwd | 3/1 | VEX 66 0F | 0x01/61 | operands reversed in tuple |
| 0x3cc | vpxor | 3/1 | VEX 66 0F | 0x01/ef | operands reversed in tuple |
| 0x3cd | vrcpps | 2/1 | VEX 0F | 0x01/53 | operands reversed in tuple |
| 0x3ce | vrcpss | 3/1 | VEX F3 0F | 0x01/53 | operands reversed in tuple |
| 0x3cf | vroundpd | 3/1 | VEX 66 0F | 0x01/09 | operands reversed in tuple |
| 0x3d0 | vroundps | 3/1 | VEX 66 0F | 0x01/08 | operands reversed in tuple |
| 0x3d1 | vroundsd | 4/1 | VEX 66 0F | 0x01/0b | operands reversed in tuple |
| 0x3d2 | vroundss | 4/1 | VEX 66 0F | 0x01/0a | operands reversed in tuple |
| 0x3d3 | vrsqrtps | 2/1 | VEX 0F | 0x01/52 | operands reversed in tuple |
| 0x3d4 | vrsqrtss | 3/1 | VEX F3 0F | 0x01/52 | operands reversed in tuple |
| 0x3d5 | vshufpd | 4/1 | VEX 66 0F | 0x0d/c6->form 0x1a -> S | operands reversed in tuple |
| 0x3d6 | vshufps | 4/1 | VEX 0F | 0x0d/c6->form 0x1a -> S | operands reversed in tuple |
| 0x3d7 | vsqrtpd | 2/1 | VEX 66 0F | 0x01/51 | operands reversed in tuple |
| 0x3d8 | vsqrtps | 2/1 | VEX 0F | 0x01/51 | operands reversed in tuple |
| 0x3d9 | vsqrtsd | 3/1 | VEX F2 0F | 0x01/51 | operands reversed in tuple |
| 0x3da | vsqrtss | 3/1 | VEX F3 0F | 0x01/51 | operands reversed in tuple |
| 0x3db | vstmxcsr | 1/1 | VEX 0F | 0x01/ae | operands reversed in tuple |
| 0x3dc | vsubpd | 3/1 | VEX 66 0F | 0x01/5c | operands reversed in tuple |
| 0x3dd | vsubps | 3/1 | VEX 0F | 0x01/5c | operands reversed in tuple |
| 0x3de | vsubsd | 3/1 | VEX F2 0F | 0x01/5c | operands reversed in tuple |
| 0x3df | vsubss | 3/1 | VEX F3 0F | 0x01/5c | operands reversed in tuple |
| 0x3e0 | vtestpd | 2/1 | VEX 66 0F | 0x01/0f |  |
| 0x3e1 | vtestps | 2/1 | VEX 66 0F | 0x01/0e |  |
| 0x3e2 | vucomisd | 2/1 | VEX 66 0F | 0x01/2e |  |
| 0x3e3 | vucomiss | 2/1 | VEX 0F | 0x01/2e |  |
| 0x3e4 | vunpckhpd | 3/1 | VEX 66 0F | 0x01/15 | operands reversed in tuple |
| 0x3e5 | vunpckhps | 3/1 | VEX 0F | 0x01/15 | operands reversed in tuple |
| 0x3e6 | vunpcklpd | 3/1 | VEX 66 0F | 0x01/14 | operands reversed in tuple |
| 0x3e7 | vunpcklps | 3/1 | VEX 0F | 0x01/14 | operands reversed in tuple |
| 0x3e8 | vxorpd | 3/1 | VEX 66 0F | 0x01/57 | operands reversed in tuple |
| 0x3e9 | vxorps | 3/1 | VEX 0F | 0x01/57 | operands reversed in tuple |
| 0x3ea | vzeroall | 0/1 | VEX 0F | 0x07/77 | operands reversed in tuple |
| 0x3eb | vzeroupper | 0/1 | VEX 0F | 0x07/77 | operands reversed in tuple |
| 0x3ec | vcmpeqpd | 3/1 | VEX 66 0F | 0x17/c2 | operands reversed in tuple |
| 0x3ed | vcmpeqps | 3/1 | VEX 0F | 0x17/c2 | operands reversed in tuple |
| 0x3ee | vcmpeqsd | 3/1 | VEX F2 0F | 0x17/c2 | operands reversed in tuple |
| 0x3ef | vcmpeqss | 3/1 | VEX F3 0F | 0x17/c2 | operands reversed in tuple |
| 0x3f0 | vcmplepd | 3/1 | VEX 66 0F | 0x17/c2 | operands reversed in tuple |
| 0x3f1 | vcmpleps | 3/1 | VEX 0F | 0x17/c2 | operands reversed in tuple |
| 0x3f2 | vcmplesd | 3/1 | VEX F2 0F | 0x17/c2 | operands reversed in tuple |
| 0x3f3 | vcmpless | 3/1 | VEX F3 0F | 0x17/c2 | operands reversed in tuple |
| 0x3f4 | vcmpltpd | 3/1 | VEX 66 0F | 0x17/c2 | operands reversed in tuple |
| 0x3f5 | vcmpltps | 3/1 | VEX 0F | 0x17/c2 | operands reversed in tuple |
| 0x3f6 | vcmpltsd | 3/1 | VEX F2 0F | 0x17/c2 | operands reversed in tuple |
| 0x3f7 | vcmpltss | 3/1 | VEX F3 0F | 0x17/c2 | operands reversed in tuple |
| 0x3f8 | vcmpneqpd | 3/1 | VEX 66 0F | 0x17/c2 | operands reversed in tuple |
| 0x3f9 | vcmpneqps | 3/1 | VEX 0F | 0x17/c2 | operands reversed in tuple |
| 0x3fa | vcmpneqsd | 3/1 | VEX F2 0F | 0x17/c2 | operands reversed in tuple |
| 0x3fb | vcmpneqss | 3/1 | VEX F3 0F | 0x17/c2 | operands reversed in tuple |
| 0x3fc | vcmpnlepd | 3/1 | VEX 66 0F | 0x17/c2 | operands reversed in tuple |
| 0x3fd | vcmpnleps | 3/1 | VEX 0F | 0x17/c2 | operands reversed in tuple |
| 0x3fe | vcmpnlesd | 3/1 | VEX F2 0F | 0x17/c2 | operands reversed in tuple |
| 0x3ff | vcmpnless | 3/1 | VEX F3 0F | 0x17/c2 | operands reversed in tuple |
| 0x400 | vcmpnltpd | 3/1 | VEX 66 0F | 0x17/c2 | operands reversed in tuple |
| 0x401 | vcmpnltps | 3/1 | VEX 0F | 0x17/c2 | operands reversed in tuple |
| 0x402 | vcmpnltsd | 3/1 | VEX F2 0F | 0x17/c2 | operands reversed in tuple |
| 0x403 | vcmpnltss | 3/1 | VEX F3 0F | 0x17/c2 | operands reversed in tuple |
| 0x404 | vcmpordpd | 3/1 | VEX 66 0F | 0x17/c2 | operands reversed in tuple |
| 0x405 | vcmpordps | 3/1 | VEX 0F | 0x17/c2 | operands reversed in tuple |
| 0x406 | vcmpordsd | 3/1 | VEX F2 0F | 0x17/c2 | operands reversed in tuple |
| 0x407 | vcmpordss | 3/1 | VEX F3 0F | 0x17/c2 | operands reversed in tuple |
| 0x408 | vcmpunordpd | 3/1 | VEX 66 0F | 0x17/c2 | operands reversed in tuple |
| 0x409 | vcmpunordps | 3/1 | VEX 0F | 0x17/c2 | operands reversed in tuple |
| 0x40a | vcmpunordsd | 3/1 | VEX F2 0F | 0x17/c2 | operands reversed in tuple |
| 0x40b | vcmpunordss | 3/1 | VEX F3 0F | 0x17/c2 | operands reversed in tuple |
| 0x40c | vpcmpeqb | 3/1 | VEX 66 0F | 0x01/74 | operands reversed in tuple |
| 0x40d | vpcmpeqd | 3/1 | VEX 66 0F | 0x01/76 | operands reversed in tuple |
| 0x40e | vpcmpeqw | 3/1 | VEX 66 0F | 0x01/75 | operands reversed in tuple |
| 0x40f | vpcmpeqq | 3/1 | VEX 66 0F | 0x01/29 | operands reversed in tuple |
| 0x410 | vpcmpgtb | 3/1 | VEX 66 0F | 0x01/64 | operands reversed in tuple |
| 0x411 | vpcmpgtd | 3/1 | VEX 66 0F | 0x01/66 | operands reversed in tuple |
| 0x412 | vpcmpgtw | 3/1 | VEX 66 0F | 0x01/65 | operands reversed in tuple |
| 0x413 | vpcmpgtq | 3/1 | VEX 66 0F | 0x01/37 | operands reversed in tuple |
| 0x414 | _vcvtsd2ss2 | 2/1 | VEX F2 0F | 0x01/5a | operands reversed in tuple |
| 0x415 | _vcvtsi2sd2 | 2/1 | VEX F2 0F | 0x01/2a | operands reversed in tuple |
| 0x416 | _vcvtsi2ss2 | 2/1 | VEX F3 0F | 0x01/2a | operands reversed in tuple |
| 0x417 | _vcvtss2sd2 | 2/1 | VEX F3 0F | 0x01/5a | operands reversed in tuple |
| 0x418 | _vrcpss2 | 2/1 | VEX F3 0F | 0x01/53 | operands reversed in tuple |
| 0x419 | _vrsqrtss2 | 2/1 | VEX F3 0F | 0x01/52 | operands reversed in tuple |
| 0x41a | _vsqrtsd | 2/1 | VEX F2 0F | 0x01/51 | operands reversed in tuple |
| 0x41b | _vsqrtss | 2/1 | VEX F3 0F | 0x01/51 | operands reversed in tuple |
| 0x41c | vpermil2pd | 5/1 | VEX 66 0F | 0x01/49 | commutative-swap; operands reversed in tuple |
| 0x41d | vpermil2ps | 5/1 | VEX 66 0F | 0x01/48 | commutative-swap; operands reversed in tuple |
| 0x41e | vfmaddps | 4/1 | VEX 66 0F | 0x01/68 | commutative-swap; operands reversed in tuple |
| 0x41f | vfmaddpd | 4/1 | VEX 66 0F | 0x01/69 | commutative-swap; operands reversed in tuple |
| 0x420 | vfmaddss | 4/1 | VEX 66 0F | 0x01/6a | commutative-swap; operands reversed in tuple |
| 0x421 | vfmaddsd | 4/1 | VEX 66 0F | 0x01/6b | commutative-swap; operands reversed in tuple |
| 0x422 | vfmaddsubps | 4/1 | VEX 66 0F | 0x01/5c | commutative-swap; operands reversed in tuple |
| 0x423 | vfmaddsubpd | 4/1 | VEX 66 0F | 0x01/5d | commutative-swap; operands reversed in tuple |
| 0x424 | vfmsubaddps | 4/1 | VEX 66 0F | 0x01/5e | commutative-swap; operands reversed in tuple |
| 0x425 | vfmsubaddpd | 4/1 | VEX 66 0F | 0x01/5f | commutative-swap; operands reversed in tuple |
| 0x426 | vfmsubps | 4/1 | VEX 66 0F | 0x01/6c | commutative-swap; operands reversed in tuple |
| 0x427 | vfmsubpd | 4/1 | VEX 66 0F | 0x01/6d | commutative-swap; operands reversed in tuple |
| 0x428 | vfmsubss | 4/1 | VEX 66 0F | 0x01/6e | commutative-swap; operands reversed in tuple |
| 0x429 | vfmsubsd | 4/1 | VEX 66 0F | 0x01/6f | commutative-swap; operands reversed in tuple |
| 0x42a | vfnmaddps | 4/1 | VEX 66 0F | 0x01/78 | commutative-swap; operands reversed in tuple |
| 0x42b | vfnmaddpd | 4/1 | VEX 66 0F | 0x01/79 | commutative-swap; operands reversed in tuple |
| 0x42c | vfnmaddss | 4/1 | VEX 66 0F | 0x01/7a | commutative-swap; operands reversed in tuple |
| 0x42d | vfnmaddsd | 4/1 | VEX 66 0F | 0x01/7b | commutative-swap; operands reversed in tuple |
| 0x42e | vfnmsubps | 4/1 | VEX 66 0F | 0x01/7c | commutative-swap; operands reversed in tuple |
| 0x42f | vfnmsubpd | 4/1 | VEX 66 0F | 0x01/7d | commutative-swap; operands reversed in tuple |
| 0x430 | vfnmsubss | 4/1 | VEX 66 0F | 0x01/7e | commutative-swap; operands reversed in tuple |
| 0x431 | vfnmsubsd | 4/1 | VEX 66 0F | 0x01/7f | commutative-swap; operands reversed in tuple |
| 0x432 | vpcomb | 4/1 | VEX | 0x01/cc | operands reversed in tuple |
| 0x433 | vpcomw | 4/1 | VEX | 0x01/cd | operands reversed in tuple |
| 0x434 | vpcomd | 4/1 | VEX | 0x01/ce | operands reversed in tuple |
| 0x435 | vpcomq | 4/1 | VEX | 0x01/cf | operands reversed in tuple |
| 0x436 | vpcomub | 4/1 | VEX | 0x01/ec | operands reversed in tuple |
| 0x437 | vpcomuw | 4/1 | VEX | 0x01/ed | operands reversed in tuple |
| 0x438 | vpcomud | 4/1 | VEX | 0x01/ee | operands reversed in tuple |
| 0x439 | vpcomuq | 4/1 | VEX | 0x01/ef | operands reversed in tuple |
| 0x43a | vpcmov | 4/1 | VEX | 0x01/a2 | commutative-swap; operands reversed in tuple |
| 0x43b | vpperm | 4/1 | VEX | 0x01/a3 | commutative-swap; operands reversed in tuple |
| 0x43c | vpmacssww | 4/1 | VEX | 0x01/85 | operands reversed in tuple |
| 0x43d | vpmacsww | 4/1 | VEX | 0x01/95 | operands reversed in tuple |
| 0x43e | vpmacsswd | 4/1 | VEX | 0x01/86 | operands reversed in tuple |
| 0x43f | vpmacswd | 4/1 | VEX | 0x01/96 | operands reversed in tuple |
| 0x440 | vpmacssdd | 4/1 | VEX | 0x01/8e | operands reversed in tuple |
| 0x441 | vpmacsdd | 4/1 | VEX | 0x01/9e | operands reversed in tuple |
| 0x442 | vpmacssdql | 4/1 | VEX | 0x01/87 | operands reversed in tuple |
| 0x443 | vpmacsdql | 4/1 | VEX | 0x01/97 | operands reversed in tuple |
| 0x444 | vpmacssdqh | 4/1 | VEX | 0x01/8f | operands reversed in tuple |
| 0x445 | vpmacsdqh | 4/1 | VEX | 0x01/9f | operands reversed in tuple |
| 0x446 | vpmadcsswd | 4/1 | VEX | 0x01/a6 | operands reversed in tuple |
| 0x447 | vpmadcswd | 4/1 | VEX | 0x01/b6 | operands reversed in tuple |
| 0x448 | vprotb | 3/1 | VEX | 0x01/c0 | operands reversed in tuple |
| 0x449 | vprotw | 3/1 | VEX | 0x01/c1 | operands reversed in tuple |
| 0x44a | vprotd | 3/1 | VEX | 0x01/c2 | operands reversed in tuple |
| 0x44b | vprotq | 3/1 | VEX | 0x01/c3 | operands reversed in tuple |
| 0x44c | vprotb | 3/1 | VEX | 0x01/90 | commutative-swap; operands reversed in tuple |
| 0x44d | vprotw | 3/1 | VEX | 0x01/91 | commutative-swap; operands reversed in tuple |
| 0x44e | vprotd | 3/1 | VEX | 0x01/92 | commutative-swap; operands reversed in tuple |
| 0x44f | vprotq | 3/1 | VEX | 0x01/93 | commutative-swap; operands reversed in tuple |
| 0x450 | vpshlb | 3/1 | VEX | 0x01/94 | commutative-swap; operands reversed in tuple |
| 0x451 | vpshlw | 3/1 | VEX | 0x01/95 | commutative-swap; operands reversed in tuple |
| 0x452 | vpshld | 3/1 | VEX | 0x01/96 | commutative-swap; operands reversed in tuple |
| 0x453 | vpshlq | 3/1 | VEX | 0x01/97 | commutative-swap; operands reversed in tuple |
| 0x454 | vpshab | 3/1 | VEX | 0x01/98 | commutative-swap; operands reversed in tuple |
| 0x455 | vpshaw | 3/1 | VEX | 0x01/99 | commutative-swap; operands reversed in tuple |
| 0x456 | vpshad | 3/1 | VEX | 0x01/9a | commutative-swap; operands reversed in tuple |
| 0x457 | vpshaq | 3/1 | VEX | 0x01/9b | commutative-swap; operands reversed in tuple |
| 0x458 | vfrczps | 2/1 | VEX | 0x01/80 | operands reversed in tuple |
| 0x459 | vfrczpd | 2/1 | VEX | 0x01/81 | operands reversed in tuple |
| 0x45a | vfrczss | 2/1 | VEX | 0x01/82 |  |
| 0x45b | vfrczsd | 2/1 | VEX | 0x01/83 |  |
| 0x45c | vphaddbw | 2/1 | VEX | 0x01/c1 | operands reversed in tuple |
| 0x45d | vphaddbd | 2/1 | VEX | 0x01/c2 | operands reversed in tuple |
| 0x45e | vphaddbq | 2/1 | VEX | 0x01/c3 | operands reversed in tuple |
| 0x45f | vphaddwd | 2/1 | VEX | 0x01/c6 | operands reversed in tuple |
| 0x460 | vphaddwq | 2/1 | VEX | 0x01/c7 | operands reversed in tuple |
| 0x461 | vphadddq | 2/1 | VEX | 0x01/cb | operands reversed in tuple |
| 0x462 | vphaddubw | 2/1 | VEX | 0x01/d1 | operands reversed in tuple |
| 0x463 | vphaddubd | 2/1 | VEX | 0x01/d2 | operands reversed in tuple |
| 0x464 | vphaddubq | 2/1 | VEX | 0x01/d3 | operands reversed in tuple |
| 0x465 | vphadduwd | 2/1 | VEX | 0x01/d6 | operands reversed in tuple |
| 0x466 | vphadduwq | 2/1 | VEX | 0x01/d7 | operands reversed in tuple |
| 0x467 | vphaddudq | 2/1 | VEX | 0x01/db | operands reversed in tuple |
| 0x468 | vphsubbw | 2/1 | VEX | 0x01/e1 | operands reversed in tuple |
| 0x469 | vphsubwd | 2/1 | VEX | 0x01/e2 | operands reversed in tuple |
| 0x46a | vphsubdq | 2/1 | VEX | 0x01/e3 | operands reversed in tuple |
| 0x46b | llwpcb | 1/0 | VEX | 0x01/12 |  |
| 0x46c | slwpcb | 1/1 | VEX | 0x01/12 | operands reversed in tuple |
| 0x46d | lwpval | 3/0 | VEX | 0x0d/12->modrm+imm32 |  |
| 0x46e | lwpins | 3/1 | VEX | 0x0d/12->modrm+imm32 |  |
| 0x46f | rdfsbase | 1/1 | F3 0F | 0x01/ae | operands reversed in tuple |
| 0x470 | rdgsbase | 1/1 | F3 0F | 0x01/ae | operands reversed in tuple |
| 0x471 | rdrand | 1/1 | 0F | 0x01/c7 | operands reversed in tuple |
| 0x472 | wrfsbase | 1/0 | F3 0F | 0x01/ae |  |
| 0x473 | wrgsbase | 1/0 | F3 0F | 0x01/ae |  |
| 0x474 | vcvtph2ps | 2/1 | VEX 66 0F | 0x01/13 | operands reversed in tuple |
| 0x475 | vcvtps2ph | 3/1 | VEX 66 0F | 0x0d/1d->form 0x19 -> S | operands reversed in tuple |
| 0x476 | bextr | 3/1 | VEX | 0x01/f7 | operands reversed in tuple |
| 0x477 | andn | 3/1 | VEX | 0x01/f2 | operands reversed in tuple |
| 0x478 | tzcnt | 2/1 | F3 0F | 0x01/bc | operands reversed in tuple |
| 0x479 | blsr | 2/1 | VEX | 0x01/f3 | operands reversed in tuple |
| 0x47a | blsmsk | 2/1 | VEX | 0x01/f3 | operands reversed in tuple |
| 0x47b | blsi | 2/1 | VEX | 0x01/f3 | operands reversed in tuple |
| 0x47c | bextr | 3/1 | VEX | 0x01/10 | operands reversed in tuple |
| 0x47d | blcfill | 2/1 | VEX | 0x01/01 | operands reversed in tuple |
| 0x47e | blsfill | 2/1 | VEX | 0x01/01 | operands reversed in tuple |
| 0x47f | blcs | 2/1 | VEX | 0x01/01 | operands reversed in tuple |
| 0x480 | tzmsk | 2/1 | VEX | 0x01/01 | operands reversed in tuple |
| 0x481 | blcic | 2/1 | VEX | 0x01/01 | operands reversed in tuple |
| 0x482 | blsic | 2/1 | VEX | 0x01/01 | operands reversed in tuple |
| 0x483 | t1mskc | 2/1 | VEX | 0x01/01 | operands reversed in tuple |
| 0x484 | blcmsk | 2/1 | VEX | 0x01/02 | operands reversed in tuple |
| 0x485 | blci | 2/1 | VEX | 0x01/02 | operands reversed in tuple |
| 0x486 | vfmadd132pd | 3/1 | VEX 66 0F | 0x01/98 | VEX.L=1(256) |
| 0x487 | vfmadd213pd | 3/1 | VEX 66 0F | 0x01/a8 | VEX.L=1(256) |
| 0x488 | vfmadd231pd | 3/1 | VEX 66 0F | 0x01/b8 | VEX.L=1(256) |
| 0x489 | vfmaddsub132pd | 3/1 | VEX 66 0F | 0x01/96 | VEX.L=1(256) |
| 0x48a | vfmaddsub213pd | 3/1 | VEX 66 0F | 0x01/a6 | VEX.L=1(256) |
| 0x48b | vfmaddsub231pd | 3/1 | VEX 66 0F | 0x01/b6 | VEX.L=1(256) |
| 0x48c | vfmsub132pd | 3/1 | VEX 66 0F | 0x01/9a | VEX.L=1(256) |
| 0x48d | vfmsub213pd | 3/1 | VEX 66 0F | 0x01/aa | VEX.L=1(256) |
| 0x48e | vfmsub231pd | 3/1 | VEX 66 0F | 0x01/ba | VEX.L=1(256) |
| 0x48f | vfmsubadd132pd | 3/1 | VEX 66 0F | 0x01/97 | VEX.L=1(256) |
| 0x490 | vfmsubadd213pd | 3/1 | VEX 66 0F | 0x01/a7 | VEX.L=1(256) |
| 0x491 | vfmsubadd231pd | 3/1 | VEX 66 0F | 0x01/b7 | VEX.L=1(256) |
| 0x492 | vfnmadd132pd | 3/1 | VEX 66 0F | 0x01/9c | VEX.L=1(256) |
| 0x493 | vfnmadd213pd | 3/1 | VEX 66 0F | 0x01/ac | VEX.L=1(256) |
| 0x494 | vfnmadd231pd | 3/1 | VEX 66 0F | 0x01/bc | VEX.L=1(256) |
| 0x495 | vfnmsub132pd | 3/1 | VEX 66 0F | 0x01/9e | VEX.L=1(256) |
| 0x496 | vfnmsub213pd | 3/1 | VEX 66 0F | 0x01/ae | VEX.L=1(256) |
| 0x497 | vfnmsub231pd | 3/1 | VEX 66 0F | 0x01/be | VEX.L=1(256) |
| 0x498 | vfmadd132ps | 3/1 | VEX 66 0F | 0x01/98 |  |
| 0x499 | vfmadd213ps | 3/1 | VEX 66 0F | 0x01/a8 |  |
| 0x49a | vfmadd231ps | 3/1 | VEX 66 0F | 0x01/b8 |  |
| 0x49b | vfmaddsub132ps | 3/1 | VEX 66 0F | 0x01/96 |  |
| 0x49c | vfmaddsub213ps | 3/1 | VEX 66 0F | 0x01/a6 |  |
| 0x49d | vfmaddsub231ps | 3/1 | VEX 66 0F | 0x01/b6 |  |
| 0x49e | vfmsub132ps | 3/1 | VEX 66 0F | 0x01/9a |  |
| 0x49f | vfmsub213ps | 3/1 | VEX 66 0F | 0x01/aa |  |
| 0x4a0 | vfmsub231ps | 3/1 | VEX 66 0F | 0x01/ba |  |
| 0x4a1 | vfmsubadd132ps | 3/1 | VEX 66 0F | 0x01/97 |  |
| 0x4a2 | vfmsubadd213ps | 3/1 | VEX 66 0F | 0x01/a7 |  |
| 0x4a3 | vfmsubadd231ps | 3/1 | VEX 66 0F | 0x01/b7 |  |
| 0x4a4 | vfnmadd132ps | 3/1 | VEX 66 0F | 0x01/9c |  |
| 0x4a5 | vfnmadd213ps | 3/1 | VEX 66 0F | 0x01/ac |  |
| 0x4a6 | vfnmadd231ps | 3/1 | VEX 66 0F | 0x01/bc |  |
| 0x4a7 | vfnmsub132ps | 3/1 | VEX 66 0F | 0x01/9e |  |
| 0x4a8 | vfnmsub213ps | 3/1 | VEX 66 0F | 0x01/ae |  |
| 0x4a9 | vfnmsub231ps | 3/1 | VEX 66 0F | 0x01/be |  |
| 0x4aa | vfmadd132sd | 3/1 | VEX 66 0F | 0x01/99 | VEX.L=1(256) |
| 0x4ab | vfmadd213sd | 3/1 | VEX 66 0F | 0x01/a9 | VEX.L=1(256) |
| 0x4ac | vfmadd231sd | 3/1 | VEX 66 0F | 0x01/b9 | VEX.L=1(256) |
| 0x4ad | vfmsub132sd | 3/1 | VEX 66 0F | 0x01/9b | VEX.L=1(256) |
| 0x4ae | vfmsub213sd | 3/1 | VEX 66 0F | 0x01/ab | VEX.L=1(256) |
| 0x4af | vfmsub231sd | 3/1 | VEX 66 0F | 0x01/bb | VEX.L=1(256) |
| 0x4b0 | vfnmadd132sd | 3/1 | VEX 66 0F | 0x01/9d | VEX.L=1(256) |
| 0x4b1 | vfnmadd213sd | 3/1 | VEX 66 0F | 0x01/ad | VEX.L=1(256) |
| 0x4b2 | vfnmadd231sd | 3/1 | VEX 66 0F | 0x01/bd | VEX.L=1(256) |
| 0x4b3 | vfnmsub132sd | 3/1 | VEX 66 0F | 0x01/9f | VEX.L=1(256) |
| 0x4b4 | vfnmsub213sd | 3/1 | VEX 66 0F | 0x01/af | VEX.L=1(256) |
| 0x4b5 | vfnmsub231sd | 3/1 | VEX 66 0F | 0x01/bf | VEX.L=1(256) |
| 0x4b6 | vfmadd132ss | 3/1 | VEX 66 0F | 0x01/99 |  |
| 0x4b7 | vfmadd213ss | 3/1 | VEX 66 0F | 0x01/a9 |  |
| 0x4b8 | vfmadd231ss | 3/1 | VEX 66 0F | 0x01/b9 |  |
| 0x4b9 | vfmsub132ss | 3/1 | VEX 66 0F | 0x01/9b |  |
| 0x4ba | vfmsub213ss | 3/1 | VEX 66 0F | 0x01/ab |  |
| 0x4bb | vfmsub231ss | 3/1 | VEX 66 0F | 0x01/bb |  |
| 0x4bc | vfnmadd132ss | 3/1 | VEX 66 0F | 0x01/9d |  |
| 0x4bd | vfnmadd213ss | 3/1 | VEX 66 0F | 0x01/ad |  |
| 0x4be | vfnmadd231ss | 3/1 | VEX 66 0F | 0x01/bd |  |
| 0x4bf | vfnmsub132ss | 3/1 | VEX 66 0F | 0x01/9f |  |
| 0x4c0 | vfnmsub213ss | 3/1 | VEX 66 0F | 0x01/af |  |
| 0x4c1 | vfnmsub231ss | 3/1 | VEX 66 0F | 0x01/bf |  |
| 0x4c2 | vextracti128 | 3/1 | VEX 66 0F | 0x01/39 | operands reversed in tuple |
| 0x4c3 | vinserti128 | 4/1 | VEX 66 0F | 0x01/38 | operands reversed in tuple |
| 0x4c4 | vpblendd | 4/1 | VEX 66 0F | 0x01/02 | operands reversed in tuple |
| 0x4c5 | vpbroadcastb | 2/1 | VEX 66 0F | 0x01/78 | operands reversed in tuple |
| 0x4c6 | vpbroadcastw | 2/1 | VEX 66 0F | 0x01/79 | operands reversed in tuple |
| 0x4c7 | vpbroadcastd | 2/1 | VEX 66 0F | 0x01/58 | operands reversed in tuple |
| 0x4c8 | vpbroadcastq | 2/1 | VEX 66 0F | 0x01/59 | operands reversed in tuple |
| 0x4c9 | vbroadcasti128 | 2/1 | VEX 66 0F | 0x01/5a | operands reversed in tuple |
| 0x4ca | vpermd | 3/1 | VEX 66 0F | 0x01/36 | operands reversed in tuple |
| 0x4cb | vpermq | 3/1 | VEX 66 0F | 0x01/00 | VEX.L=1(256); operands reversed in tuple |
| 0x4cc | vpermpd | 3/1 | VEX 66 0F | 0x01/01 | VEX.L=1(256); operands reversed in tuple |
| 0x4cd | vpermps | 3/1 | VEX 66 0F | 0x01/16 | operands reversed in tuple |
| 0x4ce | vperm2i128 | 4/1 | VEX 66 0F | 0x01/46 | operands reversed in tuple |
| 0x4cf | vpmaskmovd | 3/1 | VEX 66 0F | 0x01/8c | operands reversed in tuple |
| 0x4d0 | vpmaskmovq | 3/1 | VEX 66 0F | 0x01/8c | VEX.L=1(256); operands reversed in tuple |
| 0x4d1 | vpmaskmovd | 3/1 | VEX 66 0F | 0x01/8e | operands reversed in tuple |
| 0x4d2 | vpmaskmovq | 3/1 | VEX 66 0F | 0x01/8e | VEX.L=1(256); operands reversed in tuple |
| 0x4d3 | vpsllvd | 3/1 | VEX 66 0F | 0x01/47 | operands reversed in tuple |
| 0x4d4 | vpsllvq | 3/1 | VEX 66 0F | 0x01/47 | VEX.L=1(256); operands reversed in tuple |
| 0x4d5 | vpsravd | 3/1 | VEX 66 0F | 0x01/46 | operands reversed in tuple |
| 0x4d6 | vpsrlvd | 3/1 | VEX 66 0F | 0x01/45 | operands reversed in tuple |
| 0x4d7 | vpsrlvq | 3/1 | VEX 66 0F | 0x01/45 | VEX.L=1(256); operands reversed in tuple |
| 0x4d8 | vgatherdpd | 3/2 | VEX 66 0F | 0x01/92 | VEX.L=1(256) |
| 0x4d9 | vgatherdps | 3/2 | VEX 66 0F | 0x01/92 |  |
| 0x4da | vgatherqpd | 3/2 | VEX 66 0F | 0x01/93 | VEX.L=1(256) |
| 0x4db | vgatherqps | 3/2 | VEX 66 0F | 0x01/93 |  |
| 0x4dc | vpgatherdd | 3/2 | VEX 66 0F | 0x01/90 |  |
| 0x4dd | vpgatherdq | 3/2 | VEX 66 0F | 0x01/90 | VEX.L=1(256) |
| 0x4de | vpgatherqd | 3/2 | VEX 66 0F | 0x01/91 |  |
| 0x4df | vpgatherqq | 3/2 | VEX 66 0F | 0x01/91 | VEX.L=1(256) |
| 0x4e0 | bzhi | 3/1 | VEX | 0x01/f5 | operands reversed in tuple |
| 0x4e1 | mulx | 3/2 | VEX F2 0F | 0x01/f6 | operands reversed in tuple |
| 0x4e2 | pdep | 3/1 | VEX F2 0F | 0x01/f5 | operands reversed in tuple |
| 0x4e3 | pext | 3/1 | VEX F3 0F | 0x01/f5 | operands reversed in tuple |
| 0x4e4 | rorx | 3/1 | VEX F2 0F | 0x01/f0 | operands reversed in tuple |
| 0x4e5 | sarx | 3/1 | VEX F3 0F | 0x01/f7 | operands reversed in tuple |
| 0x4e6 | shlx | 3/1 | VEX 66 0F | 0x01/f7 | operands reversed in tuple |
| 0x4e7 | shrx | 3/1 | VEX F2 0F | 0x01/f7 | operands reversed in tuple |
| 0x4e8 | invpcid | 2/-1 | 66 0F | 0x01/38 | 2nd opcode byte 0x82 |
| 0x4e9 | xacquire lock add | 2/1 | xacquire/xrelease(F2/F3) F0 | 0x14+WS/04 ; 0x02+WS/80 ; 0x01+WD/00 |  |
| 0x4ea | xacquire lock cmpxchg | 2/2 | xacquire/xrelease(F2/F3) F0 0F | 0x0d/b0->form 0x1d -> S |  |
| 0x4eb | xacquire lock xadd | 2/2 | xacquire/xrelease(F2/F3) F0 0F | 0x0d/c0->form 0x1d -> S |  |
| 0x4ec | xrelease lock add | 2/1 | xacquire/xrelease(F2/F3) F0 | 0x14+WS/04 ; 0x02+WS/80 ; 0x01+WD/00 |  |
| 0x4ed | xrelease lock cmpxchg | 2/2 | xacquire/xrelease(F2/F3) F0 0F | 0x0d/b0->jt102d8ea8 |  |
| 0x4ee | xrelease lock xadd | 2/2 | xacquire/xrelease(F2/F3) F0 0F | 0x0d/c0->jt102d8ea8 |  |
| 0x4ef | xrelease mov | 2/1 | xacquire/xrelease(F2/F3) | 0x03+W/a0 ; 0x02+W/c6 ; 0x01+WD/88 | operands reversed in tuple |
| 0x4f0 | xbegin $+6 | 0/1 |  | 0x0d/c7->jt102d8ea8 | 2nd opcode byte 0xf8 |
| 0x4f1 | xbegin | 1/1 |  | 0x0d/c7->jt102d8ea8 | 2nd opcode byte 0xf8 |
| 0x4f2 | xabort | 1/1 |  | 0x0d/c6->jt102d8ea8 | 2nd opcode byte 0xf8 |
| 0x4f3 | xend | 0/1 | 0F | 0x0d/01->jt102d8ea8 | 2nd opcode byte 0xd5 |
| 0x4f4 | xtest | 0/1 | 0F | 0x0d/01->jt102d8ea8 | 2nd opcode byte 0xd6 |
