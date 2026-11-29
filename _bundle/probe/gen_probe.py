#!/usr/bin/env python3
"""Generate dali UEFI probe Image (arm64 Linux Image header + raw machine code).

No aarch64 assembler on this host, so instructions are encoded directly here.
Run `selftest` first: it rebuilds the known-good v1 payload and compares it
byte-for-byte, which validates every encoder before a new image is trusted.

Usage:
  python gen_probe.py selftest <probe.bin>   # rebuild v1, compare with reference
  python gen_probe.py v2 <out>               # paint version (fb 0xFC990000)
  python gen_probe.py v3 <out>               # timing-channel version (per EL dwell)
"""
import struct
import sys

IMG_SIZE = 0x100000          # 1 MiB, same shape LK already accepted


# ---------- A64 encoders ----------
def movz(rd, imm16, hw=0):
    return 0xD2800000 | (hw << 21) | (imm16 << 5) | rd


def movk(rd, imm16, hw=0):
    return 0xF2800000 | (hw << 21) | (imm16 << 5) | rd


def cmp_imm(rn, imm12):
    return 0xF1000000 | (imm12 << 10) | (rn << 5) | 0x1F


def subs_imm(rd, rn, imm12):
    return 0xF1000000 | (imm12 << 10) | (rn << 5) | rd


def b_eq(insn_pc, target_pc):
    return 0x54000000 | (((target_pc - insn_pc) >> 2 & 0x7FFFF) << 5) | 0b0000


def b_cc(insn_pc, target_pc):
    return 0x54000000 | (((target_pc - insn_pc) >> 2 & 0x7FFFF) << 5) | 0b0011


def b_ne(insn_pc, target_pc):
    return 0x54000000 | (((target_pc - insn_pc) >> 2 & 0x7FFFF) << 5) | 0b0001


def b(insn_pc, target_pc):
    return 0x14000000 | ((target_pc - insn_pc) >> 2 & 0x3FFFFFF)


MRS_CURRENTEL = 0xD5384249   # mrs x9, CurrentEL
LSR_X9_2      = 0xD342FD29   # lsr x9, x9, #2
ADD_X3_X1_X3  = 0x8B030023   # add x3, x1, x3
STR_W10_POST  = 0xB800442A   # str w10, [x1], #4
CMP_X1_X3     = 0xEB03003F   # cmp x1, x3
SUBS_X4_1     = 0xF1000484   # subs x4, x4, #1
SMC_0         = 0xD4000003   # smc #0
WFI           = 0xD503207F   # wfi


def _image(code, image_size):
    img = bytearray(image_size)
    img[0:4] = struct.pack('<I', b(0, 0x40))     # code0: b primary
    img[8:16] = struct.pack('<Q', 0)             # text_offset = 0
    img[16:24] = struct.pack('<Q', image_size)   # image_size
    img[24:32] = struct.pack('<Q', 0x0A)         # flags: LE, 4K pages
    img[0x38:0x3C] = b'ARM\x64'
    img[0x40:0x40 + len(code)] = code
    return bytes(img)


def build(fb_base=0xFC990000, fb_len=8 << 20, spin=0x40000000, image_size=IMG_SIZE):
    """Paint version: CurrentEL -> pick colour -> fill fb -> delay -> PSCI reset."""
    code = bytearray()

    def cb(w):
        code.extend(struct.pack('<I', w))

    cb(MRS_CURRENTEL)                 # 0x40
    cb(LSR_X9_2)                      # 0x44
    cb(movz(10, 0xFF00, 1))           # 0x48 red   = EL1
    cb(cmp_imm(9, 1))                 # 0x4c
    cb(b_eq(0x50, 0x64))              # 0x50 -> paint
    cb(movz(10, 0xFF00, 0))           # 0x54 green = EL2
    cb(cmp_imm(9, 2))                 # 0x58
    cb(b_eq(0x5C, 0x64))              # 0x5c -> paint
    cb(movz(10, 0x00FF, 0))           # 0x60 blue  = EL3
    cb(movz(1, fb_base >> 16, 1))     # 0x64 paint: fb base in x1
    cb(movz(3, fb_len >> 16, 1))      # 0x68 length
    cb(ADD_X3_X1_X3)                  # 0x6c
    cb(STR_W10_POST)                  # 0x70
    cb(CMP_X1_X3)                     # 0x74
    cb(b_cc(0x78, 0x70))              # 0x78
    cb(movz(4, spin >> 16, 1))        # 0x7c
    cb(movk(4, 0x0000, 0))            # 0x80 no-op, keeps v1 instruction count
    cb(SUBS_X4_1)                     # 0x84
    cb(b_ne(0x88, 0x84))              # 0x88
    cb(movz(0, 0x8400, 1))            # 0x8c PSCI SYSTEM_RESET
    cb(movk(0, 0x0009, 0))            # 0x90
    cb(SMC_0)                         # 0x94
    cb(WFI)                           # 0x98
    cb(b(0x9C, 0x98))                 # 0x9c
    return _image(bytes(code), image_size)


def build_v3(el1=30, el2=75, el3=150):
    """Timing channel: no painting; dwell per CurrentEL, then PSCI reset.

    Inner loop x4 = 0x10000000 decrements (~1 s), outer x5 repeats it.
    Expected time to fastboot ~= 3 * (dwell + LK overhead ~45 s).
    """
    code = bytearray()

    def cb(w):
        code.extend(struct.pack('<I', w))

    cb(MRS_CURRENTEL)                 # 0x40
    cb(LSR_X9_2)                      # 0x44
    cb(cmp_imm(9, 1))                 # 0x48
    cb(b_eq(0x4C, 0x60))              # 0x4c -> EL1
    cb(cmp_imm(9, 2))                 # 0x50
    cb(b_eq(0x54, 0x68))              # 0x54 -> EL2
    cb(movz(5, el3))                  # 0x58 EL3
    cb(b(0x5C, 0x6C))                 # 0x5c -> spin
    cb(movz(5, el1))                  # 0x60 EL1
    cb(b(0x64, 0x6C))                 # 0x64 -> spin
    cb(movz(5, el2))                  # 0x68 EL2
    cb(movz(4, 0x1000, 1))            # 0x6c spin: x4 = 0x10000000
    cb(subs_imm(4, 4, 1))             # 0x70
    cb(b_ne(0x74, 0x70))              # 0x74
    cb(subs_imm(5, 5, 1))             # 0x78
    cb(b_ne(0x7C, 0x6C))              # 0x7c
    cb(movz(0, 0x8400, 1))            # 0x80
    cb(movk(0, 0x0009, 0))            # 0x84
    cb(SMC_0)                         # 0x88
    cb(WFI)                           # 0x8c
    cb(b(0x90, 0x8C))                 # 0x90
    return _image(bytes(code), IMG_SIZE)


MRS_CNTPCT = 0xD53BE040   # mrs xN, CNTPCT_EL0  (| N)
ADD_X6_X6_X5 = 0x8B051806  # add x6, x6, x5
CMP_X7_X6 = 0xEB061C1F     # cmp x7, x6  (subs xzr, Xn=7, Xm=6)


def _decode_mov64(words, rd):
    """把 _mov64 生成的 4 条指令解回 64 位常数，用于自检。"""
    val = 0
    for w in words:
        hw = (w >> 21) & 0x3
        imm = (w >> 5) & 0xFFFF
        assert (w & 0x1F) == rd, 'encoding writes wrong register'
        val |= imm << (16 * hw)
    return val


def _mov64(rd, val):
    """把 64 位常数装进寄存器，固定 4 条指令（movz + 3 movk）。"""
    out = [movz(rd, val & 0xFFFF, 0)]
    for hw in (1, 2, 3):
        out.append(movk(rd, (val >> (16 * hw)) & 0xFFFF, hw))
    return out


def build_v4(frq=13_000_000, secs=(90, 150, 210)):
    """精确计时通道：用 CNTPCT_EL0 驻留固定秒数，按 CurrentEL 区分。

    设备 arch timer 实测 13 MHz，所以 K = frq * secs 可直接算好装进寄存器。
    """
    k1, k2, k3 = (frq * s for s in secs)
    assert _decode_mov64(_mov64(3, k1), 3) == k1
    assert _decode_mov64(_mov64(3, k2), 3) == k2
    assert _decode_mov64(_mov64(3, k3), 3) == k3
    words = {}
    p = 0x40
    words[p] = MRS_CURRENTEL; p += 4
    words[p] = LSR_X9_2; p += 4
    words[p] = cmp_imm(9, 1); p += 4
    words[p] = b_eq(0x4C, 0x5C); p += 4
    words[p] = cmp_imm(9, 2); p += 4
    words[p] = b_eq(0x54, 0x70); p += 4
    words[p] = b(0x58, 0x84); p += 4
    # EL1 块
    for w in _mov64(5, k1):
        words[p] = w; p += 4
    words[p] = b(0x6C, 0x94); p += 4
    # EL2 块
    for w in _mov64(5, k2):
        words[p] = w; p += 4
    words[p] = b(0x80, 0x94); p += 4
    # EL3 块
    for w in _mov64(5, k3):
        words[p] = w; p += 4
    # 截止时间循环
    words[p] = MRS_CNTPCT | 6; p += 4
    words[p] = ADD_X6_X6_X5; p += 4
    words[p] = MRS_CNTPCT | 7; p += 4
    words[p] = CMP_X7_X6; p += 4
    words[p] = b_cc(0xA4, 0x9C); p += 4
    words[p] = movz(0, 0x8400, 1); p += 4
    words[p] = movk(0, 0x0009, 0); p += 4
    words[p] = SMC_0; p += 4
    words[p] = WFI; p += 4
    words[p] = b(0xB8, 0xB4); p += 4

    code = bytearray()
    for addr in range(0x40, p, 4):
        code += struct.pack('<I', words[addr])
    return _image(bytes(code), IMG_SIZE)


def build_v6(wdt_base=0x10007000, wdt_off=0x08, key=0x1971):
    """看门狗验证：向 TOPRGU WDT_RESTART 写 key，然后死循环。

    若设备在 2 分钟内不再复位 => 载荷确实在执行，且 30 s 周期就是 WDT。
    """
    code = bytearray()

    def cb(w):
        code.extend(struct.pack('<I', w))

    addr = wdt_base + wdt_off
    lo = addr & 0xFFFF
    hi = (addr >> 16) & 0xFFFF
    cb(movz(1, hi, 1))                # 0x40 x1 = 高 16 位
    cb(movk(1, lo, 0))                # 0x44 x1 = wdt 寄存器地址
    cb(movz(2, key, 0))               # 0x48 x2 = 0x1971
    cb(0xB9000022)                    # 0x4c str w2, [x1]  (喂狗)
    cb(movz(3, 0x0800, 1))            # 0x50 延时 ~1-3 s
    cb(subs_imm(3, 3, 1))             # 0x54
    cb(b_ne(0x58, 0x54))              # 0x58
    cb(b(0x5C, 0x4C))                 # 0x5c 永不返回
    return _image(bytes(code), IMG_SIZE)


def adr(insn_pc, target_pc, rd):
    imm = target_pc - insn_pc
    assert -0x100000 <= imm < 0x100000, 'adr out of range'
    return 0x10000000 | ((imm & 0x3) << 29) | (((imm >> 2) & 0x7FFFF) << 5) | rd


def ldrb_post(rt, rn, imm9=1):
    return 0x38400000 | ((imm9 & 0x1FF) << 12) | (rn << 5) | rt


def strb_post(rt, rn, imm9=1):
    return 0x38000000 | ((imm9 & 0x1FF) << 12) | (rn << 5) | rt


def str_w_imm(rt, rn, off):
    assert off % 4 == 0
    return 0xB9000000 | ((off // 4) << 10) | (rn << 5) | rt


def build_v7(frq=None, secs=None):
    """pstore 输出通道：按 CurrentEL 选一条文本，写进 ramoops console 后复位。

    ramoops: 0xaec00000, ecc=0, console_size=0x200000
    persistent_ram_buffer: u32 sig(0x43415d53) / u32 start / u32 size / data
    """
    STR_OFF = (0x800, 0x820, 0x840)
    LEN = 24
    texts = []
    for el in (1, 2, 3):
        t = ('DALI-PROBE EL=%d' % el).encode().ljust(LEN - 1, b' ') + b'\n'
        assert len(t) == LEN
        texts.append(t)

    code = {}

    def at(addr, w):
        code[addr] = w

    at(0x40, MRS_CURRENTEL)
    at(0x44, LSR_X9_2)
    at(0x48, cmp_imm(9, 1))
    at(0x4C, b_eq(0x4C, 0x5C))
    at(0x50, cmp_imm(9, 2))
    at(0x54, b_eq(0x54, 0x64))
    at(0x58, b(0x58, 0x6C))
    at(0x5C, adr(0x5C, STR_OFF[0], 10))
    at(0x60, b(0x60, 0x74))
    at(0x64, adr(0x64, STR_OFF[1], 10))
    at(0x68, b(0x68, 0x74))
    at(0x6C, adr(0x6C, STR_OFF[2], 10))
    at(0x70, b(0x70, 0x74))
    # x5 = ramoops 基址
    at(0x74, movz(5, 0xAEC0, 1))
    # sig = 0x43415d53
    at(0x78, movz(2, 0x4341, 1))
    at(0x7C, movk(2, 0x5D53, 0))
    at(0x80, str_w_imm(2, 5, 0))        # sig
    at(0x84, str_w_imm(31, 5, 4))       # start = 0
    at(0x88, 0x910030A1)                # add x1, x5, #12
    at(0x8C, movz(3, LEN, 0))
    at(0x90, ldrb_post(4, 10))
    at(0x94, strb_post(4, 1))
    at(0x98, subs_imm(3, 3, 1))
    at(0x9C, b_ne(0x9C, 0x90))
    at(0xA0, movz(3, LEN, 0))
    at(0xA4, str_w_imm(3, 5, 8))        # size，最后写
    at(0xA8, movz(0, 0x8400, 1))
    at(0xAC, movk(0, 0x0009, 0))
    at(0xB0, SMC_0)
    at(0xB4, WFI)
    at(0xB8, b(0xB8, 0xB4))

    img = bytearray(_image(b''.join(struct.pack('<I', code[a])
                                    for a in range(0x40, 0xBC, 4)), IMG_SIZE))
    for off, t in zip(STR_OFF, texts):
        img[off:off + LEN] = t
    return bytes(img)


def build_v8():
    """pstore 输出通道 v2：同时命中三个可能的 zone 起点，sig 用 0x43474244("DBGC")。"""
    STR_OFF = (0x800, 0x820, 0x840)
    LEN = 24
    texts = []
    for el in (1, 2, 3):
        t = ('DALI-PROBE EL=%d' % el).encode().ljust(LEN - 1, b' ') + b'\n'
        texts.append(t)

    bases = (0xAEC00000, 0xAED00000, 0xAEE00000)
    code = {}

    def at(a, w):
        code[a] = w

    at(0x40, MRS_CURRENTEL)
    at(0x44, LSR_X9_2)
    at(0x48, cmp_imm(9, 1))
    at(0x4C, b_eq(0x4C, 0x5C))
    at(0x50, cmp_imm(9, 2))
    at(0x54, b_eq(0x54, 0x64))
    at(0x58, b(0x58, 0x6C))
    at(0x5C, adr(0x5C, STR_OFF[0], 10))
    at(0x60, b(0x60, 0x74))
    at(0x64, adr(0x64, STR_OFF[1], 10))
    at(0x68, b(0x68, 0x74))
    at(0x6C, adr(0x6C, STR_OFF[2], 10))
    at(0x70, b(0x70, 0x74))

    blk = 0x74
    for base in bases:
        p = blk
        at(p + 0x00, movz(5, (base >> 16) & 0xFFFF, 1))
        at(p + 0x04, movk(5, base & 0xFFFF, 0))
        at(p + 0x08, movz(2, 0x4347, 1))
        at(p + 0x0C, movk(2, 0x4244, 0))
        at(p + 0x10, str_w_imm(2, 5, 0))
        at(p + 0x14, str_w_imm(31, 5, 4))
        at(p + 0x18, 0x910030A1)          # add x1, x5, #12
        at(p + 0x1C, movz(3, LEN, 0))
        at(p + 0x20, ldrb_post(4, 10))
        at(p + 0x24, strb_post(4, 1))
        at(p + 0x28, subs_imm(3, 3, 1))
        at(p + 0x2C, b_ne(p + 0x2C, p + 0x20))
        at(p + 0x30, str_w_imm(3, 5, 8))
        blk += 0x34

    at(blk + 0x00, movz(0, 0x8400, 1))
    at(blk + 0x04, movk(0, 0x0009, 0))
    at(blk + 0x08, SMC_0)
    at(blk + 0x0C, WFI)
    at(blk + 0x10, b(blk + 0x10, blk + 0x0C))

    addrs = sorted(code)
    assert addrs == list(range(0x40, addrs[-1] + 4, 4)), 'code hole'
    body = b''.join(struct.pack('<I', code[a]) for a in addrs)
    img = bytearray(_image(body, IMG_SIZE))
    for off, t in zip(STR_OFF, texts):
        img[off:off + LEN] = t
    return bytes(img)


def build_v9(kick_rounds=30, wdt=0x1C010008):
    """pstore 输出 + 看门狗喂狗验证（两个判据独立）。

    - 先按 v8 方式把 CurrentEL 写进 ramoops（三个候选 zone 起点）
    - 再循环 kick_rounds 次：写 0x1971 到 WDT_RESTART，延时，最后 PSCI 复位
    - 喂狗成功 => 周期从 ~31 s 拉长到 ~90 s 以上；失败 => 仍是 31 s
    """
    STR_OFF = (0x800, 0x820, 0x840)
    LEN = 24
    texts = []
    for el in (1, 2, 3):
        texts.append(('DALI-PROBE EL=%d' % el).encode().ljust(LEN - 1, b' ') + b'\n')

    bases = (0xAEC00000, 0xAED00000, 0xAEE00000)
    code = {}

    def at(a, w):
        code[a] = w

    at(0x40, MRS_CURRENTEL)
    at(0x44, LSR_X9_2)
    at(0x48, cmp_imm(9, 1))
    at(0x4C, b_eq(0x4C, 0x5C))
    at(0x50, cmp_imm(9, 2))
    at(0x54, b_eq(0x54, 0x64))
    at(0x58, b(0x58, 0x6C))
    at(0x5C, adr(0x5C, STR_OFF[0], 10))
    at(0x60, b(0x60, 0x74))
    at(0x64, adr(0x64, STR_OFF[1], 10))
    at(0x68, b(0x68, 0x74))
    at(0x6C, adr(0x6C, STR_OFF[2], 10))
    at(0x70, b(0x70, 0x74))

    blk = 0x74
    for base in bases:
        p = blk
        at(p + 0x00, movz(5, (base >> 16) & 0xFFFF, 1))
        at(p + 0x04, movk(5, base & 0xFFFF, 0))
        at(p + 0x08, movz(2, 0x4347, 1))
        at(p + 0x0C, movk(2, 0x4244, 0))
        at(p + 0x10, str_w_imm(2, 5, 0))
        at(p + 0x14, str_w_imm(31, 5, 4))
        at(p + 0x18, 0x910030A1)              # add x1, x5, #12
        at(p + 0x1C, movz(3, LEN, 0))
        at(p + 0x20, ldrb_post(4, 10))
        at(p + 0x24, strb_post(4, 1))
        at(p + 0x28, subs_imm(3, 3, 1))
        at(p + 0x2C, b_ne(p + 0x2C, p + 0x20))
        at(p + 0x30, str_w_imm(3, 5, 8))
        blk += 0x34

    # ---- 喂狗循环 ----
    at(blk + 0x00, movz(6, kick_rounds, 0))
    at(blk + 0x04, movz(7, (wdt >> 16) & 0xFFFF, 1))
    at(blk + 0x08, movk(7, wdt & 0xFFFF, 0))
    at(blk + 0x0C, movz(8, 0x1971, 0))
    at(blk + 0x10, str_w_imm(8, 7, 0))        # *(u32*)0x1C010008 = 0x1971
    at(blk + 0x14, movz(9, 0x1000, 1))        # 延时
    at(blk + 0x18, subs_imm(9, 9, 1))
    at(blk + 0x1C, b_ne(blk + 0x1C, blk + 0x18))
    at(blk + 0x20, subs_imm(6, 6, 1))
    at(blk + 0x24, b_ne(blk + 0x24, blk + 0x10))
    at(blk + 0x28, movz(0, 0x8400, 1))
    at(blk + 0x2C, movk(0, 0x0009, 0))
    at(blk + 0x30, SMC_0)
    at(blk + 0x34, WFI)
    at(blk + 0x38, b(blk + 0x38, blk + 0x34))

    addrs = sorted(code)
    assert addrs == list(range(0x40, addrs[-1] + 4, 4)), 'code hole at %s' % addrs
    body = b''.join(struct.pack('<I', code[a]) for a in addrs)
    img = bytearray(_image(body, IMG_SIZE))
    for off, t in zip(STR_OFF, texts):
        img[off:off + LEN] = t
    return bytes(img)


def cbz(insn_pc, target_pc, rt):
    return 0xB4000000 | (((target_pc - insn_pc) >> 2 & 0x7FFFF) << 5) | rt


def build_v10(wdt=0x1C010008, rounds=(0, 6, 12)):
    """计时通道 v2：用喂狗把寿命拉长，按 CurrentEL 决定驻留轮数（每轮 ~6 s）。

    EL1 -> 0 轮（立即复位，周期 ~25 s）
    EL2 -> 6 轮（~60 s）
    EL3 -> 12 轮（~95 s）
    """
    code = {}

    def at(a, w):
        code[a] = w

    at(0x40, MRS_CURRENTEL)
    at(0x44, LSR_X9_2)
    at(0x48, cmp_imm(9, 1))
    at(0x4C, b_eq(0x4C, 0x60))
    at(0x50, cmp_imm(9, 2))
    at(0x54, b_eq(0x54, 0x68))
    at(0x58, movz(6, rounds[2], 0))
    at(0x5C, b(0x5C, 0x70))
    at(0x60, movz(6, rounds[0], 0))
    at(0x64, b(0x64, 0x70))
    at(0x68, movz(6, rounds[1], 0))
    at(0x6C, b(0x6C, 0x70))
    at(0x70, movz(7, (wdt >> 16) & 0xFFFF, 1))
    at(0x74, movk(7, wdt & 0xFFFF, 0))
    at(0x78, movz(8, 0x1971, 0))
    at(0x7C, cbz(0x7C, 0x98, 6))
    at(0x80, str_w_imm(8, 7, 0))
    at(0x84, movz(9, 0x1000, 1))
    at(0x88, subs_imm(9, 9, 1))
    at(0x8C, b_ne(0x8C, 0x88))
    at(0x90, subs_imm(6, 6, 1))
    at(0x94, b_ne(0x94, 0x80))
    at(0x98, movz(0, 0x8400, 1))
    at(0x9C, movk(0, 0x0009, 0))
    at(0xA0, SMC_0)
    at(0xA4, WFI)
    at(0xA8, b(0xA8, 0xA4))

    addrs = sorted(code)
    assert addrs == list(range(0x40, addrs[-1] + 4, 4)), 'code hole'
    body = b''.join(struct.pack('<I', code[a]) for a in addrs)
    return _image(body, IMG_SIZE)


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'v2'

    if mode == 'selftest':
        v1 = bytearray(build(fb_base=0x99FC0000, fb_len=8 << 20,
                             spin=0x10000000, image_size=0x4000))
        v1[8:16] = struct.pack('<Q', 0x80000)
        ref = open(sys.argv[2], 'rb').read()
        same = bytes(v1[:len(ref)]) == ref
        print('v1 self-test:', 'PASS' if same else 'FAIL')
        if not same:
            for i in range(0, len(ref), 4):
                a = struct.unpack_from('<I', v1, i)[0]
                e = struct.unpack_from('<I', ref, i)[0]
                if a != e:
                    print('  diff @0x%02x: gen=%08x ref=%08x' % (i, a, e))
        sys.exit(0 if same else 1)

    if mode == 'v10':
        data = build_v10()
        open(sys.argv[2], 'wb').write(data)
        print('wrote', sys.argv[2], len(data), 'bytes  EL timing: 0 / 6 / 12 rounds')
        sys.exit(0)

    if mode == 'v9':
        data = build_v9()
        open(sys.argv[2], 'wb').write(data)
        print('wrote', sys.argv[2], len(data), 'bytes  pstore + WDT kick (30 rounds)')
        sys.exit(0)

    if mode == 'v8':
        data = build_v8()
        open(sys.argv[2], 'wb').write(data)
        print('wrote', sys.argv[2], len(data), 'bytes  pstore v2 (3 bases, sig 0x43474244)')
        sys.exit(0)

    if mode == 'v7':
        data = build_v7()
        open(sys.argv[2], 'wb').write(data)
        print('wrote', sys.argv[2], len(data), 'bytes  pstore writer (ramoops 0xaec00000)')
        sys.exit(0)

    if mode == 'v6':
        data = build_v6()
        open(sys.argv[2], 'wb').write(data)
        print('wrote', sys.argv[2], len(data), 'bytes  WDT kick + infinite loop')
        sys.exit(0)

    if mode == 'v5':
        data = build_v3(el1=60, el2=150, el3=300)
        open(sys.argv[2], 'wb').write(data)
        print('wrote', sys.argv[2], len(data), 'bytes  plain-loop EL1=60 EL2=150 EL3=300')
        sys.exit(0)

    if mode == 'v4':
        data = build_v4()
        open(sys.argv[2], 'wb').write(data)
        print('wrote', sys.argv[2], len(data), 'bytes  timer-dwell EL1=90s EL2=150s EL3=210s')
        sys.exit(0)

    if mode == 'v3':
        data = build_v3()
        open(sys.argv[2], 'wb').write(data)
        print('wrote', sys.argv[2], len(data), 'bytes  EL1=30 EL2=75 EL3=150 outer loops')
        sys.exit(0)

    data = build()
    open(sys.argv[2], 'wb').write(data)
    print('wrote', sys.argv[2], len(data), 'bytes  fb=0xFC990000 len=8MiB')
