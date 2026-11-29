# Redmi K80 Ultra (dali / MT6991) — Linux / UEFI 双系统研究记录

本仓库记录在一台 **Redmi K80 Ultra（代号 dali，MT6991，Android 17 / CP2A.260605.016）** 上尝试
"Android + 自研 Linux/UEFI" 双启动的完整过程、脚本、日志与结论。

## 设备与当前状态（2026-11-29）

| 项 | 值 |
|---|---|
| 设备 | Redmi K80 Ultra，`dali`，MT6991 |
| 系统 | `CP2A.260605.016`，A/B 双槽，当前槽 `_a` |
| Bootloader | 已通过第三方工具解锁（基于 `oem setmtklks` token），`fastboot getvar unlocked: yes` |
| Root | KernelSU（在 `init_boot_a`） |
| `/data` | 480 GB，加密（dm-default-key），完好 |

## 关键结论（踩坑总结）

1. **`fastboot boot` / `fastboot oem` 被移除**，只能用分区刷写。
2. **内核必须 gzip 压缩**；裸 arm64 `Image` 或自制 LZ4-legacy 会让 LK panic：
   `No magic number of compression is found!` → `SYSTEM_RESET2 with BL33 crash`。
3. **A/B 槽的 LK 不是同一份**：`lk_a` 构建于 2026-04-20（含 `oem chkmtklks/setmtklks`），
   `lk_b` 构建于 2026-11-06（安全库重写、无上述命令）。切到 B 槽会加载 `lk_b`。
4. **B 槽没有 system**：`super` 里只有 `_a` 的逻辑分区，没有 `system_b`。
5. **AVB 行为**：
   - 解锁态（`img_auth_required = 0`）下 LK 对 boot 类哈希不匹配**报错放行**；
   - `vbmeta` 必须是**原厂签名**的：无签名 vbmeta 直接 `OK_NOT_SIGNED` → `logo_index=2`
     （即屏幕上那张 "the system has been destroyed" 图，实体是 `logo` 分区里的图片，不是文字）。
6. **ramdisk 的实际来源**（本仓库最重要的发现）：
   内核收到的 initrd = `[vendor_boot_* 的 ramdisk][init_boot_* 的 ramdisk]`，
   **内核只解包第一个**。因此：
   - 放进 `boot_*` 的 ramdisk 会被 LK 直接忽略；
   - 放进 `init_boot_*` 的 initramfs 虽然会被拼接，但排在 vendor ramdisk 之后，**永远不被解包**；
   - 想注入自己的 init，**必须合并进 `vendor_boot_*` 的 ramdisk**。
7. 面板是 DSI command 模式 + DSC，`CONFIG_FB=n`、`CONFIG_VT=n`，**无法做文字控制台**，
   所有"往显存画字"的方案都看不到。
8. Watchdog：`/proc/device-tree/watchdog@1c010000`，踢狗 = 往 `0x1C010008` 写 `0x1971`（已验证）。
9. `pstore`/`ramoops` 在正常启动时 `/sys/fs/pstore` 为空，但 **panik 记录会留在
   `dmesg-ramoops-0`**，是排查自定义内核启动失败最有效的手段。

## 目录

- `probe/` — 所有脚本与文档
  - `findings.md` — 阶段性结论汇总
  - `bootshim_plan.md` — BootShim（aarch64 裸机）设计
  - `mkboot2.py` — MTK boot.img 打包（gzip 内核 + ramdisk）
  - `slotctl.py` — MTK `boot_ctrl`（misc 偏移 `0x800`）解析/写入
  - `build_initramfs.py` / `build_mini_initramfs.sh` — initramfs 构建
  - `push_to_github.py` — 本仓库的自动上传脚本
- `logs/` — 内核控制台、panic 记录、`config.gz` 等
- `linux/` — initramfs 构建原料与脚本

## 2026-11-29 晚：B 槽注入实验结论

### 硬约束（新增）

- **A 槽只做 Android，禁止任何实验写入**。所有实验只碰 `boot_b` / `init_boot_b` / `vendor_boot_b` / `vbmeta_b`。
- **`lk_a` / `lk_b` 一律不写**（当晚有一次经用户明确授权把 `lk_b` 写成 `lk_a` 的代码，之后应恢复原样）。

### 已证实

1. 只要**保持镜像布局**，LK 会加载并跳转自定义内核：
   `kernel_sz=0x01082c34` → `decompress kernel image...` → `lk finished --> jump to linux kernel 64Bit`。
2. AVB 对哈希不匹配**容忍**（`avb_ret = 0`），卡人的不是哈希而是镜像结构。
3. **整镜像重建 `vendor_boot_b` 会被 LK 拒绝**（`load_bootinfo_from_hdr:79: invalid boot image header`）；
   **原地替换 ramdisk 区域**（其余字节与 footer 保持不变）则可以通过。
4. 内核最终执行的仍是 **Android 的 init**（`init: init first stage started!`），
   我们追加到 `init_boot_b` ramdisk 里的 `/init` 没有被采用。
5. 槽 B 的 Android init 会因 `partition(s) not found ... super, vbmeta_b` 而 panic —— B 槽本质上没有可用 system。
6. 我们的 cpio 生成器曾有对齐 bug（应按 `110 + namesize` 对齐），已修复。

### 结论

**initramfs 路线在 B 槽不可行**。B 槽没有 system，内核的 init 又被 Android ramdisk 占用。

### 下一步：裸机 BootShim（B 槽）

已被验证可行的事实：LK 会把 boot 分区内容当作内核加载并**直接跳转执行**（早期 gzip 探针即如此）。

因此把 **BootShim（aarch64 裸机载荷）** 放进 `boot_b`：

1. EL1 接手、踢看门狗（`*(u32*)0x1C010008 = 0x1971`）；
2. 把自己搬到安全地址（避免与内核目标地址 `0x80080000` 冲突）；
3. 把内嵌的 Linux `Image`（约 37 MB）搬到 `0x80080000`；
4. 修补 FDT `/chosen` 的 `linux,initrd-start/end` 指向内嵌 initramfs；
5. 原样传递 LK 已准备好的 DTB（`x0`），跳转内核入口。

不依赖 `system_b`、不依赖 Android 的 initramfs，只需要"LK 跳转执行"这一个行为。

