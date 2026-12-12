// daliprobe v3: 物理内存 探测/写标记
//
// 用途：判定某块 reserved 物理内存"重启后是否保留"，给 B 槽 stepmark 找一个
//       真正能跨重启的落点。
//   写模式 (p_write=1)：往目标区写 0xDEADBEEF 标记，并立刻回读校验
//   读模式 (默认)    ：把目标区 dump 到 /data/local/tmp/
//
// 函数地址一律由 insmod 时传入（KASLR 每次开机都变，写死必炸）：
//   K=/proc/kallsyms
//   ksud insmod daliprobe.ko p_write=1 \
//     p_ioremap_prot=0x$(grep -w ioremap_prot $K | cut -d' ' -f1) \
//     p_iounmap=0x$(grep -w iounmap $K | cut -d' ' -f1) \
//     p_filp_open=0x$(grep -w filp_open $K | cut -d' ' -f1) \
//     p_filp_close=0x$(grep -w filp_close $K | cut -d' ' -f1) \
//     p_kernel_write=0x$(grep -w kernel_write $K | cut -d' ' -f1)
// 不引用任何内核导出符号，避免 modpost 报 undefined。
#include <linux/module.h>
#include <asm/pgtable-types.h>
#include <asm/pgtable.h>
#undef PAGE_KERNEL
#define PAGE_KERNEL ((pgprot_t){ .pgprot = 0x0040000000000703ULL })

#define PA_SIZE      0x10000UL
#define WR_MAGIC     0xDEADBEEFUL

/* kCFI：模块里的间接调用会被插入类型校验，原型哈希和我方声明对不上就 brk。
 * v4 就是死在 ioremap_prot 的 CFI 校验（CFI failure at init_module+0x290
 * target ioremap_prot+0x0 expected type 0xcf6741df）→ oops → panic 重启。
 * 这里对做完间接调用的函数关掉 kcfi 插桩，ABI 本身是一致的。 */
#define DALI_NOCFI __attribute__((no_sanitize("kcfi")))
typedef void *(*ioremap_prot_t)(phys_addr_t, size_t, pgprot_t);
typedef void  (*iounmap_t)(const void *);
typedef void *(*filp_open_t)(const char *, int, umode_t);
typedef int   (*filp_close_t)(void *, void *);
typedef ssize_t (*kernel_write_t)(void *, const void *, size_t, loff_t *);

static unsigned long p_ioremap_prot;
static unsigned long p_iounmap;
static unsigned long p_filp_open;
static unsigned long p_filp_close;
static unsigned long p_kernel_write;
static int p_write;
static int p_target;
module_param(p_ioremap_prot, ulong, 0444);
module_param(p_iounmap,       ulong, 0444);
module_param(p_filp_open,     ulong, 0444);
module_param(p_filp_close,    ulong, 0444);
module_param(p_kernel_write,  ulong, 0444);
module_param(p_write,         int,   0444);
module_param(p_target,        int,   0444);
/* 覆盖目标 size（用于一次性 dump 大块，如 atf-log 2MB） */
static unsigned long p_size;
module_param(p_size,          ulong, 0444);

/* 扫描模式：在 [p_scan_start, +p_scan_len) 里找历史魔数，1MB 一窗 */
static ulong p_scan_start;
static ulong p_scan_len;
module_param(p_scan_start, ulong, 0444);
module_param(p_scan_len,   ulong, 0444);
#define SCAN_CHUNK  0x10000UL	/* 16KB/窗：一次失败只丢 16KB，不是 1MB */
#define SCAN_MAXHIT 200

struct target {
	unsigned long pa;
	const char *path;
	unsigned int size;	/* 读写字节数，0 = PA_SIZE */
	u32 mark;		/* 写模式标记值；0 = WR_MAGIC */
	const char *name;
};

/* 写模式往全部目标打标记（各有不同值），读模式逐个 dump。
 * 候选全程 no-map 保留块：aee_lk 为首选，BL31/atf-log 是 secure 块，
 * 读优先、写前先确认读得通。 */
static const struct target targets[] = {
	/* p241: 全部注释掉。这些旧目标（尤其 0xaec30000）在当前 GKI 里没有
	 * 可读映射，ioremap 照样返回成功，直到真正解引用才炸 level-3
	 * permission fault（ISS=0xf，pte=00600000aec30fc3），init_module
	 * +0x470 直接 ipanic 重启。dump/mark 因此默认一个都不做，
	 * 观测只走 p_scan_start/p_scan_len 的只读扫描路径。 */
	/* { 0xbe000000UL, "/data/local/tmp/probe_aee_lk.bin",   0x2000, 0xAAAAAAAA, "aee_lk" }, */
	/* { 0x88800000UL, "/data/local/tmp/probe_bl31.bin",     0x2000, 0xBBBBBBBB, "BL31"   }, */
	/* { 0xbfc00000UL, "/data/local/tmp/probe_atflog.bin",   0x2000, 0xCCCCCCCC, "atf-log"}, */
	/* { 0x8bc00000UL, "/data/local/tmp/probe_8bc.bin",      0x10000, 0xDEADBEEF, "met"    }, */
	/* { 0xaec30000UL, "/data/local/tmp/probe_aec30.bin",    0x2000, 0xAEC30001, "pstore" }, */
	/* { 0xef800000UL, "/data/local/tmp/probe_dfdsoc.bin",   0x2000, 0xEEEEEEEE, "dfdsoc" }, */
	/* { 0xa5000000UL, ... }, { 0xb4000000UL, ... }, { 0xbf000000UL, ... }, */
	/* { 0x47ffb0000UL, ... }, */
};

struct kfn {
	ioremap_prot_t  map;
	iounmap_t       unmap;
	filp_open_t     open;
	filp_close_t    close;
	kernel_write_t  write;
};


#define M_ALDS 0x53444c41U	/* "ALDS" */
#define M_ALDE 0x45444c41U	/* "ALDE" entry 单点 */
#define M_DBGC 0x43474244U	/* "DBGC" */
#define M_1AAB 0x62616131U	/* "1aab" */

DALI_NOCFI
static void scan_range(const struct kfn *k)
{
	unsigned long off;
	int hit = 0, chunks = 0, mapped = 0;
	void *fp;
	loff_t pos = 0;
	char line[128];
	int len;

	fp = k->open("/data/local/tmp/probe_scan.txt",
		     O_WRONLY | O_CREAT | O_APPEND, 0644);
	if ((unsigned long)fp > (unsigned long)-4096UL)
		return;

	len = scnprintf(line, sizeof(line), "=== scan %#lx +%#lx ===\n",
			p_scan_start, p_scan_len);
	k->write(fp, line, len, &pos);

	for (off = 0; off < p_scan_len && hit < SCAN_MAXHIT; off += SCAN_CHUNK) {
		unsigned long pa = p_scan_start + off;
		unsigned long n = p_scan_len - off;
		u32 *w, *end;
		void *va;

		if (n > SCAN_CHUNK)
			n = SCAN_CHUNK;
		/* 每窗先只读映射+读首字，再决定是否整窗扫。ioremap 只保证
		 * 映射建立，不保证 pfn 可读（上一次就是 map 成功、首次读才
		 * 炸 level-3 permission fault 并 ipanic），所以必然要读。 */
		va = k->map((phys_addr_t)pa, (size_t)n, PAGE_READONLY);
		if (!va)
			continue;
		mapped++;
		/* 前 16 个字无条件记录：ioremap no-map 段能不能读、开头是
		 * 什么内容，都靠这一段取证（p_scan_len 给 64 就够）。
		 * kernel_write 会推进 *pos，所以一个窗口只拼一次、只写一次。 */
		{
			u32 k16 = (n / 4) < 16 ? (n / 4) : 16, q;
			int off2 = 0;

			off2 += scnprintf(line + off2, sizeof(line) - off2,
					  "RAW %#lx:", pa);
			for (q = 0; q < k16 && off2 < (int)sizeof(line) - 12; q++)
				off2 += scnprintf(line + off2, sizeof(line) - off2,
						  " %08x", ((u32 *)va)[q]);
			off2 += scnprintf(line + off2, sizeof(line) - off2, "\n");
			k->write(fp, line, off2, &pos);
		}
		w = (u32 *)va;
		end = (u32 *)((char *)va + n - 4);
		for (; w <= end; w++) {
			u32 v = *w;
			const char *tag = NULL;

			if (v == M_ALDS) tag = "ALDS";
			else if (v == M_ALDE) tag = "ALDE";
			else if (v == M_DBGC) tag = "DBGC";
			else if (v == M_1AAB) tag = "1aab";
			else continue;
			if (v == M_ALDS && w + 1 <= end)
				len = scnprintf(line, sizeof(line),
						"%s %#lx step=%u\n", tag,
						pa + ((char *)w - (char *)va), w[1]);
			else
				len = scnprintf(line, sizeof(line), "%s %#lx\n",
						tag, pa + ((char *)w - (char *)va));
			k->write(fp, line, len, &pos);
			if (++hit >= SCAN_MAXHIT)
				break;
		}
		k->unmap(va);
		chunks++;
	}

	len = scnprintf(line, sizeof(line), "=== done: %d chunks, %d mapped, %d hits ===\n",
			chunks, mapped, hit);
	k->write(fp, line, len, &pos);
	k->close(fp, NULL);
}

DALI_NOCFI
static int dump_one(const struct kfn *k, const struct target *t)
{
	void *va, *fp;
	unsigned long sz = p_size ? p_size : (t->size ? t->size : PA_SIZE);
	ssize_t n;
	loff_t pos = 0;
	char hdr[96];
	int hl;

	va = k->map((phys_addr_t)t->pa, sz, PAGE_KERNEL);
	if (!va)
		return -ENOMEM;

	fp = k->open(t->path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
	if ((unsigned long)fp > (unsigned long)-4096UL) {
		k->unmap(va);
		return (int)(long)fp;
	}

	hl = scnprintf(hdr, sizeof(hdr), "DALIPROBE3 %s pa=%#lx sz=%#lx ", t->name, t->pa, sz);
	k->write(fp, hdr, hl, &pos);
	n = k->write(fp, va, (size_t)sz, &pos);
	k->close(fp, NULL);
	k->unmap(va);

	return n > 0 ? 0 : -EIO;
}

/* 写标记：每 4KB 页首写 magic，尾再写 ~magic，便于判断是否被部分覆盖 */
DALI_NOCFI
static int mark_one(const struct kfn *k, const struct target *t)
{
	void *va, *fp;
	u32 *p;
	unsigned long off, sz = t->size ? t->size : PA_SIZE;
	u32 mk = t->mark ? t->mark : (u32)WR_MAGIC;
	loff_t pos = 0;
	char buf[96];
	int len;

	/* 先只读映射，确认这块物理地址在当前内核里可访问；不可访问就不写，
	 * 避免 secure TZASC 保护的块在写时直接 oops */
	{
		volatile u32 probe;

		va = k->map((phys_addr_t)t->pa, sz, PAGE_READONLY);
		if (!va)
			return -ENOMEM;
		probe = *(volatile u32 *)va;
		k->unmap(va);
		if (probe == 0xdeadUL || probe == 0xbadUL)
			return -EACCES;
	}

	va = k->map((phys_addr_t)t->pa, sz, PAGE_KERNEL);
	if (!va)
		return -ENOMEM;

	p = (u32 *)va;
	for (off = 0; off < sz; off += 0x1000) {
		unsigned long end = (off + 0x1000 <= sz) ? off + 0x1000 : sz;
		p[off / 4] = mk;
		p[end / 4 - 1] = ~mk;
	}

	/* 立刻回读校验，确认写入真的落到 DRAM 而不是被丢掉 */
	len = scnprintf(buf, sizeof(buf), "write %s %#lx: [0]=%#x last=%#x\n",
			t->name, t->pa, p[0], p[sz / 4 - 1]);

	fp = k->open("/data/local/tmp/probe_write.log",
		     O_WRONLY | O_CREAT | O_APPEND, 0644);
	if ((unsigned long)fp <= (unsigned long)-4096UL) {
		k->write(fp, buf, len, &pos);
		k->close(fp, NULL);
	}
	k->unmap(va);

	return 0;
}

static int __init daliprobe_init(void)
{
	struct kfn k;
	int i, ret = 0;

	if (!p_ioremap_prot || !p_iounmap || !p_filp_open ||
	    !p_filp_close || !p_kernel_write) {
		pr_err("daliprobe: 缺少符号地址参数，请从 /proc/kallsyms 取值后"
		       "用 p_xxx=0x... 传入\n");
		return -EINVAL;
	}

	k.map    = (ioremap_prot_t)p_ioremap_prot;
	k.unmap  = (iounmap_t)p_iounmap;
	k.open   = (filp_open_t)p_filp_open;
	k.close  = (filp_close_t)p_filp_close;
	k.write  = (kernel_write_t)p_kernel_write;

	/* p_target 指定只处理第几个目标（1 起），0 = 全部；逐个 insmod 可隔离 fault。
	 * 表为空时整个循环不执行，只剩扫描路径。 */
	for (i = 0; i < (int)ARRAY_SIZE(targets); i++) {
		int r;

		if (p_target && (unsigned)i != p_target - 1)
			continue;
		r = p_write ? mark_one(&k, &targets[i])
			    : dump_one(&k, &targets[i]);
		if (p_target) {
			pr_info("daliprobe: %s %s -> %d\n",
				targets[i].name, p_write ? "write" : "dump", r);
			ret = r;
			break;
		}
		if (r)
			ret = r;
	}

	if (p_scan_len)
		scan_range(&k);

	return ret;
}

static void __exit daliprobe_exit(void)
{
}

module_init(daliprobe_init);
module_exit(daliprobe_exit);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("dali physical memory probe/marker");
