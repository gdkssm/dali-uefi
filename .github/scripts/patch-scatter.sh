#!/bin/bash
# p241：散点打标的"两遍汇编"流程。
#
# problem: Q1 要往 idmap 段里写表物理地址，而表在 .init.data，地址由链接决定，
#          内联汇编里不能用 symbol-0x80000000 这种表达式（clang:
#          "immediate must be an integer in range [0, 65535]"）。
# fix:     第一遍汇编 head.o 拿到 DALI_SCATTER_PAGES 的地址 → 回填成字面量
#          → 再汇编一遍。表偏移相对 KIMAGE(0x80000000)，不依赖链接基址。
#
# 用法（在 src 目录下、打完 patch-scatter.py 之后）：
#   bash patch-scatter.sh "$MAKE_CMD_HEAD_ONLY"
# 其中 MAKE_CMD_HEAD_ONLY 形如 "make LLVM=1 O=out arch/arm64/kernel/head.o"
set -e

MAKE_HEAD="${1:-make LLVM=1 arch/arm64/kernel/head.o}"
SRC=arch/arm64/kernel/head.S

echo "== pass1: 汇编 head.o 取表地址"
$MAKE_HEAD >/dev/null 2>&1 || true

ADDR=$(nm arch/arm64/kernel/head.o 2>/dev/null | awk '{print $1, $3}' | grep -w DALI_SCATTER_PAGES | cut -d' ' -f1)
[ -n "$ADDR" ] || { echo "::error::pass1 没找到 DALI_SCATTER_PAGES"; exit 1; }
OFF=$(( 0x$ADDR - 0x80000000 ))
LO=$(( OFF & 0xffff ))
HI=$(( (OFF >> 16) & 0xffff ))
echo "DALI_SCATTER_PAGES=0x$ADDR offset_from_kimage=0x$(printf %x $OFF) lo=$LO hi=$HI"

[ $OFF -gt 0 ] || { echo "::error::表偏移非正: $OFF"; exit 1; }

python3 - "$SRC" "$LO" "$HI" <<'EOF'
import sys
p, lo, hi = sys.argv[1], sys.argv[2], sys.argv[3]
s = open(p).read()
mark = '/* DALI SCATTER Q1 */'
i = s.index(mark)
j = s.index('\tadd\tx17, x28, x17', i)
head = ('\t/* DALI SCATTER Q1 */\n'
        '\tmovz\tx17, #%s\n'
        '\tmovk\tx17, #%s, lsl #16\n' % (lo, hi))
s = s[:i] + head + s[j:]
open(p, 'w').write(s)
print('Q1 回填: lo=%s hi=%s' % (lo, hi))
EOF

echo "== pass2: 重新汇编"
$MAKE_HEAD
echo "== scatter 就绪"
