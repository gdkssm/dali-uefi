#!/system/bin/sh
# 读取 watchdog 节点的 compatible / reg
node=/proc/device-tree/soc/watchdog@1c010000
ls /proc/device-tree/soc | grep -i -E 'watch|wdt|rgu'
echo "== node: $node"
for f in compatible reg status; do
  echo "-- $f"
  od -An -tx1 -v "$node/$f" 2>/dev/null | head -3
done
echo "-- compatible as text"
tr -c '[:print:]' '.' < "$node/compatible" 2>/dev/null
echo
