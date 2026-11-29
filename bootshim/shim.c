/* dali BootShim Phase 0 —— 裸机 C 部分
 * 观测量：复位周期。
 *   ROUNDS 轮 × 每轮 DELAY_MS 时间，每轮喂一次狗，结束 PSCI 复位。
 *   复位周期 > 31 s  => 喂狗生效（LK 启动约 25 s 不计入）。
 */

typedef unsigned int   u32;
typedef unsigned long  u64;

#define WDT_BASE      0x1C010000UL
#define WDT_RESTART   0x08
#define WDT_KEY       0x1971U

#define CNTFRQ_EL0_DEF 13000000UL   /* MTK 常见 13 MHz；仅用于粗略延时 */
#define DELAY_MS       5000         /* 每轮 5 s */
#define ROUNDS         20           /* 20 轮 ≈ 100 s */

static inline void wdt_kick(void)
{
    *(volatile u32 *)(WDT_BASE + WDT_RESTART) = WDT_KEY;
}

static u64 read_cntfrq(void)
{
    u64 v;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(v));
    return v ? v : CNTFRQ_EL0_DEF;
}

static u64 read_cntpct(void)
{
    u64 v;
    __asm__ volatile("isb; mrs %0, cntpct_el0" : "=r"(v));
    return v;
}

static void delay_ms(u32 ms, u64 freq)
{
    u64 target = read_cntpct() + freq / 1000 * ms;
    while (read_cntpct() < target)
        wdt_kick();                 /* 延时期间也保持喂狗 */
}

static void psci_reset(void)
{
    __asm__ volatile(
        "mov w0, #0x80000000\n"
        "movk w0, #0x8400, lsl #16\n"
        "hvc #0\n"
        :: : "x0", "memory");
    for (;;)
        wdt_kick();
}

/* --- Phase 1 预留：FDT /chosen 修补与内核搬运在此扩展 --- */

void shim_main(u64 dtb, u64 el, u64 dtb_ok)
{
    u64 freq = read_cntfrq();
    u32 rounds = ROUNDS;

    /* 把 el / dtb_ok 编码进轮数，便于用复位周期反推：
     *   基准 100 s + el*10 s + dtb_ok*20 s
     *   EL1+ok => ~130 s   EL2+ok => ~140 s   EL1+bad => ~110 s */
    rounds += (u32)(el * 2);
    rounds += (u32)(dtb_ok * 4);

    wdt_kick();
    for (u32 i = 0; i < rounds; i++)
        delay_ms(DELAY_MS, freq);

    psci_reset();
    for (;;)
        wdt_kick();
}
