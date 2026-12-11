#!/bin/bash
# 用与设备 A 槽一致的 6.6.118 GKI 源码树编译 daliprobe.ko
#
# 坑：
#  1. bazel-out/.../kernel_aarch64 只是产物镜像（无 Makefile），不能当 KDIR
#  2. 该目录也没有 .config / include/generated，kbuild 直接报 "Kernel configuration is invalid"
#  3. 真正的 .config 在 .../kernel_aarch64_config/.config
# 做法：源树 $HOME/k/common + 独立 O= 目录，先把 .config 拷进去做 olddefconfig+prepare，
#       再用同一份 .config 编外部模块，vermagic 由 CONFIG_LOCALVERSION 决定，与设备一致。
set -e

K=$HOME/k
SRC=$GITHUB_WORKSPACE/kmod
W=/tmp/kobj

echo "== 找 .config / Module.symvers =="
CFG=$(find -L "$K/bazel-out" -type f -path '*kernel_aarch64_config/.config' 2>/dev/null | head -1)
[ -n "$CFG" ] || CFG=$(find -L "$K/bazel-out" -type f -name '.config' 2>/dev/null | grep -i kernel_aarch64 | head -1)
KSYM=$(find -L "$K/bazel-out" -name Module.symvers -path '*kernel_aarch64/*' 2>/dev/null | head -1)
echo "config: ${CFG:-未找到}"
echo "symvers: ${KSYM:-未找到}"
[ -n "$CFG" ] || { echo "::error::找不到 .config"; exit 1; }
[ -n "$KSYM" ] || { echo "::error::找不到 Module.symvers"; exit 1; }
grep -E '^CONFIG_LOCALVERSION=|^CONFIG_ARM64_4K_PAGES=' "$CFG" || true

TC=$K/prebuilts/clang/host/linux-x86/clang-r510928
echo "clang: $TC"
ls "$TC/bin/clang" >/dev/null || { echo "::error::找不到 clang"; exit 1; }

echo "== 准备独立输出目录 =="
rm -rf "$W" && mkdir -p "$W"
cp "$CFG" "$W/.config"
cp "$KSYM" "$W/Module.symvers"

MK="make -C $K/common O=$W ARCH=arm64 CC=$TC/bin/clang LD=$TC/bin/ld.lld LLVM=1 LLVM_IAS=1"

echo "== olddefconfig + prepare =="
$MK olddefconfig 2>&1 | tail -5
$MK prepare 2>&1 | tail -20
[ -f "$W/include/config/auto.conf" ] || { echo "::error::prepare 没产出 auto.conf"; exit 1; }

echo "== 编 daliprobe.ko =="
rm -rf /tmp/kmod && mkdir -p /tmp/kmod
cp "$SRC/daliprobe.c" /tmp/kmod/
printf 'obj-m += daliprobe.o\n' > /tmp/kmod/Makefile
$MK M=/tmp/kmod KBUILD_MODPOST_WARN=1 modules 2>&1 | tail -25
ls -l /tmp/kmod/daliprobe.ko || { echo "::error::daliprobe.ko 未生成"; exit 1; }

echo "== vermagic =="
python3 - /tmp/kmod/daliprobe.ko <<'PY'
import re, sys
d = open(sys.argv[1], 'rb').read()
m = re.search(rb'vermagic=([^\x00]*)', d)
print('vermagic:', m.group(1).decode() if m else 'MISSING')
PY

ls -d "$K/out" >/dev/null 2>&1 || mkdir -p "$K/out"
cp /tmp/kmod/daliprobe.ko "$K/out/"
ls -l "$K/out/daliprobe.ko"
