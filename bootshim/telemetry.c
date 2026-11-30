#include <stdint.h>
#include "telemetry.h"

/* ramoops console 区（cmdline: mem_address=0xaec00000 mem_size=0x410000
 * console_size=0x200000）。console 是最后一个 zone。 */
#define RAMOOPS_BASE   0xaec00000UL
#define RAMOOPS_SIZE   0x410000UL
#define CONSOLE_SIZE   0x200000UL
#define ZONE           (RAMOOPS_BASE + RAMOOPS_SIZE - CONSOLE_SIZE)

/* struct persistent_ram_buffer (LP64):
 *   offset 0  u32 sig = 0x43415d53
 *   offset 4  atomic_t start   (data 中的有效起点/写指针)
 *   offset 8  size_t  size     (有效字节数)
 *   offset 16 char data[]      ← 内核读数据的位置
 * 之前把 data 放在 +32、把 size 当成写指针，内核读不到，故无日志。 */
#define PERSISTENT_RAM_SIG 0x43415d53U
#define HDR_SIZE       16U

static volatile uint8_t  *g_data = (volatile uint8_t  *)(ZONE + HDR_SIZE);
static volatile uint32_t *g_start = (volatile uint32_t *)(ZONE + 4);
static volatile uint32_t *g_size = (volatile uint32_t *)(ZONE + 8);
static volatile uint32_t *g_sig  = (volatile uint32_t *)(ZONE + 0);

void tm_init(void)
{
    *g_start = 0;
    *g_size = 0;
    g_data[0] = 0;
    /* 先写长度再置签名：内核只认签名有效的 zone */
    *g_sig = PERSISTENT_RAM_SIG;
}

static void put(const char *s)
{
    while (*s) {
        uint32_t n = *g_size;
        if (n >= CONSOLE_SIZE - HDR_SIZE - 2) return;
        g_data[n++] = (uint8_t)*s++;
        g_data[n] = 0;
        *g_start = n;
        *g_size = n;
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

void tm_log(const char *s) { put(s); }

/* arm64 Image：offset 0 是 ccmp（字节恰为 'MZ'），+4 为 b primary_entry */
uint64_t kernel_entry(uint64_t base) { return base; }
