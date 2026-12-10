#!/bin/bash
# 用与设备 A 槽完全一致的 6.6.118 Kleaf 产物编译 daliprobe.ko
# 依赖：$HOME/k 已 bazel build //common:kernel_aarch64（含 Module.symvers / 完整树）
set -e

K=$HOME/k
SRC=$GITHUB_WORKSPACE/kmod
OUT=$K/out

echo "== 找内核树 =="
# Kleaf 的编译树在 bazel-out/.../kernel_aarch64 里，Module.symvers 也在那
KSYM=$(find -L "$K/bazel-out" -name Module.symvers -path '*kernel_aarch64*' 2>/dev/null | head -1)
echo "Module.symvers: ${KSYM:-未找到}"
[ -n "$KSYM" ] || { echo "::error::没找到 Module.symvers，Kleaf 未完成完整构建"; exit 1; }
KDIR=$(dirname "$KSYM")
echo "KDIR=$KDIR"

echo "== 准备模块目录 =="
rm -rf /tmp/kmod && mkdir -p /tmp/kmod
cp "$SRC/daliprobe.c" /tmp/kmod/
cat > /tmp/kmod/Makefile <<'EOF'
obj-m += daliprobe.o
EOF

echo "== 编译 =="
make -C "$KDIR" M=/tmp/kmod ARCH=arm64 LLVM=1 KBUILD_MODPOST_WARN=1 modules 2>&1 | tail -15
ls -l /tmp/kmod/daliprobe.ko || { echo "::error::daliprobe.ko 未生成"; exit 1; }

echo "== 校验 vermagic =="
python3 - "$K/.github/scripts/fix_vermagic.py" 2>/dev/null || true
python3 - <<'PY'
import re, sys
p = '/tmp/kmod/daliprobe.ko'
d = open(p, 'rb').read()
m = re.search(rb'vermagic=([^\x00]*)', d)
print('vermagic:', m.group(1).decode() if m else 'MISSING')
PY

cp /tmp/kmod/daliprobe.ko "$OUT/" 2>/dev/null || true
echo "== done =="
ls -l "$OUT"/daliprobe.ko
