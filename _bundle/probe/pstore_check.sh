#!/system/bin/sh
echo "== 尝试挂 pstore =="
mkdir -p /tmp/ps
mount -t pstore pstore /tmp/ps 2>&1
ls -l /tmp/ps 2>/dev/null
echo
echo "== 直接看 /sys/fs/pstore =="
ls -l /sys/fs/pstore 2>/dev/null
echo
echo "== pstore 配置 =="
zcat /proc/config.gz 2>/dev/null | grep -E 'PSTORE|RAMOOPS' | head -10
echo
echo "== apex 相关（metadata）=="
ls -l /metadata/apex 2>/dev/null | head
ls -l /metadata/apex/* 2>/dev/null | head -10
echo
echo "== /data 解密状态 =="
ls -l /dev/block/mapper/ 2>/dev/null | grep -i userdata
cat /metadata/vold/metadata_encryption/key/encrypted_key 2>/dev/null | head -c 64 | od -An -tx1
