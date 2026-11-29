#!/system/bin/sh
BASE=/data/local/tmp/lkcmp
phrases="chkmtklks setmtklks Ultra-flash|security deny|oem unlock|is signed for special device|Flashing is not allowed|system has been destroyed|Lock state|unlock_token|seccfg|vbmeta|avb_slot_verify|boot_linux_from_storage|we can't trust|orange|skip|verification"

echo "== 逐项计数（lk_a / lk_b）=="
for p in "chkmtklks" "setmtklks" "Ultra-flash" "security deny" "oem unlock" "is signed for special device" "Flashing is not allowed" "system has been destroyed" "unlock_token" "seccfg" "avb_slot_verify" "verification disabled" "orange state"; do
  a=$(strings $BASE/lk_a.img 2>/dev/null | grep -F -c "$p")
  b=$(strings $BASE/lk_b.img 2>/dev/null | grep -F -c "$p")
  printf "%-34s a=%-4s b=%-4s\n" "$p" "$a" "$b"
done

echo
echo "== 各自的构建时间戳字符串 =="
for f in lk_a lk_b; do
  echo "-- $f"
  strings $BASE/$f.img 2>/dev/null | grep -E -o "20[0-9]{2}[-/][0-9]{2}[-/][0-9]{2}[ T][0-9:]{5,8}" | sort -u | head -3
  strings $BASE/$f.img 2>/dev/null | grep -E -o "(Mon|Tue|Wed|Thu|Fri|Sat|Sun) [A-Z][a-z]{2} +[0-9]+ [0-9:]{8} [A-Z]{3,4} 20[0-9]{2}" | sort -u | head -3
done
