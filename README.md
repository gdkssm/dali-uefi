# Redmi K80 Ultra (dali / MT6991) — Linux 内核移植记录

在 **Redmi K80 Ultra**（代号 `dali`，MT6991，Android 17）上把主线 Linux 跑起来的完整过程：
自编内核、打包、刷写、卡点定位、以及所有失败的尝试。

同一台设备上 **UEFI（UEFI-Dali / Silicium）已经实机跑通**，见
[`notes_uefi_bringup_20261212.md`](notes_uefi_bringup_20261212.md)。

本仓库主地址：`https://github.com/gdkssm/dali-uefi`（旧仓 `dali-k80-uefi` 留作历史备份）。

镜像下载：[Releases · assets-20261212](https://github.com/gdkssm/dali-k80-uefi/releases/tag/assets-20261212)

仓库是**公开**的，正文说明、脚本与技术笔记全部开放。

---

## 设备状态

| 项 | 值 |
|---|---|
| 设备 | Redmi K80 Ultra，`dali`，MT6991 |
| 系统 | Android 17，A/B 双槽，当前 `_a` |
| Bootloader | 已解锁（第三方工具 `oem setmtklks`） |
| Root | KernelSU（在 `init_boot_a`） |
| `/data` | 480 GB，加密（dm-default-key） |

**铁律**

- A 槽只跑 Android，**任何实验不许写入**。
- 实验只碰 `boot_b` / `init_boot_b` / `vendor_boot_b` / `misc`。
- `lk_a` / `lk_b` 永不写。
- 每次分区写入前单独确认。

---

## 当前进度

- **UEFI 已跑通**（2026-12-12）：LK → boot v4 → legacy LZ4 → `DaliShim` → 64 MiB FV，
  停在 UniXNU Boot Menu，GOP 显示与音量键输入正常，`drivers 1 loaded / 0 failed`。
  这同时证明 **LK 的 kernel handoff 没问题**，主线 Linux 的 33.5 s 复位是内核内部卡住。
- **UFS 已打通**（p142）：多遍加载 + 黑名单绕过，`/dev/sdc` 可见 96 个分区。
- **自编内核已能进 `primary_entry` 并执行 C 代码**，但死在 `start_kernel` 之前，
  控制台无任何 printk 输出。
- 卡点特征：A 槽 `pstore` 会在约 100 秒内被自己的 console 环写满整圈覆盖，
  A 槽也没有 `/dev/mem`、`/proc/kcore`，读回通道本身是难题。
- 目前用**与设备同版本（6.6.118）的 GKI 树**编译 `daliprobe.ko` 建立读回通道
  （`ksud insmod` 可用；vermagic 必须与 A 槽一致，故不能用 7.3 树编的模块）。

详细时间线见根目录 `notes_*.md` 与 `kernel/docs/`；
UEFI 侧的硬件契约（FD/栈/GIC/帧缓冲/按键/看门狗地址）见 `notes_uefi_dali_research.md`。

---

## 目录

```
kernel/          内核侧：上游 patch 脚本、dts、initramfs、boot.img 打包
  patch-*.py     stepmark / 面包屑 / 异常向量探针等补丁生成器
  mkboot.py      MTK boot.img 打包（gzip 内核 + ramdisk）
  mk_initboot.py init_boot 打包
  initramfs/     最小 init 与 busybox rootfs
  docs/          技术笔记
bootshim/        aarch64 裸机 BootShim（EL1 接手 → 搬内核 → 跳转）
kmod/            daliprobe：ioremap 读物理内存的探针模块源码
images/         分区镜像存档（xz 压缩，附 MD5SUMS）+ UEFI 引导镜像/实拍
uefi/           UEFI 引导镜像打包（pack_boot.py）+ 原厂 boot v4 头模板
notes_uefi_*    UEFI 跑通记录与 localhosts-A 调研纪要
_bundle/        原始日志、vendor ramdisk 析出物、内核 config
.github/        CI：构建、打包、校验
```

---

## 构建

两条独立的构建线：

| Workflow | 用途 | 产物 |
|---|---|---|
| `build-mainline.yml` | 主线 linux-7.3（`liudaoziwa/mainline-mt6991`） | `Image` / `Image.gz` + `daliprobe.ko` |
| `build-kernel.yml` | GKI 6.6.118（ACK `android15-6.6.118_r00`，Kleaf） | `Image` + AnyKernel3 包 |
| `build-uefi.yml` | UEFI-Dali（Project Mu / Silicium） | `Mu-dali.bin`（64 MiB FV）+ `UniXNU-dali-uefi-boot.img` |

都是 `workflow_dispatch`，在 Actions 页手动触发。

主线构建流程：clone 上游 → 应用 `kernel/patch-*.py` → 注入 dts → `make` → 上传 `Image`。

UEFI 构建流程：`setup_env.sh` → `DeviceBuild.py --setup/--update`（stuart，装 `mu_nasm` 等 ExtDep）
→ payload 三步 → `build_uefi.py` → `uefi/pack_boot.py` 打包。
`pack_boot.py` 等价复刻官方 `tools/dali/package.py` 的镜像封装，但不需要离线备份：

```
clang -DFD_BASE=0xc1000000 -DFD_SIZE=0x4000000 BootShim/DaliShim.S → shim(4096 B)
raw = shim + SILICIUM_UEFI.fd(64 MiB) → lz4 -l → 套原厂 boot v4 头 → 4 KiB 对齐
```
CCache 缓存在 `.github/workflows/build-mainline.yml` 里配好，第二次起明显变快。

---

## 关键结论（踩坑总结）

1. **`fastboot boot` 被移除**，只能刷分区。
2. **内核必须 gzip 压缩**，裸 `Image` 会让 LK panic（`No magic number of compression is found!`）。
3. **A/B 槽的 LK 不是同一份**：`lk_b` 是新版安全库，`oem chkmtklks/setmtklks` 已不存在。
4. **B 槽没有 system**：`super` 里只有 `_a` 的逻辑分区。
5. **AVB**：解锁态下哈希不匹配报错放行；但 `vbmeta` 必须是原厂签名，否则
   `OK_NOT_SIGNED` → 屏幕显示 "the system has been destroyed"（实际是 `logo` 分区的图片）。
6. **ramdisk 来源**：内核收到的 initrd = `vendor_boot_*` 的 ramdisk + `init_boot_*` 的 ramdisk，
   **只解包第一个**。要注入自己的 init 必须合并进 `vendor_boot_*`。
7. **面板是 DSI command 模式 + DSC**，`CONFIG_FB=n`、`CONFIG_VT=n`，没有文字控制台。
8. **Watchdog**：往 `0x1C010008` 写 `0x1971` 踢狗（已验证）。
9. **`pstore` 不可靠**：A 槽的 console 环 2 MB 大约 100 秒写满一圈，
   上一次启动留下的探针数据会被覆盖，回 A 槽后必须尽快读。
10. **UEFI 镜像不能用 gzip**：dali 的固件必须是 **boot v4 + legacy LZ4 + `DaliShim.S`**
    （shim 负责把 LK 的 FDT 留在 x0 并跳到 `0xc1000000`），与 Linux 内核的 gzip 要求相反。
11. **LK 的 kernel handoff 是好的**：UEFI 走同一条路能起来，所以主线卡点在内核，不在 bootloader。
12. **原样重建 `vendor_boot_b` 会被 LK 拒绝**（`invalid boot image header`），
    只能原地替换 ramdisk 区域，其余字节保持不变。

---

## 免责声明

本仓库记录的是在一台**已解锁、已自行承担风险**的个人设备上的实验。
照做可能变砖、丢数据、失去保修。自行判断，后果自负。
