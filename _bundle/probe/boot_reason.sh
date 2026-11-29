#!/system/bin/sh
echo "== bootstat =="
ls -l /metadata/bootstat 2>/dev/null
for f in /metadata/bootstat/*; do
  [ -f "$f" ] && { echo "-- $f"; cat "$f" 2>/dev/null | head -5; }
done
echo
echo "== watchdog =="
ls -l /metadata/watchdog 2>/dev/null
cat /metadata/watchdog/* 2>/dev/null | head -10
echo
echo "== skyward =="
ls -l /metadata/skyward 2>/dev/null
echo
echo "== 最近的内核日志（recovery 自己的，仅作参考）=="
dmesg | grep -i -E 'avb|dm-verity|init:|vold|keymaster|error' | tail -25
