#!/system/bin/sh
echo "== by-name 映射 =="
ls -l /dev/block/by-name/userdata /dev/block/by-name/misc /dev/block/by-name/boot_b
echo
echo "== userdata 前 2KB（找 F2FS magic 0xf2f52010 或 misc 的 BCAB）=="
dd if=/dev/block/by-name/userdata bs=512 count=8 2>/dev/null | od -A d -t x1 | head -20
echo
echo "== 偏移 0x400 与 0x1400 处的 4 字节 =="
dd if=/dev/block/by-name/userdata bs=1 skip=1024 count=16 2>/dev/null | od -A d -t x4
dd if=/dev/block/by-name/userdata bs=1 skip=5120 count=16 2>/dev/null | od -A d -t x4
echo
echo "== 前 4MB 里有几个 BCAB（misc 镜像特征）=="
dd if=/dev/block/by-name/userdata bs=4096 count=1024 2>/dev/null | od -A n -t x1 | tr -d ' \n' | grep -o 42434142 | wc -l
