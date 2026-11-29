#!/system/bin/sh
echo "== /metadata =="
ls -l /metadata 2>/dev/null
echo "== 密钥文件 =="
ls -lR /metadata/vold 2>/dev/null | head -20
echo
echo "== misc 前 2KB 字符串 =="
dd if=/dev/block/by-name/misc bs=2048 count=1 2>/dev/null | strings | head -20
echo
echo "== misc 偏移 0x800 的 boot_ctrl =="
dd if=/dev/block/by-name/misc bs=1 skip=2048 count=32 2>/dev/null | od -A d -t x1
echo
echo "== boot_para 前 64 字节 =="
dd if=/dev/block/by-name/boot_para bs=64 count=1 2>/dev/null | od -A d -t x1
echo
echo "== 上次启动失败计数？(metadata/bootstat 等) =="
ls /metadata/bootstat 2>/dev/null; ls /metadata/vold 2>/dev/null
