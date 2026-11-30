#include <stdint.h>
#include "telemetry.h"

/* ramoops console 区：/proc/cmdline 里 mem_address=0xaec00000, console_size=0x200000。
 * 直接写纯文本，Android 起来后 strings /sys/fs/pstore/console-ramoops-0 即可读到。 */
#define TM_BASE   0xaec00000UL
#define TM_CUR    (TM_BASE + 0x1FF000UL)   /* 尾部最后 4KB，开机早期不易被覆盖 */

static volatile char *g_p = (volatile char *)TM_CUR;

void tm_log(const char *s)
{
    if (g_p < (volatile char *)TM_CUR) g_p = (volatile char *)TM_CUR;
    if (g_p > (volatile char *)(TM_BASE + 0x200000UL - 8)) return;
    *g_p++ = 'D';
    *g_p++ = ':';
    *g_p++ = ' ';
    while (*s) *g_p++ = *s++;
    *(volatile char *)TM_CUR = 0; /* 让起点保持可读 */
}

void tm_hex(uint64_t v)
{
    static const char hx[] = "0123456789abcdef";
    char buf[19];
    buf[0] = '0'; buf[1] = 'x';
    for (int i = 0; i < 16; i++) buf[2 + i] = hx[(v >> (60 - i * 4)) & 0xf];
    buf[18] = 0;
    if (g_p > (volatile char *)(TM_BASE + 0x200000UL - 32)) return;
    for (int i = 0; buf[i]; i++) *g_p++ = buf[i];
}

/* arm64 Image 头（含 EFI stub）：
 *   +0x00  ccmp x18,#0,#0xd,pl  -> 编码 0xfa405a4d，字节即 "MZ@\xfa"
 *   +0x04  b primary_entry
 * 所以合法入口就是 offset 0：ccmp 无害，顺延执行到 +4 的分支。
 * （实测 +4 处为 b，目标 = base+0xCE1068，落在镜像内） */
uint64_t kernel_entry(uint64_t base)
{
    const uint8_t *k = (const uint8_t *)base;
    if (k[0] != 'M' || k[1] != 'Z') return base;      /* 非 EFI-stub 镜像 */
    uint32_t w = *(const uint32_t *)(k + 4);
    if ((w >> 26) != 0x05) return base;               /* +4 不是 b 就走 base */
    return base;
}
