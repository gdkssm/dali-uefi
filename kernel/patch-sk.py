#!/usr/bin/env python3
"""p247：start_kernel 四里程碑打点。

start_kernel 跑在完整内核线性映射下，物理地址 0xaec00000 不再等于 ramoops 的
位置，必须用 __va()。这里取 arm64 的 __va(x) = PAGE_OFFSET + (x) - PHYS_OFFSET，
即 (x) + 0xffffff8000000000（PAGE_OFFSET=0xffffff8000000000，PHYS_OFFSET=0）。

槽位（VA，每 0x10000 一个，绝对地址 0xaec00000 + 0x10000*slot + 0x100）：
  M01 0x1ff00   setup_arch() 之前
  M02 0x2ff00   setup_arch() 之后
  M03 0x3ff00   mm_init() 之后
  M04 0x4ff00   rest_init() 之前

每处写 4 字节 magic，值 = 0x534b5300 + slot（"SKS"）。
"""
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "init/main.c"
s = open(SRC).read()

if "DALI_SK" in s:
    print("already patched")
    sys.exit(0)

TAG = "DALI_SK"


def mark(slot, tag):
    va = 0xffffff8000000000 + 0xaec00000 + 0x10000 * slot + 0x100
    return (
        "\t/* %s %s */\n"
        "\t*(volatile u32 *)0x%xUL = 0x%x;\n"
        % (TAG, tag, va, 0x534b5300 + slot)
    )


def ins_after(anchor, code, label):
    global s
    if anchor not in s:
        print("anchor not found: %s (%r)" % (label, anchor))
        sys.exit(1)
    if s.count(anchor) != 1:
        print("anchor ambiguous: %s (%d)" % (label, s.count(anchor)))
        sys.exit(1)
    i = s.find(anchor) + len(anchor)
    s = s[:i] + code + s[i:]


def ins_before(anchor, code, label):
    global s
    if s.count(anchor) != 1:
        print("anchor missing/ambiguous: %s" % label)
        sys.exit(1)
    i = s.find(anchor)
    s = s[:i] + code + s[i:]


# 四里程碑
ins_before("\tsetup_arch(&command_line);\n", mark(1, 'M01'), "setup_arch pre")
ins_after("\tsetup_arch(&command_line);\n", mark(2, 'M02'), "setup_arch post")
ins_after("\tmm_init();\n", mark(3, 'M03'), "mm_init post")
ins_before("\trest_init();\n", mark(4, 'M04'), "rest_init pre")

open(SRC, "w").write(s)
n = s.count("/* DALI_SK ")
print("patched: %s SK(%d marks)" % (SRC, n))
if n < 4:
    sys.exit(1)
