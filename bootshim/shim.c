#include <stdint.h>
#include "fdt.h"
#include "telemetry.h"
#include "inflate.h"

#define WDT_BASE     0x1C010000UL
#define WDT_MAGIC    0x1971u   /* 写入 +0x08 触发重装 */

/* 落位：内核必须 2 MB 对齐；三者互不重叠，且都低于 LK 放的 ramdisk(0xa6f00000) */
#define KERNEL_LOAD  0x90000000UL
#define INITRD_LOAD  0x94000000UL
#define FDT_LOAD     0x96000000UL
#define ADDR_A       0x80000000UL      /* 2 MB 对齐候选区 */
#define ADDR_B       0xA0000000UL
#define INITRD_OFF   0x04000000UL      /* 相对落点的 initrd 偏移 */
#define FDT_OFF      0x08000000UL      /* 相对落点的 FDT 偏移 */
#define FDT_MAX      0x100000UL

extern const uint8_t __kernel_start[], __kernel_end[];
extern const uint8_t __initrd_start[], __initrd_end[];
extern const uint8_t __dtb_start[], __dtb_end[];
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
#if defined(TEST_JUMP_SMOKE) || defined(TEST_SELF_REPORT)
/* P17：跳到桩后把 WDT 重新使能（带 key）并设短超时，然后死等。
 * 硬件自己复位 -> 设备约 15 s 后自动回 Android = 跳跃链路成立。
 * 不需要 PSCI（MTK 走 SMC，hvc 不通）。 */
static void __attribute__((noinline, noreturn)) smoke_reset(void)
{
    volatile uint32_t *reg = (volatile uint32_t *)WDT_BASE;
    uint32_t mode = reg[0];
    mode &= ~1u;                      /* 先确保干净 */
    mode |= 1u | 0x22000000u;         /* bit0=ENABLE，高 8 位写保护 key */
    reg[1] = 0x00002000u;             /* LENGTH：短超时 */
    reg[0] = mode;
    reg[2] = WDT_MAGIC;               /* RESTART */
    __asm__ volatile("dsb sy; isb" ::: "memory");
    for (;;) { __asm__ volatile("wfe"); }
}
#endif

void shim_main(uint64_t dtb, uint64_t el)
{
    const uint8_t *ird = RUNTIME(__initrd_start);
    uint64_t ksz = (uint64_t)(__kernel_end - __kernel_start);
    uint64_t isz = (uint64_t)(__initrd_end - __initrd_start);
    /* 内核以 gzip 内嵌（原始 Image 35 MB 会顶穿 vbmeta 偏移，LK 直接判无效） */
    long kdl = gunzip((void *)KERNEL_LOAD, (unsigned long)INITRD_OFF,
                      RUNTIME(__kernel_start), ksz, wdt_kick);
    if (kdl <= 0) {
        tm_log("S0 gunzip FAIL\n");
        for (;;) { wdt_kick(); delay_ms(2000); }
    }
    ksz = (uint64_t)kdl;

    wdt_kick();
    tm_init();
#if defined(TEST_SELF_REPORT)
    /* 只验证 LK 是否真的跳进了 shim：写 ramoops 后硬复位，不复位则说明没跑到这 */
    tm_log("S0 shim alive el=");
    tm_hex(el);
    tm_log(" dtb=");
    tm_hex(dtb);
    tm_log("\n");
    for (int i = 0; i < 5; i++) { wdt_kick(); delay_ms(1000); }
    smoke_reset();
#endif
    tm_log("S1 start el=");
    tm_hex(el);
    tm_log(" dtb="); tm_hex(dtb); tm_log(" ksz="); tm_hex(ksz); tm_log(" isz="); tm_hex(isz); tm_log("\n");

    /* 1. 校验 DTB：优先用我们内嵌的 dali DTB（LK 传的厂商 DT 配不了主线内核） */
    const uint8_t *edtb = RUNTIME(__dtb_start);
    uint32_t elen = (uint32_t)(__dtb_end - __dtb_start);
    if (elen > 0x100 && fdt_ok((const void *)edtb)) {
        dtb = (uint64_t)edtb;
        tm_log("S1 use embedded dtb len=");
        tm_hex(elen);
        tm_log("\n");
    }
    if (!dtb || !fdt_ok((const void *)dtb)) {
        tm_log("S1 DTB_INVALID\n");
        /* 无有效 DTB：按 EL 编码驻留后复位，便于观测 */
        for (uint32_t i = 0; i < 2 + el; i++) { wdt_kick(); delay_ms(5000); }
        return;
    }
    uint32_t flen = fdt_len((const void *)dtb);
    if (flen < 0x100 || flen > 0x200000) flen = 0x20000;

    /* 2. 内核必须放在 2 MB 对齐地址（arm64 boot 协议：text_offset=0 起算于
     * 2 MB 对齐基址）。原地使用 __kernel_start 不对齐，内核在 primary_entry
     * 之前建页表即崩，表现为无声硬挂。这里显式搬到固定地址。 */
    uint64_t kernel_dst = KERNEL_LOAD;
    uint64_t initrd_dst = INITRD_LOAD;
    uint64_t fdt_dst    = FDT_LOAD;
    mem_copy((uint8_t *)initrd_dst, ird, isz);

    /* 3. 复制并修补 FDT（放在 initrd 之后） */
    tm_log("S2 fdt ok\n");
    mem_copy((uint8_t *)fdt_dst, (const uint8_t *)dtb, flen);
    void *f = (void *)fdt_dst;

    fdt_set_u32(f, "/chosen", "linux,initrd-start", (uint32_t)initrd_dst);
    fdt_set_u32(f, "/chosen", "linux,initrd-end", (uint32_t)(initrd_dst + isz));

    /* 5. 设 bootargs：禁 KASLR；panic=10 作为"内核是否跑起来"的探针——
     * 只要进到 panic 就会 10 s 后自动重启；不重启即说明卡在入口之前。 */
    fdt_set_str(f, "/chosen", "bootargs",
                "nokaslr maxcpus=1 ignore_loglevel keep_bootcon panic=10 "
                "earlycon ramoops.mem_address=0xaec00000 ramoops.mem_size=0x410000 "
                "ramoops.console_size=0x200000 ramoops.record_size=0x100000");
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
#elif defined(TEST_JUMP_SMOKE)
    /* 不调 wdt_disable：让看门狗自己超时复位，作为"跳到桩成功"的信号 */
    jump_kernel_final((uint64_t)smoke_reset, f);
#else
    /* 跳转前把日志落成持久记录，随后复位交给内核 */
    wdt_disable();
    jump_kernel_final(kernel_entry(kernel_dst), f);
#endif
}
