# kernel/ — 内核构建脚本与产物

本目录原来是「B 槽自编内核」的全部内容，现在承载**主线 Linux 7.3 的构建与调试脚本**。
实际编译在 GitHub Actions 里跑，本目录是输入 + 参考产物。

## 两条构建流水线

| Workflow | 内核 | 用途 |
|---|---|---|
| `.github/workflows/build-mainline.yml` | 主线 **linux-7.3**（上游 mt6991 移植 + `rmx6688.fragment`） | B 槽真正要跑的内核 |
| `.github/workflows/build-kernel.yml` | **ACK GKI 6.6.118_r00**（Kleaf/bazel，`--lto=none --notrim`） | 与设备 A 槽版本号对齐；用于编译可加载的内核模块 |

两条都可以手动 dispatch，`build-kernel.yml` 额外编出 `daliprobe.ko`（见 `kmod/`）。

## 关键点

- **必须忽略 LK 传进来的外部 initrd**：MTK LK 会把 boot 分区里的 Android ramdisk（~65 MB）
  交给内核，内核解包后覆盖内建 initramfs。`ignore_ext_initrd.py` 把 `initrd_start` 清零。
- **vbmeta 会被内核压掉**：内核 >17.3 MB 时越界覆盖 vbmeta，LK 就不启动内核。
  `mkboot.py` 会自动把 vbmeta 抬到内核之后。
- 7.3 的 config **只能**由 workflow 里的 `echo` 生成修改，
  `rmx6688.fragment` 不生效（早期踩过，见加密文档）。
- 编译日期在打包阶段等长改写（`build-kernel.yml` 里的 `fix_vermagic.py`），
  因为 Kleaf 硬编码 `SOURCE_DATE_EPOCH=0`。

## 常用脚本

| 脚本 | 作用 |
|---|---|
| `mkboot.py` | boot 分区重打包（--stock 用原厂头） |
| `mk_initboot.py` / `mkinitsboot.py` | init_boot 重打包 |
| `ignore_ext_initrd.py` | 内核源码补丁：丢弃外部 initrd |
| `patch-stepmark*.py` | 早期启动阶段性打点（不同轮次的地址/格式） |
| `patch-faultvec.py` | 裸异常向量探针，异常时记录 ESR/FAR |
| `patch-ladder2.py` | 阶梯式内存写入探针 |
| `dts/` | 设备树 |
| `initramfs/` | busybox rootfs（`init` 为静态编译入口） |
| `docs/` | 加密的技术笔记 |

## 参考

- `docs/bringup-notes.md.enc` — 上游打通过程
- `docs/NOTES_bootloop_rootcause.md.enc` — vbmeta 覆盖 / 符号 CRC
- `docs/NOTES_config_diff.md.enc` — config 差异
- `docs/NOTES_cyberkernel_diff.md.enc` — 与第三方内核的对比
- `docs/NOTES_flash_risks.md.enc` — 刷机风险

解密方法见仓库根 `README.md`。
