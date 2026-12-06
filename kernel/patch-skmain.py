#!/usr/bin/env python3
"""start_kernel 序言打点（phys 通道，ramoops 已进 init idmap）。

SKA1 start_kernel 第一条
SKA2 boot_cpu_init() 之后
SKA3 setup_arch() 之前
SKA4 setup_arch() 之后 —— 此时 idmap 已拆，改用 __va（线性映射）
"""
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "init/main.c"
s = open(SRC).read()

if "DALI_SKMAIN" in s:
    print("already patched")
    sys.exit(0)


def mark_phys(slot, val):
    return (
        "\t/* DALI_SKMAIN slot%d */\n"
        "\t*(volatile u32 *)0x%xUL = 0x%x;\n"
        % (slot, 0xaec00000 + 0x10000 * slot + 0x100, val)
    )


def mark_va(slot, val):
    return (
        "\t/* DALI_SKMAIN slot%d va */\n"
        "\t*(volatile u32 *)__va(0x%xUL) = 0x%x;\n"
        % (slot, 0xaec00000 + 0x10000 * slot + 0x100, val)
    )


def ins_after(anchor, code):
    global s
    i = s.find(anchor)
    if i < 0:
        print("anchor not found: %r" % anchor)
        sys.exit(1)
    i += len(anchor)
    s = s[:i] + code + s[i:]


A0 = ("asmlinkage __visible __init __no_sanitize_address __noreturn __no_stack_protector\n"
      "void start_kernel(void)\n{\n")
if A0 not in s:
    print("anchor0 not found")
    sys.exit(1)
s = s.replace(A0, A0 + mark_phys(10, 0x31414b53), 1)          # SKA1

ins_after("\tboot_cpu_init();\n", mark_phys(11, 0x32414b53))  # SKA2

i = s.find("\tsetup_arch(&command_line);\n")
if i < 0:
    print("anchor2 not found")
    sys.exit(1)
s = s[:i] + mark_phys(12, 0x33414b53) + s[i:]                 # SKA3

ins_after("\tsetup_arch(&command_line);\n", mark_va(13, 0x34414b53))  # SKA4

open(SRC, "w").write(s)
print("patched: start_kernel SKA1..SKA4")
