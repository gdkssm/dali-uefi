#!/system/bin/sh
echo "== 搜索 netbpfload =="
for d in /mnt/system /system /mnt/system_ext /system_ext /vendor /product /odm /mnt/mi_ext; do
  [ -d "$d" ] || continue
  find "$d" -maxdepth 3 -iname '*netbpf*' 2>/dev/null | head -5
done
echo
echo "== /system/bin 下 bpf 相关 =="
ls /mnt/system/bin 2>/dev/null | grep -i bpf
echo
echo "== /system/etc/bpf =="
ls /mnt/system/etc/bpf 2>/dev/null | head -20
echo
echo "== 内核 BPF 支持 =="
zcat /proc/config.gz 2>/dev/null | grep -E '^CONFIG_BPF|^CONFIG_DEBUG_INFO_BTF' | head -10
echo
echo "== /sys/fs/bpf =="
ls -ld /sys/fs/bpf 2>/dev/null
