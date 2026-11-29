#!/bin/bash
uname -a
echo "--- tools ---"
for c in gcc clang make cmake ld.lld llvm-objcopy aarch64-linux-gnu-gcc python3 busybox cpio; do
  printf "%-26s %s\n" "$c" "$(command -v "$c" || echo MISSING)"
done
echo "--- dpkg arch toolchain ---"
dpkg -l 2>/dev/null | grep -i -E 'gcc-aarch64|linux-libc-dev-arm64' | head
echo "--- apt 可用? ---"
command -v apt-get || true
