# dali (MT6991) BootShim / UEFI 适配方案

基于 2026-11-28 实机实测结论编写。配套：[findings.md](findings.md)

---

## 0. 已被实测钉死的约束

| 约束 | 数值/事实 | 影响 |
|---|---|---|
| LK 会跳转任意 arm64 Image | **载荷必须 gzip 压缩**；裸 Image / LZ4 流会 panic，gzip 版 `decompress_kernel takes 5 ms` 后跳转 | **BootShim 路线成立** |
| `fastboot boot` | 被禁（`unknown command`） | 只能走 `flash boot_*` |
| 看门狗 | `0x1C010000`，timeout **31 s** | 裸载荷 31 s 必死，**必须喂狗** |
| 面板 | `o12_42_02_0a_dsc_cmd`，DSI **command mode** + DSC | 改显存不刷新，**GOP 直连不可行** |
| EL2 | GZ（pKVM）在 LK 阶段已占（`gz_a` 32 MB） | UEFI 走 EL1；WoA 需先解决 GZ |
| fb | `0xFC990000`，56.9 MB（`mblock-15-framebuffer`） | 仅作参考，command mode 下不可直接显示 |
| AVB | `img_auth_required=0`（orange） | 改 boot 分区只报 hash 错、不拦启动 |

> 打包流程（已验证）：`Image` → `gzip -9` → `python mkboot2.py newsys_boot.img Image.gz out.img` → `fastboot flash boot_b out.img`。
>
> ⚠️ **目标槽只能是 `boot_b`**。`boot_a` 承载当前 Android 系统，**禁止任何实验写入**（硬约束，2026-11-29）。本文档早期版本中的 `flash boot_a` 已全部改正。

---

## 1. BootShim 接管时序

入口是一段裸 arm64 代码（伪装成 Linux Image，`ARM\x64` 头，`image_size=0x100000`）。

```
_start:
  1. 保存 x0（DTB 物理地址），校验 FDT magic 0xD00DFEED
  2. mrs CurrentEL —— 已实测为 **EL1**，无需 EL2→EL1 降级
  3. 设立栈：载荷尾部预留 64 KiB（image_size 内），sp = end - 16
  4. **立刻喂一次狗**（31 s 窗口，越早越好）：`*(u32*)0x1C010008 = 0x1971`
  5. 建 MMU 恒等映射（可选；也可保持 MMU off 交给 UEFI 自己开）
  6. 初始化日志通道（见 §3），写 banner：EL / DTB / WDT 状态
  7. 跳 edk2 Sec 入口：x0 = DTB 物理地址
```

关键细节：

- **x0 就是 DTB**：arm64 启动协议要求，LK 会传。务必先验 magic，无效则用固定地址兜底。
- **`CurrentEL` 必须在入口第一时刻读**，后面的代码可能改变它。
- **栈要落在已加载的 1 MiB 内**（image_size 之内），不要用 0x80000 text_offset 之外的地址。
- **不要在入口信任 `text_offset`**：LK 实测接受 `text_offset=0` 且从镜像头 code0 跳转。

---

## 2. 看门狗（第一优先级）

```
节点: /proc/device-tree/watchdog@1c010000
compatible: mediatek,mt6991-wdt, mediatek,mt6589-wdt, syscon, simple-mfd
reg: 0x1C010000  size 0x1000
内核日志: mtk-wdt 1c010000.watchdog: Watchdog enabled (timeout=31 sec, nowayout=0)
         [wdtk] kick watchdog
```

MT6589 兼容布局（`drivers/watchdog/mtk_wdt.c`）：

| 偏移 | 名称 | 说明 |
|---|---|---|
| `0x00` | WDT_MODE | bit0 = enable |
| `0x04` | WDT_LENGTH | 超时长度 |
| `0x08` | **WDT_RESTART** | 写 `0x1971` 喂狗 |
| `0x14` | WDT_SWRST | 软复位（另一个 key） |

BootShim 做法（推荐）：**周期喂狗**而非关狗（关狗要写 MODE，可能需 key，且掉电异常时无保护）：

```
每 ≤ 20 s 写一次: *(u32*)(0x1C010008) = 0x1971;
```

> ⚠️ **待实机确认**：`0x08 / 0x1971` 来自 `mt6589-wdt` 兼容布局（DT compatible 含 `mediatek,mt6589-wdt`），是**推断而非实测**。
> v6 探针错用了 `0x10007008`（MTK 老 TOPRGU 基址）所以从未验证过该偏移。设备无 `/dev/mem`，无法直接读寄存器核对。
> 确认方法：BootShim 喂狗 + 死循环，若设备存活 > 2 分钟即成立。

---

## 3. 输出通道（“看不见”怎么调试）

UART 基本堵死：cmdline 有 `mtk_printk_ctrl.disable_uart=1`，且无外露调试口。按可行性排序：

| 方案 | 原理 | 工作量 | 可行性 |
|---|---|---|---|
| **pstore / ramoops** | ~~直接往 `ramoops.mem_address=0xaec00000` 写记录~~ | — | **❌ 已实测不可用**（findings §3.6：正常启动 `/sys/fs/pstore` 恒空，v7/v9 两种格式写入均无输出） |
| **计时通道** | 按驻留时间编码信息（每轮喂狗 ~6 s），看复位周期反推 | 低 | **✅ 已验证**（v9/v10 成功测出喂狗与 EL） |
| dbg-error-flag | DT 有 `dbg-error-flag`，内核按 `wdt-status-offset(0x88)` 读某块 RAM，可能可被 `/sys` 读出 | 低～中（需先定位这块 RAM 的物理地址） | 待查，若成立成本最低 |
| USB 串口 | UEFI 的 UsbSerialDxe + MT6991 USB 控制器驱动 | 大（2–3 周） | 中 |
| 面板 | 见 §4 | 大 | 低 |

**建议**：Phase 0 用**计时通道**（已验证），pstore 路线作废。跨重启的持久证据后续只能靠 USB 串口或显示。

---

## 4. 上屏方案对比

| 方案 | 内容 | 工作量 | 成功率 | 结论 |
|---|---|---|---|---|
| **A. 移植 LK 显示栈** | 把 DSI command-mode + DSC 编码 + OVL 配置搬进 UEFI，GOP 每次刷新后主动推帧 | 3–6 周 | 中 | 唯一能“真正看到 UEFI 界面”的路 |
| B. 复用 LK 最后一帧 | LK 画完 logo 后不刷新，UEFI 只改内存 | 1 天 | — | 无法刷新，GOP 无意义，只能当静态背景 |
| **C. Type-C DP alt mode** | 走 USB-C 外接显示器 | 4–8 周 | 低（MT6991 是否支持 DP alt mode 未知） | 需要 USB3+PD+DP 三套驱动 |
| **D. headless** | 不做本地显示，靠计时通道 + 从 UFS 启动 Linux | 1 周 | **高** | 最快拿到“UEFI 确实在跑”的实证 |
| E. lk2nd 式二级 loader | 在 UEFI 之前由二级 loader 复用 LK 显示栈画一屏 | 1–2 周 | 中 | 只能显示静态信息 |

**建议路线**：D 先跑通（拿到 UEFI Shell 能启动、能读内存的实证），A 作为并行攻坚项；C 在确认硬件支持前不投入。

---

## 5. 分阶段计划

### Phase 0（1 周）BootShim 骨架
- 入口：保存 x0、读 CurrentEL、建栈、喂狗
- **输出通道：pstore 已实测不可用（见 findings §3.6），改用计时通道（v9/v10 已验证）或后续 USB/显示方案**
- 验证：`fastboot flash boot_b` → 重启 → 观察复位周期（计时通道）
- 前置：B 槽若已被标 `unbootable`，必须先清除（见 §7），否则 LK 根本不尝试该槽
- **验收**：设备不再 31 s 复位，且计时通道读回 `EL=1`；DTB magic 校验通过（x0 有效性可由跳转成败间接确认）

### Phase 1（1–2 周）最小 edk2
- 以 `edk2-mtk` 的 BootShim + `MdePkg` 最小集为基座，适配 MT6991 入口与 DTB 传递
- DebugLib 重定向到计时通道 / USB 串口（pstore 不可用，不再作为选项）
- **验收**：UEFI Shell 能启动，`memmap` / `dmem` 可用

### Phase 2（并行）显示
- A 方案：从 `lk_a.img` 提取 panel 初始化序列与 DSC 配置（LK 里有 `o12_42_02_0a` 全套）
- 先做“点亮 + 一次性推一帧静态图”，再做 GOP 刷新

### Phase 3（2–4 周）UFS 4.x + 启动 Linux
- 复用 LK 已初始化的 UFS 控制器状态（内核 `initcall_blacklist=ufshcd_core_init` 说明控制器在 BL 阶段就绪）
- 实现 UEFI BlockIo → 读 ESP → 启动 Linux

---

## 6. 待实机确认的三件事（已确认两条）

1. ✅ **喂狗有效**（已验证）：`0x1971 → 0x1C010008`，v9 实测周期从 31 s 拉到 ~3.5 分钟。
2. ✅ **CurrentEL = EL1**（已验证）：v10 计时通道实测 25 s 档命中。
3. ⬜ **x0 是否有效 DTB**：唯一未确认项。BootShim 里做 magic 校验 + 固定地址兜底，无需额外探针。

⇒ Phase 0 三条约束已锁定，可直接开工。

---

## 7. 风险与纪律

- **只写 `boot_b`**：`boot_a` 是当前系统；除非必要不要动。B 槽失败会被 LK 标 `unbootable` 并自动回退 A。
- **`fastboot --set-active` 清不掉 `unbootable` 标志**（实测），B 槽用废后只能靠 `fastboot flash` 重写内容或改 `misc`（MTK 私有格式，风险高）。
- **A 槽被 `slot-successful` 标记后 LK 会无限重试**，不会自动进 fastboot —— 测试时务必准备好「电源 + 音量下」。
- 每次写入前后做 md5 回读，备份在 `backup/`。
