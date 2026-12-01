# 进度与决策记录

## 2026-11-29

### 已确认（实机）
- `/dev/kvm` 存在（10,232，`kvm_device`），但 `kvm-arm.mode` 同时出现 `protected` 与 `nvhe`，普通 VM 能否创建**未验证**，暂搁置。
- hypervisor = `mediatek,geniezone-hyp`，EL2 被占，模块 `pkvm_mgmt/pkvm_smmu/pkvm_tmem/pkvm_mkp`。
- 内核 `6.6.118-android15`，GKI。
- 原厂 `boot_b` 已从设备导出：md5 `6c7640b978282acde08ab63907bc603f`（与交接一致）。
- Shizuku（root）可用，`uid=0 context=u:r:ksu:s0`，可执行特权命令、读写 `/data/media/0`。

### 文档修正
- `bootshim_plan.md`：所有 `flash boot_a` → `boot_b`；补硬约束；pstore 路线标注为已废弃（改用计时通道）。
- 待确认三件事：喂狗 ✅、CurrentEL=EL1 ✅、DTB magic ⬜（BootShim 内做校验 + 兜底）。

### Phase 0 产物
- `bootshim/` 源码 + `.github/workflows/build.yml`，已推送 commit `b5e50fb`，CI 成功。
- `artifacts/boot_b_p0.img`：以原厂 boot_b 为模板，kernel = gzip(372 B shim)，md5 `19f191b9b6f12a33165c8ef7e87cd6c5`。

### 待办
1. B 槽 `unbootable`：需改 misc boot_ctrl（`slotctl.py`），否则 LK 不尝试。
2. 刷 `boot_b_p0.img` → 观察复位周期是否 >110 s。
3. 通过后进 Phase 1：决定走最小 edk2 还是 shim 直接跳内嵌内核。

## 硬约束（不变）
- `boot_a` 及 A 槽一切分区禁止写入。
- `lk_a` / `lk_b` 禁止写入（`lk_b` 建议恢复原厂）。
- 写入前先备份到挂载目录 `dali-k80-uefi/backup/`。

## 2026-11-29 23:40 P0 实机验证成功 ✅
- 刷 misc(b:prio15,retry1) + boot_b shim，重启后 B 槽驻留约 100 s 才回退
- 证据：expdb `metadata.slot_info[0].retry = 1, 0`（LK 确实尝试过）；用户观测复位周期 ~100 s
- 结论：LK 跳转到载荷、代码在 EL1 执行、喂狗生效，三条全通
- 偏差：预期 130 s 实测 ~100 s → delay 用 cntfrq 假设偏大，P1 改读 CNTFRQ_EL0
- 现在 misc 已回 `_a`，B 槽 prio=0/unbootable，下次实验需重新刷 misc

## 2026-12-01 p58（绕过 ufshcd_core_init 黑名单）
- run 9（`ce50cae`，ufshcd_core_init → ufshcd_core_init_dali）**构建成功**。
- 产物 `images/boot_b_p58.img.xz` → md5 `59817394c3f40c8f30f1c765d87a905d`；以内核 gzip 15,507,867 B 塞进 p35 模板，vbmeta 仍在 `0x1088000` 原位。
- 自检全过：vermagic 对齐 stock、改名符号在、UTS 非 1970、无内建 initramfs（与 p35 同配置）。
- 待办：刷 `boot_b_p58` + `misc_b_try1` → 重启 → 读 pstore `DALI-MARK`，看 `16810000.ufshci` 有无 driver。
