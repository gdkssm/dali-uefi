#include <stdint.h>
#include "telemetry.h"

/* ramoops console 区（/proc/cmdline）：
 *   mem_address=0xaec00000 mem_size=0x410000 console_size=0x200000
 * 布局：pmsg(0x200000) | ftrace(0x10000)？实际按 ram.c 顺序
 *   ftrace -> pmsg -> console，console 占据最后一个 console_size。
 *   这里直接从 mem_address 起算 console 子区不安全，用完整体但按
 *   "console 位于 mem_address + mem_size - console_size" 计算。
 *
 * persistent_ram zone 头（32 字节，未配 ECC 时）：
 *   u32 sig = 0x43415d53 ('S]AC'), u32 start, u32 size, 其余填充
 * 写入后 A 槽内核启动时 pstore 会把本区内容导出为
 *   /sys/fs/pstore/console-ramoops-1
 */
#define RAMOOPS_BASE   0xaec00000UL
#define RAMOOPS_SIZE   0x410000UL
#define CONSOLE_SIZE   0x200000UL
#define ZONE           (RAMOOPS_BASE + RAMOOPS_SIZE - CONSOLE_SIZE)

#define PERSISTENT_RAM_SIG 0x43415d53U
#define HDR_SIZE       32U

static volatile uint8_t *g_data = (volatile uint8_t *)(ZONE + HDR_SIZE);
static volatile uint32_t *g_len = (volatile uint32_t *)(ZONE + 8);

static void put(const char *s)
{
    while (*s) {
        uint32_t n = *g_len;
        if (n >= CONSOLE_SIZE - HDR_SIZE - 2) return;
        g_data[n++] = (uint8_t)*s++;
        g_data[n] = 0;
        *g_len = n;
    }
}

void tm_hex(uint64_t v)
{
    static const char hx[] = "0123456789abcdef";
    char buf[19];
    buf[0] = '0'; buf[1] = 'x';
    for (int i = 0; i < 16; i++) buf[2 + i] = hx[(v >> (60 - i * 4)) & 0xf];
    buf[18] = 0;
    put(buf);
}

void tm_init(void)
{
    volatile uint32_t *p = (volatile uint32_t *)ZONE;
    p[0] = PERSISTENT_RAM_SIG;
    p[1] = 0;            /* start */
    p[2] = 0;            /* size */
    for (int i = 3; i < 8; i++) p[i] = 0;
    g_data[0] = 0;
}

void tm_log(const char *s)
{
    put("DALI: ");
    put(s);
    put("\n");
}

/* arm64 Image 头（含 EFI stub）：
 *   +0x00  ccmp x18,#0,#0xd,pl  -> 0xfa405a4d，字节即 "MZ@\xfa"
 *   +0x04  b primary_entry
 * 合法入口是 offset 0：ccmp 无害，顺延执行到 +4 的分支。 */
uint64_t kernel_entry(uint64_t base)
{
    const uint8_t *k = (const uint8_t *)base;
    if (k[0] != 'M' || k[1] != 'Z') return base;
    uint32_t w = *(const uint32_t *)(k + 4);
    if ((w >> 26) != 0x05) return base;
    return base;
}
