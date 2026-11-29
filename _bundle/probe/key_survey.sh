#!/system/bin/sh
echo "== /metadata/vold 全貌 =="
ls -lR /metadata/vold 2>/dev/null | head -40
echo
echo "== 各密钥文件 md5 =="
for d in key key_back key_back/key_back_fail; do
  p=/metadata/vold/metadata_encryption/$d
  [ -d "$p" ] || continue
  echo "-- $p"
  md5sum "$p"/* 2>/dev/null
done
echo
echo "== /metadata 下其它可能存密钥的目录 =="
find /metadata -maxdepth 3 -type d 2>/dev/null | grep -i -E 'key|keystore|crypt|vold' 
echo
echo "== 是否有 keystore 备份 =="
find /metadata -iname '*key*' -o -iname '*blob*' 2>/dev/null | head -20
