# 交接：dali-k80-uefi 现状（2026-12-01 12:40）

> ⚠️ 本文是 2026-12-01 的旧交接（UFS 阶段）。**当前 7.3 主线内核的完整交接手册见 [`notes_mainline73_progress.md`](notes_mainline73_progress.md)** —— 包含最新死点、探针用法、已排除的假设、下一步实验和全部操作命令。下面内容仅作历史参考。


## 目标
Redmi K80 Ultra（dali / mt6991 / MT6991，Android 17，KSU root），B 槽（`boot_b` + `init_boot_b` + `misc`）原生启动 Linux，A 槽 Android 保持可用。

## 硬约束（务必遵守）
- `lk_a` / `lk_b` 永不写。
- A 槽分区只读，禁止写入。
- `vbmeta_b` 保持签名版，不搬 vbmeta（内核必须 < 0x1088000 = 17.28MB，且必须 gzip 压缩，裸 Image 会让 LK panic "No magic number of compression"）。
- **任何 `dd` 写分区前必须单独获得用户明确同意**，一次也不行。
- **绝不主动 reboot**，测试重启由用户手动执行。
- 回复 ≤50 字，省钱模式。

## 已跑通的链路
1. 自编 gzip 内核（ACK 6.6.118 `android15-6.6.118_r00`，DroidSpaces sysvipc kABI patch）< 17.28MB → `boot_b`，vbmeta/hashtree 原位。
2. **真正生效的 ramdisk 是 `init_boot_b`**（boot ramdisk 与 vendor_boot 头改动都被 LK 忽略）。
3. `init_boot_b` ramdisk = 661KB busybox rootfs（`/init` 为 ash 脚本），以 PID1 运行成功。
4. vendor ramdisk 会被内核解包，`/lib/modules` 下 278 个 .ko 可用。
5. 日志通道 = `/sys/fs/pstore/console-ramoops-0`（su 可读，仅上一次冷启动有效），脚本用 `echo ... > /dev/kmsg` 打 `DALI-MARK:`。

## 近期关键结论（p50–p57）
- 模块加载：多遍 + 依赖顺序后，UFS/ISE 全套 .ko 全部 insmod 成功（`mtk-ise-mailbox` 提供 `ise_mailbox_request` 是早期卡点）。
- `mpbe_ufs_transfer_trace`、`ufs_mtk_rpmb_get_raw_dev` 的 Unknown symbol 只是加载中间态打印，最终成功。
- **真正卡点**：dmesg 有 `initcall ufshcd_core_init blacklisted`（LK 通过 bootconfig 注入 `kernel.initcall_blacklist`，cmdline 里看不到）。UFS 核心 initcall 被跳过 → `16810000.ufshci` 永远无 driver，`/dev/block` 空。`16800000.ufsphy` 已正常绑定 `ufs_mtk_phy`。
- 对策（已提交、已构建）：CI 里把 `drivers/ufs/core/ufshcd.c` 的 `ufshcd_core_init` 改名为 `ufshcd_core_init_dali`，绕过按名字匹配的黑名单。commit `ce50cae`，run 9 于 12:09 触发。

## p58（2026-12-01，镜像已入库，待刷写）
- run 9 = `ce50cae` 构建 **success**（12:09 触发，约 45 min）。
- `images/boot_b_p58.img.xz`，xz 解压后 md5 `59817394c3f40c8f30f1c765d87a905d`。
- 做法：以 p35 为模板 + 新内核 gzip（15,507,867 B，仍 < vbmeta `0x1088000`）；vbmeta/hashtree/footer 与 p35 逐字节相同，原位未搬。
- 自检：vermagic `6.6.118-android15-8-gf72a02f47f4b-abogki551678766-4k`；内核内 `ufshcd_core_init_dali` 在；UTS 不是 1970；无内建 initramfs（与 p35 配置一致，仍走 `init_boot_b` 的 p57 rootfs）。
- 未做：刷写（等用户同意）、真机验证。

## 仓库 / CI
- `https://github.com/gdkssm/dali-k80-uefi`（私有），本地 `/var/minis/workspace/dali-k80-uefi/src/repo`。
- workflow `build-kernel.yml`（run 标题 `b-on` / `b-off`），输入 `initramfs: on|off`。
- `kernel/mkboot.py`：`python3 kernel/mkboot.py <原厂boot_b> <Image> <out.img> [ramdisk]`。
- `kernel/initramfs/init`：rootfs 的 /init 脚本（同步维护）。
- 打包 init_boot_b 的本地脚本思路：读原厂 `init_boot_b_orig.img`，把 gzip ramdisk 写进 0x1000，改 header 的 ramdisk_size 字段。

## 分区状态
- 当前 `init_boot_b` = p57 `f4fd22bd34d1f4adc89a016fcf42ce18`
- `boot_b` = p35 `060fe15f256fe9a5938e5324750489d7`
- `misc` = 原厂 `bde14390…`（B 槽一次性尝试耗尽后自动回 A）；试验前写 `misc_b_try1.img` `0fc826b5aa2633a000a2466abceff922`
- 原厂：boot_b `6c7640b978282acde08ab63907bc603f`、vendor_boot_b `872d75bb280ce6c96f42878d6cb184b1`、init_boot_b `120e7d3e1ca84348531ad015dbe1c71a`

## 刷写命令模板
```
android-shizuku-cli exec "su -c 'cd /data/data/com.openminis.app/files/minis-global/shared/tmp && \
 dd if=init_boot_b_pNN.img of=/dev/block/by-name/init_boot_b bs=1M; \
 dd if=misc_b_try1.img of=/dev/block/by-name/misc bs=1M; sync; \
 md5sum /dev/block/by-name/init_boot_b'"
```
镜像须先放到宿主 `/data/data/com.openminis.app/files/minis-global/shared/tmp/`（PRoot 内的 `/var/minis` root 侧不可见）。

## 下一步
1. ~~等 `ce50cae` 构建完~~ → **已完成，p58 镜像见上**。剩：用户同意后刷 `boot_b_p58` + `misc_b_try1`，重启读 `DALI-MARK`，确认 `16810000.ufshci` 是否绑定 driver。
2. 若仍未绑定：查 phy link 是否成功（`ufs_mtk_phy` 已绑定，看 phy power_on 是否报错）、clock/power-domain 是否因最小 rootfs 缺失而未就绪。
3. UFS 通了以后：解析 GPT / 挂 `super`（dynamic partitions，需 dm-linear）或读 `userdata`。

## 附件
- 镜像存档（556MB，未上传）：`/var/minis/mounts/Minis/dali-k80-uefi/images/`
- 关键小文件：`kernel/initramfs/init`、`kernel/mkboot.py`、`kernel/docs/*.md`
