// SPDX-License-Identifier: GPL-2.0
/*
 * MTK 兼容导出: ACK 树缺失的 MTK 内建符号 (卡 logo / 开机 panic 根因)。
 * 只放 gateic 桩, 其余符号由下面两处负责:
 *   - LZ4_compress_default: lib/lz4 本来就有 EXPORT_SYMBOL, 只需进 whitelist
 *   - 5 个 vendor hook: drivers/android/vendor_hooks.c 里 EXPORT_TRACEPOINT_SYMBOL_GPL
 */
#include <linux/module.h>
#include <linux/export.h>

/*
 * 定义在 MTK BSP 树的显示驱动 (mtk_drm_gateic.c) 里并导出,
 * leds-mtk-disp.ko 加载时依赖它。桩: 返回 0 = 成功。
 * 注意: CONFIG_MODVERSIONS=y, 模块加载会比对符号 CRC, CRC 由参数
 * 类型签名算出, 所以原型必须和 MTK 源码逐字一致
 * (drivers/gpu/drm/panel/mtk_drm_gateic.c: int f(unsigned int level, char func)),
 * 少一个参数就会 "disagrees about version of symbol" (err -22)。
 */
int mtk_drm_gateic_set_backlight(unsigned int level, char func)
{
	(void)level;
	(void)func;
	return 0;
}
EXPORT_SYMBOL(mtk_drm_gateic_set_backlight);
