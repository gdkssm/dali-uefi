#!/usr/bin/env python3
"""idmap39：把初始 ID map 的 VA 位宽从上游默认的 48 改成 39。

背景：dali 的 ID_AA64MMFR0.PARange = 0b0101（44bit），原厂内核 init idmap
用 T0SZ=25（39 位、3 级页表）。主线 7.3 硬编码 IDMAP_VA_BITS=48，得到
T0SZ=16、4 级页表；而 __cpu_setup 里 TCR_T1SZ(VA_BITS_MIN) 只改 T1SZ，
所以之前“VA_BITS=39”的实验根本测不到 T0SZ 这一项。

改动一处：kernel-pgtable.h 的 IDMAP_VA_BITS。
它同时决定 IDMAP_LEVELS(4→3)、IDMAP_ROOT_LEVEL(0→1) 与
proc.S:516 的 TCR_T0SZ(IDMAP_VA_BITS)，三者自动保持一致。
"""
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else \
    "arch/arm64/include/asm/kernel-pgtable.h"
s = open(SRC).read()

if "DALI_IDMAP39" in s:
    print("already patched")
    sys.exit(0)

OLD = "#define IDMAP_VA_BITS\t\t48\n"
NEW = ("#define IDMAP_VA_BITS\t\t39\t/* DALI_IDMAP39: dali PARange=44bit，\n"
       "\t\t\t\t\t * 原厂 init idmap 用 39 位/T0SZ=25 */\n")

if OLD not in s:
    print("FAIL: anchor '#define IDMAP_VA_BITS 48' not found")
    sys.exit(1)

s = s.replace(OLD, NEW, 1)
open(SRC, "w").write(s)
print("idmap va bits 48 -> 39")
