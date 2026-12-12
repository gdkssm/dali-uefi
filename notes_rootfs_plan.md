# B 槽 rootfs 落盘方案（2026-12-04）

## 0. 先说结论

**不能用 /data 当 rootfs**（除非拿到 keymaster 密钥）：

- `/data` 是 f2fs，卷本身明文，但 **FBE v2 文件级加密**（inlinecrypt）：每个文件内容 aes-256-xts、文件名 aes-256-cts，policy 不存 xattr，只在内核 inode 里。
- 密钥由 keymaster（TEE/ISE）包裹，存在 `/metadata/vold/metadata_encryption`。
- B 槽跑的是裸 Linux，没有 keymaster、没有 vold，**拿不到密钥，读出来全是密文**。
- 想让 B 槽也走 TEE 取密钥，需要整套 MTK TEE（tinysys/ise/trustonic 全栈），比 UFS 依赖链还深，不划算。

所以 rootfs 必须放在**未加密的区域**。下面三个方案按推荐度排序。

---

## 方案 A（推荐，长期）：super 里的空闲逻辑分区

`super` = 11 811 160 064 字节（约 11 GB），dynamic partitions 容器，**不加密**。

- 现状：super 里已有 system/vendor/product/system_ext/odm 等逻辑分区，但总容量远小于 11 GB，剩余空间可观。
- 在 A 槽（Android 下）用 `lpdump` 确认空闲 extent：
  ```
  su -c lpdump /dev/block/by-name/super | head -60
  ```
- 新增一个只读分区 `daliroot`（约 1–4 GB，够放 Alpine/Debian rootfs）：
  - 走 fastbootd：`fastboot delete-logical-partition daliroot` / `fastboot create-logical-partition daliroot <size>` / `fastboot flash daliroot rootfs.img`
  - 或离线用 `lpmake` 重建 super（风险高，需要完整分区表，不推荐手动做）。
- B 槽 init 里怎么挂：
  1. 读 super 的 liblp metadata（offset 4096 是 geometry，8192 起是 metadata），找到 `daliroot` 的起始 sector 与长度；
  2. `busybox losetup -o $((first_sector*512)) /dev/loop0 /dev/block/sdX`
  3. `mount -t erofs /dev/loop0 /newroot`（erofs 只读，最省内存；ext4 也行）
- 优点：容量大、不占 boot 分区、与内核镜像互不干扰。
- 缺点：**Android OTA / 恢复出厂会重排 super**，分区会消失，需要重做。

---

## 方案 B（推荐，验证阶段最省事）：boot_b 分区尾部空闲区

`boot_b` = 67 108 864 字节（64 MB）；我们的内核镜像只占约 14.86 MB（`kernel_sz=0x00e2a988`），
从 0x1000 开始到约 0xE3_xxxx，**尾部约 49 MB 完全空闲**，LK 不校验这段（AVB 只覆盖 boot image 本身长度）。

- 放 rootfs：把 ext4/erofs 镜像写到 `boot_b` 的 **offset 16 MB** 处（`0x1000000`），
  大小 ≤ 32 MB 最稳（16 + 32 = 48 MB < 64 MB）。
  ```
  # A 槽：制镜像（rootdir 为 rootfs 目录树）
  mkfs.ext4 -q -b 4096 -O ^has_journal,^resize_inode -d rootdir rootfs.img 32M
  # 写入（只写 16MB 之后，前 16MB 内核不动）
  dd if=rootfs.img of=/dev/block/by-name/boot_b bs=1M seek=16 conv=notrunc
  ```
- B 槽 init 里挂：
  ```
  busybox losetup -o 16777216 /dev/loop0 /dev/block/by-name/boot_b
  busybox mount -t ext4 /dev/loop0 /newroot
  ```
  （或不用 loop：`echo "0 65536 linear /dev/sdX <boot_b_start+32768>" | dmsetup create daliroot`，但 initramfs 里没有 dmsetup，loop 更简单）
- 优点：不需要新增分区、不需要 super、刷写快、完全可自助。
- 缺点：
  - 容量只有 ~32 MB（放 busybox + 少量工具足够；放完整 Debian 不够）；
  - **以后刷 boot_b 必须 `dd conv=notrunc` 只写前 16 MB**，或刷完再把 rootfs 补回去（这点写进 runbook）；
  - `boot_b` 被 Android OTA 整块覆盖时 rootfs 丢失（可接受，OTA 重建即可）。

---

## 方案 D（用户提出）：rootfs 直接放 /data

原始想法：在 A 槽 Android 下把 rootfs 目录/镜像放进 `/data/dali/`（已建 `/data/dali/t.txt` 作验证点），
B 槽起来后 `mount` 或 `losetup` 这个文件当根。

**阻塞点（已实测确认，不只一条）**：

1. **文件级加密（FBE v2）**：f2fs 卷明文，但每个文件的内容是 aes-256-xts 密文、文件名 aes-256-cts；
   policy 不写 xattr，只在内核 inode 里。B 槽裸 Linux 读 `/data/dali/rootfs.img` 得到的是密文镜像。
2. **块级加密（更硬的墙，2026-12-04 补测）**：直接 `dd if=/dev/block/by-name/userdata bs=4096 count=1`
   取 f2fs superblock（应在偏移 1024，magic `0xF2F52010`），实测读出 `0xb75d9db9` 等乱码
   → `/data` 外面还套了一层 **metadata encryption（dm-default-key）**，整盘在块层就已加密。
   所以连"借 userdata 分区尾部空闲块绕开文件系统"这条路也一起被堵死（整分区都是密文）。
3. 拿密钥要 keymaster：密钥经 keymaster 包裹存 `/metadata/vold/metadata_encryption`，
   而 keymaster 依赖 TEE（tinysys/ise/mtk-ise-mailbox…），和 UFS 是同一个依赖域，鸡生蛋。

**方案变成可行的前提（任一）**：

- A 槽 `format data` 并改 fstab 关闭 `metadata encryption`/FBE（等于重装系统、清空用户数据），此后
  `/data` 是明文 f2fs，B 槽可正常 mount。风险大，且会破坏现有 Android。
- 或者 B 槽把整套 MTK TEE 跑起来拿 keymaster 密钥（工作量远大于 UFS 本身，不建议）。
- 或者 Android 侧提供一个"导出明文到未加密分区"的通道（见下方 D′）。

**方案 D′（把用户思路变成可执行版）**：`/data` 只当**暂存区（staging）**，落盘到明文区。
在 A 槽 Android（有 root、能读 /data 明文）里：

```sh
# A 槽: 打包 rootfs 并写入未加密分区（示例用 boot_b 尾部空闲区，见方案 B）
tar -C /data/dali/rootfs -cf - . | gzip -9 > /data/dali/rootfs.tgz      # 暂存
# 用 dd 把镜像写到 boot_b@16MB / 或 super 的新逻辑分区（明文区）
```

B 槽只从明文区读，完全不碰 /data 的密文。这条路保留了用户方案的所有便利（大容量、随时改 rootfs），
只是"最终落点"必须换成明文分区。

---

## 方案 C（备选）：USB OTG 存储

- 6.6 内核 `CONFIG_USB_STORAGE=y`，且有 `CONFIG_SCSI`，理论上可用 U 盘当 rootfs。
- 但 `initcall_blacklist=ufshcd_core_init` 只禁 UFS，不影响 USB；缺点是插拔依赖、供电、以及要先有 SCSI 核心（同为模块或内建）。
- 适合作“应急 shell”，不适合日常。

---

## 与 UFS 的关系（关键）

三个方案**都必须等 UFS 起来**才能读块设备（`/sys/class/block` 里目前只有 `zram0`）。
所以顺序不可颠倒：

1. 先解决 p131 的 UFS 模块依赖链（见 `notes_ufs_progress.md`）；
2. UFS 出 `/dev/block/sd*` 后，才谈 rootfs 落盘。

已经验证可用、不依赖 UFS 的通道：`init_boot_b` 的 ramdisk（当前 rootfs ~660 KB busybox），
可作为最终 rescue / stage-1，用来挂真正的 rootfs 并 `switch_root`。

---

## 建议的最终形态

```
[init_boot_b ramdisk]  660KB busybox，stage-1
        │  insmod UFS 依赖链 → 拿到 sdX
        ▼
[boot_b@16MB]  32MB ext4/erofs，stage-2 最小系统（busybox + dropbear + 工具）
        │  switch_root
        ▼
[super/daliroot]  可选，1-4GB 完整发行版（后期）
```

先做 B（32 MB），跑通再上 A（super）。
