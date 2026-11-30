/* SPDX-License-Identifier: GPL-2.0 */
/*
 * MTK 私有 vendor hook 声明。
 * 这些 tracepoint 在 MTK BSP 树里定义, 被 vendor_boot 的 .ko 引用
 * (node_cache.ko 等)。纯 ACK 树没有 -> 模块加载失败 -> 卡 logo。
 * 这里只补声明(空回调), 语义是"钩子存在但无人注册"。
 */
#undef TRACE_SYSTEM
#define TRACE_SYSTEM mtk_compat

#define TRACE_INCLUDE_PATH trace/hooks

#if !defined(_TRACE_HOOK_MTK_COMPAT_H) || defined(TRACE_HEADER_MULTI_READ)
#define _TRACE_HOOK_MTK_COMPAT_H

#include <trace/hooks/vendor_hooks.h>

DECLARE_HOOK(android_vh_put_super,
	TP_PROTO(void *sb),
	TP_ARGS(sb))

DECLARE_HOOK(android_vh_remove_mapping,
	TP_PROTO(void *arg1, void *arg2),
	TP_ARGS(arg1, arg2))

DECLARE_HOOK(android_vh_remove_mapping_failed,
	TP_PROTO(void *arg1, void *arg2),
	TP_ARGS(arg1, arg2))

DECLARE_HOOK(android_vh_filemap_get_folio_end,
	TP_PROTO(void *arg1, void *arg2),
	TP_ARGS(arg1, arg2))

DECLARE_HOOK(android_vh_page_cache_ra_order_bypass,
	TP_PROTO(void *arg1, void *arg2),
	TP_ARGS(arg1, arg2))

#endif /* _TRACE_HOOK_MTK_COMPAT_H */

/* This part must be outside protection */
#include <trace/define_trace.h>
