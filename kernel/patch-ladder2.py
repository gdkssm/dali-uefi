#!/usr/bin/env python3
"""p258: ramoops 存活边界扫描。

B 槽在 setup_arch 入口把 ramoops console 区最后 1MB（0xaef00000-0xaf000000）
按 4KB 步进写 512 个 32-bit 递增序号；回 A 槽读 /sys/fs/pstore/console-ramoops-0，
从哪个偏移开始序号连续完整，从那里往后就是 A 槽 console 写不到的安全区。
（console 区 = 0xaee00000-0xaf000000，共 2MB，不可越界。）

序号还带 BUILD_ID 高 16 位做二次校验：value = (bid16 << 16) | index。
"""
import os
import sys

SRC = sys.argv[1]
s = open(SRC).read()

if "DALI_LADDER2" in s:
    print("already patched")
    sys.exit(0)

_bid = int((os.environ.get("BUILD_ID") or "0")[:8] or "0", 16) & 0xFFFFFFFF
if _bid == 0:
    print("!! BUILD_ID unset")
B16 = _bid & 0xFFFF

SVAR = "dali_bid"

# --- 1) setup_arch 入口：整区 512 个 4KB 序号 ---
ANCH_ARCH = "\tsetup_initial_init_mm(_text, _etext, _edata, _end);\n"
if s.count(ANCH_ARCH) != 1:
    sys.exit("anchor missing: setup_initial_init_mm")
BODY_ARCH = """	/* DALI_LADDER2 scan: 512 x 4KB stamps over ramoops console area */
	{
		volatile u32 *dali_p;
		int dali_i;
		for (dali_i = 0; dali_i < 512; dali_i++) {
			dali_p = (volatile u32 *)__va(0xaef00000UL + (unsigned long)dali_i * 0x1000UL);
			dali_p[0] = (0x%04xU << 16) | (unsigned int)dali_i;
			dali_p[1] = ((0x%04xU << 16) | (unsigned int)dali_i) ^ 0xa5a5a5a5U;
		}
	}
""" % (B16, B16)
s = s.replace(ANCH_ARCH, BODY_ARCH + ANCH_ARCH, 1)

# --- 2) setup_embedded_fdt 入口：入口探针（同区 0x1000 处另写，带 LDR 魔数） ---
ANCH_E = "\tvoid *dtb = __embedded_dtb_start;\n"
if s.count(ANCH_E) != 1:
    sys.exit("anchor missing: setup_embedded_fdt")
BODY = """	/* DALI_LADDER2 embfdt-entry */
	{
		volatile unsigned long *%s =
			(volatile unsigned long *)__va(0xaef00000UL + 0x1000UL);
		%s[0] = 0x0000005200004c44UL | ((unsigned long)0x100UL << 32);
		%s[1] = 0x%04xUL;
	}
""" % (SVAR, SVAR, SVAR, B16)
s = s.replace(ANCH_E, BODY + ANCH_E, 1)

open(SRC, "w").write(s)
n = s.count("DALI_LADDER2")
print("patched: %s LADDER2(%d) bid16=0x%04x" % (SRC, n, B16))
if n < 2:
    sys.exit(1)
