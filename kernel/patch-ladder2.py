#!/usr/bin/env python3
"""p256: 唯一 build tag 阶梯 —— 每条探针带 BUILD_ID，丢弃历史残留。

在 setup_arch() 最入口写一条 "LDR" + slot + BUILD_ID，然后在
setup_embedded_fdt() 入口写 32 槽阶梯（每槽 "LDR" + slot + BUILD_ID）。

BUILD_ID 取自环境变量（workflow 注入本次 commit 前 8 位十六进制）。
判读：只认 b"LDR\\0" 后 8 字节 == (slot, BUILD_ID) 的记录。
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
    print("!! BUILD_ID unset, tag 0x0 (readings will not be unique)")
B0 = _bid & 0xFFFF
B1 = (_bid >> 16) & 0xFFFF

SVAR = "dali_bid"

def stamp(slot_expr, ptr_expr):
    return (
        "\\t\\t%s[0] = 0x0000005200004c44UL | ((unsigned long)(%s) << 32);\\n"
        "\\t\\t%s[1] = 0x%04xUL | ((unsigned long)0x%04xUL << 16);\\n"
        % (ptr_expr, slot_expr, ptr_expr, B0, B1)
    )

# --- 1) setup_arch 入口 ---
ANCH_ARCH = "\tsetup_initial_init_mm(_text, _etext, _edata, _end);\n"
if s.count(ANCH_ARCH) != 1:
    sys.exit("anchor missing: setup_initial_init_mm")
BODY_ARCH = """	/* DALI_LADDER2 arch-entry */
	{
		volatile unsigned long *%s =
			(volatile unsigned long *)__va(0xaec00000UL + 0x1000UL);
		%s[0] = 0x0000005200004c44UL | ((unsigned long)0x100UL << 32);
		%s[1] = 0x%04xUL | ((unsigned long)0x%04xUL << 16);
	}
""" % (SVAR, SVAR, SVAR, B0, B1)
s = s.replace(ANCH_ARCH, BODY_ARCH + ANCH_ARCH, 1)

# --- 2) setup_embedded_fdt 入口 32 槽阶梯 ---
ANCH_E = "\tvoid *dtb = __embedded_dtb_start;\n"
if s.count(ANCH_E) != 1:
    sys.exit("anchor missing: setup_embedded_fdt")
BODY = """	/* DALI_LADDER2: 32 槽阶梯，每槽带 BUILD_ID */
	{
		volatile unsigned long *dali_p;
		int dali_i;
		for (dali_i = 0; dali_i < 32; dali_i++) {
			dali_p = (volatile unsigned long *)__va(0xaec00000UL + (unsigned long)dali_i * 0x10000UL);
			dali_p[0] = 0x0000005200004c44UL | ((unsigned long)dali_i << 32);
			dali_p[1] = 0x%04xUL | ((unsigned long)0x%04xUL << 16);
		}
	}
""" % (B0, B1)
s = s.replace(ANCH_E, BODY + ANCH_E, 1)

open(SRC, "w").write(s)
n = s.count("DALI_LADDER2")
print("patched: %s LADDER2(%d) bid=0x%08x" % (SRC, n, _bid))
if n < 2:
    sys.exit(1)
