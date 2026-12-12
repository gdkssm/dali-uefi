# 刷入前风险清单（2026-11-20）

## 1. boot 带 AVB footer，AK3 重打包会丢签名
- 实测 stock `boot_a`：header v4、`signature_size=0`，但**镜像尾部 64B 有 `AVBf` footer**
  - `original_image_size = 0x01088000`(17,334,272)
  - `vbmeta_offset = 0x01088000`，`vbmeta_size = 0x980`(2432)
- 也就是说 boot 自身带一条 hash 描述符，不是只靠 vbmeta 分区。
- AK3 用 magiskboot 拆/合，没有私钥 → 重打包后**无 AVB 签名**，且新镜像 < 64MiB 时
  分区尾部仍残留旧 footer，BL 会读到旧 footer 与旧 hash → 校验失败。
- 现状 `flash.locked=0`、`ro.boot.verifiedbootstate=orange`、`vbmeta_a flags=0`：
  unlocked 下一般仍能启动，但会维持 orange 警告；回锁必炸。

## 2. 最大隐患不是 vermagic，是符号 CRC（MODVERSIONS）
- vermagic 只决定 insmod 是否被拒的第一道；第二道是 `CONFIG_MODVERSIONS=y` 的
  `__versions` 段 CRC 比对。
- 我们改了 `CONFIG_IPC_NS / PID_NS / USER_NS / POSIX_MQUEUE / MODULE_SIG_PROTECT`，
  其中 ns/ipc 会改变 `nsproxy`、`sysvipc` 等结构布局 → 相关符号 CRC 变。
- 影响面：
  - `kernelsu.ko`：SukiSU 多数版本走 kallsyms/kprobe，对 CRC 不敏感，但有可能被拒
    （`disagrees about version of symbol module_layout` 是最常见死法）。
  - vendor 模块（摄像头/显示/指纹）：引用这些符号就加载失败 → 功能缺失但系统能起。
- Kleaf 的 `kmi_symbol_list_strict_mode` 只校验**符号存在**，不校验 CRC，所以构建通过不代表能加载。

## 3. cmdline / dtb 分工，AK3 重建时别弄错
- `boot`：cmdline 为空、ramdisk 为空、无 dtb → AK3 只需换 kernel。
- `vendor_boot`：cmdline `bootopt=64S3,32N2,64N2 erofs.reserved_pages=64`、dtb 532KB、
  vendor_ramdisk 63MB → 本方案**不动**，KVM protected mode 与 dtb 都保留。
- AK3 的 `flash_boot` 若从旧 boot 提取 dtb 并写回 boot，会是空；只要 `block=boot` 且
  boot 无 dtb 就无影响。

## 4. 现成回滚手段
- 原厂镜像已存：`/var/minis/mounts/Minis/newsys/newsys_boot.img`（64MiB，含 AVB footer）
- 刷回：`fastboot flash boot newsys_boot.img`
- **不要**动 `init_boot`（KSU root 在此）。

## 5. 其它小项
- `Image.lz4` 17.2MB << 64MiB，容量无风险。
- AK3 `do.devicecheck=1`，`device.name1=dali` 正确。
- 重压 lz4 需 legacy frame（`lz4 -l`），与 stock magic `02 21 4c 18` 一致。
- 刷完若 vendor 模块没加载（camera/wifi 异常），先看 `dmesg | grep -i 'disagrees about version'`。
