#!/system/bin/sh
echo "== /proc/iomem 中与 fb 相关的行"
grep -i -E "99fc|fc99|framebuffer|splash|fb" /proc/iomem | head -20
echo
echo "== dmesg 里出现 0xfc990000 / 0x99fc0000 的行"
dmesg | grep -i -E "fc990000|99fc0000" | head -10
echo
echo "== dmesg 里 framebuffer 初始化"
dmesg | grep -i -E "framebuffer|cont_splash|splash" | head -10
echo
echo "== /dev/mem 可用性"
ls -l /dev/mem 2>&1
echo
echo "== 尝试读 0xfc990000 前 32 字节"
dd if=/dev/mem bs=1 skip=$((0xfc990000)) count=32 2>/dev/null | od -An -tx4
echo "== 尝试读 0x99fc0000 前 32 字节"
dd if=/dev/mem bs=1 skip=$((0x99fc0000)) count=32 2>/dev/null | od -An -tx4
echo
echo "== DRM 相关 sysfs"
ls /sys/class/drm 2>&1 | head
