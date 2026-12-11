#!/usr/bin/env python3
"""kbuild 在 Kleaf 裁剪过的 common 树上不产出外部模块的 .mod.o/.ko 时的兜底。

做法：
1. 从 .daliprobe.o.cmd 里取出 kbuild 实际用的 clang 命令行（与 cc_o_c 规则完全一致）；
2. 换成 .mod.c → .mod.o 再编译一次；
3. 用 ld.lld -r -T <objtree>/scripts/module.lds 把 .o + .mod.o 链成 .ko。
"""
import os
import re
import subprocess
import sys

WORK = "/tmp/kmod"
OBJ = sys.argv[1] if len(sys.argv) > 1 else "/tmp/kobj"
MOD = "daliprobe"

obj = f"{WORK}/{MOD}.o"
mod_obj = f"{WORK}/{MOD}.mod.o"
mod_c = f"{WORK}/{MOD}.mod.c"
ko = f"{WORK}/{MOD}.ko"
cmd_file = f"{WORK}/.{MOD}.o.cmd"

if not os.path.isfile(cmd_file):
    sys.exit(f"missing {cmd_file}")
if not os.path.isfile(mod_c):
    sys.exit(f"missing {mod_c} (modpost 未生成 .mod.c)")

first = ""
for line in open(cmd_file, encoding="utf-8", errors="replace"):
    if f"cmd_{obj} :=" in line:
        first = line.split(":=", 1)[1].strip()
        break
if not first:
    sys.exit(f"no cmd_ line in {cmd_file}")

# -o daliprobe.o -> -o daliprobe.mod.o；末尾源文件 .c -> .mod.c
new = re.sub(r"-o\s+" + re.escape(obj) + r"(?=\s)", f"-o {mod_obj}", first, count=1)
new = re.sub(rf"{re.escape(obj[:-2])}\.c\b", mod_c, new)
new = new.replace(f".{MOD}.o.d", f".{MOD}.mod.o.d")
if mod_obj not in new or mod_c not in new:
    sys.exit(f"patch cmd failed:\n{new}")

print("== CC [M] " + mod_obj)
r = subprocess.run(new, shell=True, cwd=WORK)
if r.returncode != 0:
    sys.exit(f"compile .mod.o failed rc={r.returncode}")

lds = f"{OBJ}/scripts/module.lds"
if not os.path.isfile(lds):
    sys.exit(f"missing {lds}")

print("== LLD " + ko)
r = subprocess.run(
    ["ld.lld", "-r", "--build-id=sha1", "-T", lds, "-o", ko, obj, mod_obj],
    cwd=WORK,
)
sys.exit(r.returncode)
