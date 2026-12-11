#!/bin/bash
# 用与设备 A 槽完全一致的 6.6.118 GKI 源码树编译 daliprobe.ko
# Kleaf 的 bazel-out/.../kernel_aarch64 只是产物镜像(无 Makefile)，不能当 KDIR。
# 正确做法：源树 $HOME/k/common + O=<产物目录>
set -e

K=$HOME/k
SRC=$GITHUB_WORKSPACE/kmod
KSYM=$(find -L "$K/bazel-out" -name Module.symvers -path '*kernel_aarch64*' 2>/dev/null | head -1)
echo "Module.symvers: ${KSYM:-未找到}"
[ -n "$KSYM" ] || { echo "::error::没找到 Module.symvers"; exit 1; }
OBJ=$(dirname "$KSYM")

echo "== 校验产物目录 =="
ls -l "$OBJ"/.config "$OBJ"/Module.symvers || {
  # Kleaf 的 .config 可能叫 kernel_aarch64/.config 的软链或 .config.generated
  find -L "$OBJ" -maxdepth 1 -name '.config*' | head
}

echo "== 用真实源树 + O=产物目录编译 =="
rm -rf /tmp/kmod && mkdir -p /tmp/kmod
cp "$SRC/daliprobe.c" /tmp/kmod/
printf 'obj-m += daliprobe.o\n' > /tmp/kmod/Makefile

TC=$(readlink -f "$K/prebuilts/clang/host/linux-x86/clang-r510928" 2>/dev/null || true)
[ -d "$TC" ] || TC=$(dirname "$(readlink -f "$(command -v clang)" 2>/dev/null)")
echo "clang: $TC"

make -C "$K/common" O="$OBJ" ARCH=arm64 \
     CC="$TC/bin/clang" LD="$TC/bin/ld.lld" \
     LLVM=1 LLVM_IAS=1 \
     KBUILD_MODPOST_WARN=1 M=/tmp/kmod modules 2>&1 | tail -25

ls -l /tmp/kmod/daliprobe.ko || { echo "::error::daliprobe.ko 未生成"; exit 1; }

echo "== vermagic =="
python3 - /tmp/kmod/daliprobe.ko <<'PY'
import re, sys
d = open(sys.argv[1], 'rb').read()
m = re.search(rb'vermagic=([^\x00]*)', d)
print('vermagic:', m.group(1).decode() if m else 'MISSING')
PY

cp /tmp/kmod/daliprobe.ko "$K/out/" 2>/dev/null || { mkdir -p "$K/out"; cp /tmp/kmod/daliprobe.ko "$K/out/"; }
ls -l "$K/out/daliprobe.ko"
