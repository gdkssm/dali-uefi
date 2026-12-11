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
# LLVM=1 会从 PATH 找 llvm-ar/llvm-nm/ld.lld，必须把工具链 bin 放前面，
# 否则 prepare 阶段 CONFIG_DEBUG_INFO_BTF 的 resolve_btfids 报 llvm-ar: not found
export PATH="$TC/bin:$PATH"
ls "$TC/bin/llvm-ar" "$TC/bin/ld.lld" >/dev/null || { echo "::error::工具链不全"; exit 1; }

echo "== 准备独立输出目录 =="
rm -rf "$W" && mkdir -p "$W"
cp "$CFG" "$W/.config"
cp "$KSYM" "$W/Module.symvers"

MK="make -C $K/common O=$W ARCH=arm64 LLVM=1 LLVM_IAS=1"

echo "== olddefconfig =="
set -o pipefail
$MK olddefconfig 2>&1 | tail -5

echo "== prepare =="
$MK prepare > /tmp/prep.log 2>&1 || { echo "::error::prepare 失败"; tail -30 /tmp/prep.log; exit 1; }
[ -f "$W/include/config/auto.conf" ] || { echo "::error::prepare 没产出 auto.conf"; exit 1; }
grep -c . "$W/include/generated/autoconf.h" | sed 's/^/autoconf.h lines: /'

echo "== 编 daliprobe.ko =="
rm -rf /tmp/kmod && mkdir -p /tmp/kmod
cp "$SRC/daliprobe.c" /tmp/kmod/
printf 'obj-m += daliprobe.o\n' > /tmp/kmod/Makefile
set +e
$MK M=/tmp/kmod KBUILD_MODPOST_WARN=1 modules > /tmp/mod.log 2>&1
MOD_RC=$?
set -e
tail -12 /tmp/mod.log

# 这棵树在 O= 外部模块模式下 .ko 目标规则不生效（.o/.mod/.mod.c 都生成了，
# 报 "No rule to make target .../daliprobe.ko"）。此时手动补 .mod.o + ld.lld。
if [ ! -f /tmp/kmod/daliprobe.ko ]; then
  echo "== fallback: modules 未产出 .ko，尝试显式目标 =="
  set +e
  $MK M=/tmp/kmod /tmp/kmod/daliprobe.mod.o >> /tmp/mod.log 2>&1
  $MK M=/tmp/kmod /tmp/kmod/daliprobe.ko >> /tmp/mod.log 2>&1
  set -e
fi

if [ ! -f /tmp/kmod/daliprobe.ko ] && [ -f /tmp/kmod/daliprobe.o ] && [ -f /tmp/kmod/daliprobe.mod.o ]; then
  echo "== fallback: 手动 ld.lld -r =="
  LDS=$W/scripts/module.lds
  [ -f "$LDS" ] || LDS=$K/common/scripts/module.lds
  echo "lds: $LDS"
  ld.lld -r --build-id=sha1 -T "$LDS" \
    -o /tmp/kmod/daliprobe.ko /tmp/kmod/daliprobe.o /tmp/kmod/daliprobe.mod.o
fi

ls -la /tmp/kmod/
ls -l /tmp/kmod/daliprobe.ko || { echo "::error::daliprobe.ko 未生成 (mod rc=$MOD_RC)"; tail -40 /tmp/mod.log; exit 1; }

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
