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

/* EFI-stub 内核偏移 0 是 DOS 头，真实代码在 .text 节；取第一节 RVA。
 * 非 PE 镜像返回 0，调用方回退到 base。 */
uint64_t kernel_entry(uint64_t base)
{
    const uint8_t *k = (const uint8_t *)base;
    if (k[0] != 'M' || k[1] != 'Z') return base;
    uint32_t pe = *(const uint32_t *)(k + 0x3c);
    if (pe < 0x40 || pe > 0x1000) return base;
    if (k[pe] != 'P' || k[pe + 1] != 'E') return base;
    uint16_t nsec  = *(const uint16_t *)(k + pe + 6);
    uint16_t optsz = *(const uint16_t *)(k + pe + 20);
    if (!nsec) return base;
    uint32_t va = *(const uint32_t *)(k + pe + 24 + optsz + 8);
    if (va == 0 || va > 0x2000000UL) return base;
    return base + va;
}
