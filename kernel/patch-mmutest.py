#!/usr/bin/env python3
"""mmutest v3：把 __primary_switch 里 MMU 开关前后每一条指令之间都打上点。

p200 结果：M1BB 有 -> __enable_mmu 正常返回；M2CC 没有 -> 死在这之后几条指令内。
v3 把它们一条条分开（每个标记只写 1 个槽，全落在存活率最高的低槽位）：

  slot1 M0AA  __enable_mmu 之前
  slot2 M1BB  __enable_mmu 返回之后
  slot3 M2CC  mov sp, x1 之后（栈已切到 early_init_stack）
  slot4 M3DD  mov x1, x21 之后
  slot5 M4EE  bl __pi_early_map_kernel 之前（最后一点）
  slot6 M5FF  bl __pi_early_map_kernel 返回之后
"""
import re
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "arch/arm64/kernel/head.S"
s = open(SRC).read()

if "DALI_MMUTEST" in s:
    print("already patched")
    sys.exit(0)

TAG = "DALI_MMUTEST"


def mark(slot, val):
    addr = 0xaec00000 + 0x10000 * slot + 0x100
    return (
        "\t/* %s slot%d */\n"
        "\tmovz\tw10, #0x%x\n"
        "\tmovk\tw10, #0x%x, lsl #16\n"
        "\tmovz\tx9, #0x%x, lsl #16\n"
        "\tmovk\tx9, #0x%x\n"
        "\tstr\tw10, [x9]\n"
        % (TAG, slot, val & 0xffff, val >> 16, addr >> 16, addr & 0xffff)
    )


def ins_after(text, anchor, code):
    i = text.find(anchor)
    if i < 0:
        print("anchor not found: %r" % anchor)
        sys.exit(1)
    j = i + len(anchor)
    return text[:j] + code + text[j:]


M0 = mark(1, 0x4141304d)  # M0AA
M1 = mark(2, 0x4242314d)  # M1BB
M2 = mark(3, 0x4343324d)  # M2CC
M3 = mark(4, 0x4444334d)  # M3DD
M4 = mark(5, 0x4545344d)  # M4EE
M5 = mark(6, 0x4646354d)  # M5FF

A = "\tadrp\tx2, __pi_init_idmap_pg_dir\n\tbl\t__enable_mmu\n"
if A not in s:
    print("anchor1 not found")
    sys.exit(1)
s = s.replace(A, M0 + A + M1, 1)

s = ins_after(s, "\tadrp\tx1, early_init_stack\n\tmov\tsp, x1\n", M2)
_m = re.search(r"^\tmov\tx1, x21[^\n]*\n", s, re.M)
if not _m:
    print("anchor3 not found")
    sys.exit(1)
s = s[: _m.end()] + M3 + s[_m.end():]

A2 = "\tbl\t__pi_early_map_kernel"
i = s.find(A2)
if i < 0:
    print("anchor2 not found")
    sys.exit(1)
s = s[:i] + M4 + s[i:]
m = re.search(r"^\tbl\t__pi_early_map_kernel[^\n]*\n", s, re.M)
s = s[: m.end()] + M5 + s[m.end():]


M6 = mark(7, 0x4747364d)  # M6GG  __primary_switched 入口
M7 = mark(8, 0x4848374d)  # M7HH  bl start_kernel 之前

s = ins_after(s, "\tadr_l\tx4, init_task\n\tinit_cpu_task x4, x5, x6\n", M6)
s = ins_after(s, "\tldp\tx29, x30, [sp], #16\n", M7)

open(SRC, "w").write(s)
print("patched: mmutest v3 M0..M5 (6 single slots)")
