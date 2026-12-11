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
# setlocalversion 在源码树是 dirty git 时会往 KERNELRELEASE 追 "+"，
# 只有 LOCALVERSION 变量存在（哪怕为空）才会跳过；空值不影响 KERNELRELEASE。
export LOCALVERSION=
ls "$TC/bin/llvm-ar" "$TC/bin/ld.lld" >/dev/null || { echo "::error::工具链不全"; exit 1; }

echo "== 准备独立输出目录 =="
rm -rf "$W" && mkdir -p "$W"
cp "$CFG" "$W/.config"
cp "$KSYM" "$W/Module.symvers"

MK="make -C $K/common O=$W ARCH=arm64 LLVM=1 LLVM_IAS=1"

echo "== olddefconfig =="
set -o pipefail
$MK olddefconfig 2>&1 | tail -5

# 模块 vermagic 必须和 stock 完全一致。手动 kbuild 默认会把 setlocalversion 的
# "-g<sha>-dirty" 追加到 CONFIG_LOCALVERSION 后面，得到 6.6.118-gf72a...
# 而 stock 是 6.6.118-android15-8-gf72a...（-android15-8 由 Kleaf 注入）。
# 这里直接钉死 CONFIG_LOCALVERSION，并用 .scmversion 让 setlocalversion 闭嘴。
STOCK_VERMAGIC="6.6.118-android15-8-gf72a02f47f4b-abogki551678766-4k"
BASE_VER="6.6.118"
LOCALV="-${STOCK_VERMAGIC#${BASE_VER}-}"
echo "localversion 钉死: $LOCALV"
sed -i "s|^CONFIG_LOCALVERSION=.*|CONFIG_LOCALVERSION=\"$LOCALV\"|" "$W/.config"
sed -i 's|^CONFIG_LOCALVERSION_AUTO=.*|# CONFIG_LOCALVERSION_AUTO is not set|' "$W/.config"
grep -q '^CONFIG_LOCALVERSION=' "$W/.config" || echo "CONFIG_LOCALVERSION=\"$LOCALV\"" >> "$W/.config"
printf '' > "$K/common/.scmversion"
find "$K/common" -maxdepth 1 -name '.scmversion' -o -maxdepth 1 -name 'localversion*' | sed 's/^/  scm: /'

echo "== modules_prepare =="
# 必须是 modules_prepare，不是 prepare：只有它才会跑 `make -f scripts/Makefile.build
# obj=scripts scripts/module.lds`。缺 scripts/module.lds 时 Makefile.modfinal 里的
# `%.ko: %.o %.mod.o scripts/module.lds` 模式规则不可用，于是报
# "No rule to make target '/tmp/kmod/daliprobe.ko'"。
$MK modules_prepare > /tmp/prep.log 2>&1 || { echo "::error::modules_prepare 失败"; tail -30 /tmp/prep.log; exit 1; }
[ -f "$W/scripts/module.lds" ] || { echo "::error::scripts/module.lds 未生成"; tail -20 /tmp/prep.log; exit 1; }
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
  echo "== fallback: 复用 .o 的 kbuild 命令行编 .mod.o，再 ld.lld 链接 =="
  python3 "$GITHUB_WORKSPACE/.github/scripts/kmod_fallback.py" "$W" || true
fi

ls -la /tmp/kmod/
ls -l /tmp/kmod/daliprobe.ko || { echo "::error::daliprobe.ko 未生成 (mod rc=$MOD_RC)"; tail -40 /tmp/mod.log; exit 1; }

echo "== vermagic =="
echo "kernel.release: $(cat "$W/include/config/kernel.release" 2>/dev/null)"
KO_VER=$(python3 -c "import re;d=open('/tmp/kmod/daliprobe.ko','rb').read();m=re.search(rb'vermagic=([^\\x00]*)',d);print(m.group(1).decode() if m else '')")
echo "ko vermagic: $KO_VER"
case "$KO_VER" in
  "$STOCK_VERMAGIC "*) : ;;
  *) echo "::error::ko vermagic 与 stock 不一致 (期望前缀: $STOCK_VERMAGIC)"; exit 1 ;;
esac
[ "$KO_VER" = "$STOCK_VERMAGIC SMP preempt mod_unload modversions aarch64" ] \
  || echo "::warning::尾部与 stock 不同, 设备上可能拒载: $KO_VER"

ls -d "$K/out" >/dev/null 2>&1 || mkdir -p "$K/out"
cp /tmp/kmod/daliprobe.ko "$K/out/"
ls -l "$K/out/daliprobe.ko"
