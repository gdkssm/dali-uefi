#include <stdint.h>
#include "fdt.h"
#include "telemetry.h"

#define WDT_BASE     0x1C010000UL
#define WDT_MAGIC    0x1971u   /* 写入 +0x08 触发重装 */
#define ADDR_A       0x80000000UL      /* 2 MB 对齐候选区 */
#define ADDR_B       0xA0000000UL
#define INITRD_OFF   0x04000000UL      /* 相对落点的 initrd 偏移 */
#define FDT_OFF      0x08000000UL      /* 相对落点的 FDT 偏移 */
#define FDT_MAX      0x100000UL

extern const uint8_t __kernel_start[], __kernel_end[];
extern const uint8_t __initrd_start[], __initrd_end[];
uintptr_t __slide __attribute__((section(".data"))) = 0;  /* start.S 写入 */

#define RUNTIME(p) ((const uint8_t *)((uintptr_t)(p) + __slide))

static inline void wdt_kick(void)
{
    volatile uint32_t *reg = (volatile uint32_t *)WDT_BASE;
    reg[2] = WDT_MAGIC;              /* 0x08 RESTART，仅重置计数，不碰超时 */
}

/* 关狗：清 MODE bit0。内核自己的 mtk_wdt 驱动稍后会按需重新使能。
 * 不做这一步的话，超时恒为 31 s（LENGTH 在 0x04，踢 RESTART 改不了），
 * 任何需要 >31 s 才接管的内核必被复位。 */
static inline void wdt_disable(void)
{
    volatile uint32_t *reg = (volatile uint32_t *)WDT_BASE;
    /* MODE 写保护：高 8 位必须是 0x22，否则写入被硬件丢弃。
     * 依据 preloader 自己的打印：mtk_wdt_mode_config tmp:22000134 */
    reg[0] = (reg[0] & ~1u) | 0x22000000u;
    reg[2] = WDT_MAGIC;
    __asm__ volatile("dsb sy; isb" ::: "memory");
}

static inline uint64_t rd_cntpct(void)
{
    uint64_t v; __asm__ volatile("isb; mrs %0, cntpct_el0" : "=r"(v)); return v;
}
static inline uint64_t rd_cntfrq(void)
{
    uint64_t v; __asm__ volatile("isb; mrs %0, cntfrq_el0" : "=r"(v)); return v;
}

static void delay_ms(uint32_t ms)
{
    uint64_t frq = rd_cntfrq();
    if (!frq || frq > 1000000000ULL) frq = 1000000ULL;   /* 异常值兜底：1 MHz */
    uint64_t ticks = frq / 1000ULL * ms;
    uint64_t t0 = rd_cntpct();
    uint32_t guard = 0;
    while (rd_cntpct() - t0 < ticks) {
        if ((++guard & 0xFFFFF) == 0) wdt_kick();
    }
}

static void mem_copy(uint8_t *d, const uint8_t *s, uint64_t n)
{
    /* memmove 语义：区间重叠且 d>s 时反向复制 */
    if (d > s && d < s + n) { d += n; s += n; while (n--) *--d = *--s; }
    else                    { while (n--) *d++ = *s++; }
}

static uint32_t fdt_len(const void *f)
{
    return ((const uint32_t *)f)[1] ? __builtin_bswap32(((const uint32_t *)f)[1]) : 0;
}

extern void clean_dcache(uint64_t start, uint64_t end);
extern __attribute__((noreturn)) void jump_kernel_final(uint64_t entry, void *dtb);

/* 由 start.S 调用；返回则复位 */
void shim_main(uint64_t dtb, uint64_t el)
{
    const uint8_t *k = RUNTIME(__kernel_start);
    const uint8_t *ird = RUNTIME(__initrd_start);
    uint64_t ksz = (uint64_t)(__kernel_end - __kernel_start);
    uint64_t isz = (uint64_t)(__initrd_end - __initrd_start);

    wdt_kick();
    tm_init();
    tm_log("S1 start el=");
    tm_hex(el);
    tm_log(" dtb="); tm_hex(dtb); tm_log(" ksz="); tm_hex(ksz); tm_log(" isz="); tm_hex(isz); tm_log("\n");

    /* 1. 校验 DTB */
    if (!dtb || !fdt_ok((const void *)dtb)) {
        tm_log("S1 DTB_INVALID\n");
        /* 无有效 DTB：按 EL 编码驻留后复位，便于观测 */
        for (uint32_t i = 0; i < 2 + el; i++) { wdt_kick(); delay_ms(5000); }
        return;
    }
    uint32_t flen = fdt_len((const void *)dtb);
    if (flen < 0x100 || flen > 0x200000) flen = 0x20000;

    /* 2. 全部原地使用：链接时已把 initrd 放在内核 bss 之外 */
    uint64_t kernel_dst = (uint64_t)k;
    uint64_t initrd_dst = (uint64_t)ird;
    uint64_t fdt_dst    = (initrd_dst + isz + 0xFFFULL) & ~0xFFFULL;

    /* 3. 复制并修补 FDT（放在 initrd 之后） */
    tm_log("S2 fdt ok\n");
    mem_copy((uint8_t *)fdt_dst, (const uint8_t *)dtb, flen);
    void *f = (void *)fdt_dst;

    fdt_set_u32(f, "/chosen", "linux,initrd-start", (uint32_t)initrd_dst);
    fdt_set_u32(f, "/chosen", "linux,initrd-end", (uint32_t)(initrd_dst + isz));

    /* 5. 设 bootargs：禁 KASLR；panic=10 作为"内核是否跑起来"的探针——
     * 只要进到 panic 就会 10 s 后自动重启；不重启即说明卡在入口之前。 */
    fdt_set_str(f, "/chosen", "bootargs",
                "nokaslr maxcpus=1 ignore_loglevel keep_bootcon panic=10");
    tm_log("S3 chosen ok\n");

    /* 6. 刷 cache 到 PoC，再关 MMU/cache 跳转 */
    clean_dcache(kernel_dst, kernel_dst + ksz);
    clean_dcache(initrd_dst, initrd_dst + isz);
    clean_dcache(fdt_dst, fdt_dst + flen);

    tm_log("S4 jump entry=");
    tm_hex(kernel_entry(kernel_dst));
    tm_log("\n");

#if defined(TEST_HANG_BEFORE_JUMP)
    /* P11 判别：走到这里就说明 memcpy/FDT/cache 全过。
     * 关键：这里**故意不关狗**，只持续喂。设备应长挂不复位。*/
    for (;;) { wdt_kick(); delay_ms(2000); }
#else
    /* 跳转前把日志落成持久记录，随后复位交给内核 */
    wdt_disable();
    jump_kernel_final(kernel_entry(kernel_dst), f);
#endif
}
