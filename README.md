# Redmi K80 Ultra (dali / MT6991) — Linux 内核移植记录

在 **Redmi K80 Ultra**（代号 `dali`，MT6991，Android 17）上把主线 Linux 跑起来的完整过程：
自编内核、打包、刷写、卡点定位、以及所有失败的尝试。

仓库是**公开**的，正文说明与脚本开放，**设计笔记与调试细节已加密**（见下）。

---

## 文档加密说明

所有 `*.md.enc` 用 **AES-256-CBC / PBKDF2 / 300000 轮**加密：

```sh
KEY=$(cat docs_key.txt)          # 32 字节 hex，另存于私有仓库
printf '%s' "$KEY" | openssl enc -d -aes-256-cbc -pbkdf2 -iter 300000 \
  -in notes_progress.md.enc -out notes_progress.md -pass stdin
```

加密文件：

| 文件 | 内容 |
|---|---|
| `HANDOFF.md.enc` | 交接手册（从这里开始读） |
| `notes_mainline73_progress.md.enc` | 主线 7.3 移植全过程 |
| `notes_ufs_progress.md.enc` | UFS 打通记录 |
| `notes_rootfs_plan.md.enc` / `notes_rootfs_try.md.enc` | rootfs 方案与试错 |
| `notes_flash-runbook.md.enc` | 刷写操作手册 |
| `notes_progress.md.enc` | 早期进度 |
| `notes_handoff_20261206_night.md.enc` | 阶段性交接 |
| `kernel/docs/*.md.enc` | 内核侧技术笔记 |

仓库外的说明（本文件、`images/`、`kernel/`）保持明文。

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

- **UFS 已打通**（p142）：多遍加载 + 黑名单绕过，`/dev/sdc` 可见 96 个分区。
- **自编内核已能进 `primary_entry` 并执行 C 代码**，但死在 `start_kernel` 之前，
  控制台无任何 printk 输出。
- 卡点特征：A 槽 `pstore` 会在约 100 秒内被自己的 console 环写满整圈覆盖，
  A 槽也没有 `/dev/mem`、`/proc/kcore`，读回通道本身是难题。
- 目前用**与设备同版本（6.6.118）的 GKI 树**编译 `daliprobe.ko` 建立读回通道
  （`ksud insmod` 可用；vermagic 必须与 A 槽一致，故不能用 7.3 树编的模块）。

详细时间线在上面的加密文档里。

---

## 目录

```
kernel/          内核侧：上游 patch 脚本、dts、initramfs、boot.img 打包
  patch-*.py     stepmark / 面包屑 / 异常向量探针等补丁生成器
  mkboot.py      MTK boot.img 打包（gzip 内核 + ramdisk）
  mk_initboot.py init_boot 打包
  initramfs/     最小 init 与 busybox rootfs
  docs/          加密技术笔记
bootshim/        aarch64 裸机 BootShim（EL1 接手 → 搬内核 → 跳转）
kmod/            daliprobe：ioremap 读物理内存的探针模块源码
images/         分区镜像存档（xz 压缩，附 MD5SUMS）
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

都是 `workflow_dispatch`，在 Actions 页手动触发。

主线构建流程：clone 上游 → 应用 `kernel/patch-*.py` → 注入 dts → `make` → 上传 `Image`。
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
10. **原样重建 `vendor_boot_b` 会被 LK 拒绝**（`invalid boot image header`），
    只能原地替换 ramdisk 区域，其余字节保持不变。

---

## 免责声明

本仓库记录的是在一台**已解锁、已自行承担风险**的个人设备上的实验。
照做可能变砖、丢数据、失去保修。自行判断，后果自负。
