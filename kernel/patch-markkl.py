#!/usr/bin/env python3
"""markkl v3：在 start_kernel() 里 setup_arch() 之后写标记。
   setup_arch → paging_init 已完成，线性映射可用，__va() 写不会缺页。
   （v2 用 mm_init 是错的：mm_init 在 setup_arch 之前调用，线性映射还没建。）"""
import re
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "init/main.c"
s = open(SRC).read()

if "DALI_MMINIT_MARK" in s:
    print("already patched")
    sys.exit(0)

BODY = (
    "\t{\t/* DALI_MMINIT_MARK */\n"
    "\t\tvolatile u32 *m;\n"
    "\t\tint _i;\n"
    "\t\t/* v4: 全 ramoops 4MB 每 64KB 写一份（+0x100 避开 zone 头），\n"
    "\t\t   不依赖“哪段地址不被 Android 覆盖”这个未知量 */\n"
    "\t\tfor (_i = 0; _i < 64; _i++) {\n"
    "\t\t\tm = (volatile u32 *)__va(0xaec00100UL + (unsigned long)_i * 0x10000UL);\n"
    "\t\t\tm[0] = 0x44444d4c; /* DDML */\n"
    "\t\t\tm[1] = 0x494e4954; /* INIT */\n"
    "\t\t}\n"
    "\t}\n"
)

cands = [
    r"^([ \t]*)setup_arch\(&command_line\);\n",
    r"^([ \t]*)setup_arch\(&boot_command_line\);\n",
    r"^([ \t]*)rest_init\(\);\n",
]
for pat in cands:
    m = re.search(pat, s, re.M)
    if not m:
        continue
    indent = m.group(1)
    body = "".join(indent + ln[1:] + "\n" for ln in BODY.splitlines())
    s = s[: m.end()] + body + s[m.end():]
    open(SRC, "w").write(s)
    print("patched after: %s" % m.group(0).strip())
    sys.exit(0)

print("anchor not found")
sys.exit(1)
