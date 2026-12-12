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
//     p_ioremap_prot=0x$(grep -w ioremap_prot $K | cut -d' ' -f1) \  <-- 读/写都必需
//     p_iounmap=0x$(grep -w iounmap $K | cut -d' ' -f1) \
//     p_filp_open=0x$(grep -w filp_open $K | cut -d' ' -f1) \
//     p_filp_close=0x$(grep -w filp_close $K | cut -d' ' -f1) \
//     p_kernel_write=0x$(grep -w kernel_write $K | cut -d' ' -f1)
// 不引用任何内核导出符号，避免 modpost 报 undefined。
#include <linux/module.h>
#include <linux/string.h>
#include <linux/stddef.h>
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
/* v6: 读路径必须先把 PA 映射成内核 VA。历史版本把 PA 直接当指针交给
 * copy_from_kernel_nofault —— 在 arm64 上 0x80000000 这类值根本不在内核
 * VA 空间（是用户态地址），cfkn 每次都在 do_page_fault 里返回 -EFAULT，
 * 于是所有 dump 都"不可读"，物理内存路线因此被判死。改用 ioremap 建映射、
 * 再对映射出来的 VA 做 cfkn（保留 fault 安全），才是能读到 reserved 段的做法。 */
typedef void  (*iounmap_t)(const void *);
typedef void *(*filp_open_t)(const char *, int, umode_t);
typedef int   (*filp_close_t)(void *, void *);
typedef ssize_t (*kernel_write_t)(void *, const void *, size_t, loff_t *);
/* 6.6 里 probe_kernel_read 已改名为 copy_from_kernel_nofault。
 * 它走 __get_kernel_nofault 的异常表：目标页不可访问（no-map 段被剔除的
 * 线性映射、secure 块、任何 level-3 permission fault）时返回 -EFAULT，
 * 而不是像裸解引用那样直接 oops → ipanic。所有读都必须走它。 */
typedef int (*cfkn_t)(void *, const void *, size_t);

/* 线性映射基址（arm64 PAGE_OFFSET，4K/39bit = 0xffffff8000000000）。
 * ioremap_prot 在本机实测对正常 DRAM 也返回 NULL（pgprot 或
 * pfn_valid 检查被拒），所以默认直接用 linear map：VA = base + PA。
 * no-map 保留段不在 linear map 里，cfkn 会老实返回 -EFAULT，正好用来
 * 判定 log_store 是否 no-map。 */
static unsigned long p_page_offset;
static unsigned long p_ioremap_prot;
static unsigned long p_iounmap;
static unsigned long p_filp_open;
static unsigned long p_filp_close;
static unsigned long p_kernel_write;
static unsigned long p_cfkn;
static int p_write;
static int p_target;
module_param(p_page_offset,  ulong, 0444);
module_param(p_ioremap_prot, ulong, 0444);
module_param(p_iounmap,       ulong, 0444);
module_param(p_filp_open,     ulong, 0444);
module_param(p_filp_close,    ulong, 0444);
module_param(p_kernel_write,  ulong, 0444);
module_param(p_cfkn,          ulong, 0444);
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
	/* v6: 唯一启用的目标 —— MTK log_store（LK 的 bootloader 日志区，
	 * 256 KB，位于 4 GB 以上，必须靠 ioremap 才能读到）。 */
	{ 0x47ffb0000UL, "/data/local/tmp/probe_logstore.bin", 0x40000, 0x11111111, "logstore" },
};

struct kfn {
	ioremap_prot_t  map_prot;	/* 读/写路径唯一映射入口 */
	iounmap_t       unmap;
	filp_open_t     open;
	filp_close_t    close;
	kernel_write_t  write;
	cfkn_t          cfkn;	/* copy_from_kernel_nofault：唯一允许的读手段 */
	unsigned long   va_base;	/* 非 0 则用 linear map，跳过 ioremap */
};

/* PA -> 内核 VA。PA 未页对齐时返回带偏移的 VA，调用方按原 PA 计算偏移。
 * arm64 上 ioremap() 是宏（展开到 __ioremap），kallsyms 里没有该符号，
 * 所以统一走 ioremap_prot + PAGE_KERNEL（pgprot 由内核头编译进来，
 * 不要手写 0x0040000000000703 这种常量）。 */
DALI_NOCFI
static void *map_pa(const struct kfn *k, unsigned long pa, unsigned long sz)
{
	unsigned long base = pa & ~0xFFFUL;
	unsigned long off  = pa - base;
	void *va;

	if (k->va_base)
		return (void *)(k->va_base + pa);
	if (!k->map_prot)
		return NULL;
	va = k->map_prot((phys_addr_t)base, sz + off, PAGE_KERNEL);
	return va ? (void *)((char *)va + off) : NULL;
}

/* linear map 的地址不是 ioremap 出来的，绝不能 unmap。 */
DALI_NOCFI
static void unmap_pa(const struct kfn *k, void *va)
{
	if (!va || k->va_base || !k->unmap)
		return;
	k->unmap(va);
}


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
	char line[160];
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
		u32 head[16];
		size_t hz, q;
		int off2 = 0;
		u32 i;
		void *va;

		if (n > SCAN_CHUNK)
			n = SCAN_CHUNK;
		/* 每窗先用 copy_from_kernel_nofault 探可读性。ioremap 只表示
		 * 映射建了，不代表 pfn 可读：直接解引用会炸 level-3 permission
		 * fault（ISS=0xf）→ ipanic。cfkn 走异常表，读不通返回 -EFAULT，
		 * 内核毫发无伤。这一条就是「加载就 panic」的修复点。 */
		hz = (n < sizeof(head)) ? (size_t)n : sizeof(head);
		/* v6: PA 先 ioremap 成内核 VA，再对 VA 做 cfkn。 */
		va = map_pa(k, pa, n);
		if (!va || k->cfkn(head, va, hz)) {
			if (va)
				unmap_pa(k, va);
			continue;
		}
		mapped++;

		off2 += scnprintf(line + off2, sizeof(line) - off2,
				  "RAW %#lx:", pa);
		for (q = 0; q < hz / 4 && off2 < (int)sizeof(line) - 12; q++)
			off2 += scnprintf(line + off2, sizeof(line) - off2,
					  " %08x", head[q]);
		off2 += scnprintf(line + off2, sizeof(line) - off2, "\n");
		k->write(fp, line, off2, &pos);

		/* 整窗逐字扫，每读一个字都走 cfkn，不裸解引用 */
		for (i = 0; i + 4 <= n && hit < SCAN_MAXHIT; i += 4) {
			u32 v;
			const char *tag = NULL;
			u32 idx = 0;
			int has_idx = 0;

			if (k->cfkn(&v, (const char *)va + i, 4))
				break;	/* 本窗后半段读不通，放弃剩下的 */
			if (v == M_ALDS) {
				tag = "ALDS";
				if (!k->cfkn(&idx,
					     (const char *)va + i + 4, 4))
					has_idx = 1;
			} else if (v == M_ALDE) {
				tag = "ALDE";
			} else if (v == M_DBGC) {
				tag = "DBGC";
			} else if (v == M_1AAB) {
				tag = "1aab";
			} else {
				continue;
			}

			len = scnprintf(line, sizeof(line),
					"%s @ %#lx (off +%#x)%s%u\n",
					tag, pa + i, i,
					has_idx ? " idx=" : "",
					has_idx ? idx : 0);
			k->write(fp, line, len, &pos);
			hit++;
		}
		unmap_pa(k, va);
		chunks++;
	}

	len = scnprintf(line, sizeof(line),
			"=== done: %d windows, %d mapped, %d hits ===\n",
			chunks, mapped, hit);
	k->write(fp, line, len, &pos);
	k->close(fp, NULL);
}

/* 分段 cfkn 拷贝：每段 CH 字节，失败就记 -EFAULT 并推进到下一段，
 * 绝不因为某个 no-map 页不可读而 oops。dump 目标是「尽量取出能读的部分」，
 * 读不到的段落写成 0 并在头部记 fail 数。 */
#define DUMP_CHUNK 0x1000UL

DALI_NOCFI
static int dump_one(const struct kfn *k, const struct target *t)
{
	void *fp;
	unsigned long sz = p_size ? p_size : (t->size ? t->size : PA_SIZE);
	unsigned long off, bad = 0;
	char buf[DUMP_CHUNK];
	loff_t pos = 0;
	char hdr[128];
	int hl;
	void *va;
	u32 first;

	fp = k->open(t->path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
	if ((unsigned long)fp > (unsigned long)-4096UL)
		return (int)(long)fp;

	/* v6: 整块 ioremap 一次，之后所有读都针对 VA（cfkn 仍然兜 fault）。
	 * 老版本把 PA 直接当指针，arm64 上必 EFAULT，等于从没读过。 */
	va = map_pa(k, t->pa, sz);
	if (!va || k->cfkn(&first, va, 4)) {
		hl = scnprintf(hdr, sizeof(hdr),
			       "DALIPROBE3 %s pa=%#lx sz=%#lx %s\n",
			       t->name, t->pa, sz,
			       va ? "UNREADABLE" : "IOMAP_FAIL");
		k->write(fp, hdr, hl, &pos);
		k->close(fp, NULL);
		if (va)
			unmap_pa(k, va);
		return -EFAULT;
	}
	hl = scnprintf(hdr, sizeof(hdr),
		       "DALIPROBE3 %s pa=%#lx sz=%#lx first=%#x ",
		       t->name, t->pa, sz, first);
	k->write(fp, hdr, hl, &pos);

	for (off = 0; off < sz; off += DUMP_CHUNK) {
		unsigned long n = sz - off;

		if (n > DUMP_CHUNK)
			n = DUMP_CHUNK;
		if (k->cfkn(buf, (const char *)va + off, n)) {
			memset(buf, 0, n);
			bad++;
		}
		k->write(fp, buf, n, &pos);
	}
	unmap_pa(k, va);

	/* 头部行收尾：把 bad 计数补在 "first=..." 后面同一行 */
	hl = scnprintf(hdr, sizeof(hdr), "bad=%lu/%lu\n",
		       bad, (sz + DUMP_CHUNK - 1) / DUMP_CHUNK);
	k->write(fp, hdr, hl, &pos);
	k->close(fp, NULL);

	return bad ? -EFAULT : 0;
}

/* 写标记：每 4KB 页首写 magic，尾再写 ~magic，便于判断是否被部分覆盖 */
DALI_NOCFI
static int mark_one(const struct kfn *k, const struct target *t)
{
	void *va, *fp;
	u32 *p, rb = 0;
	unsigned long off, sz = t->size ? t->size : PA_SIZE, wrote = 0;
	u32 mk = t->mark ? t->mark : (u32)WR_MAGIC;
	loff_t pos = 0;
	char buf[128];
	int len;

	/* v6: 先建映射，再对 VA 逐页 cfkn 预检 —— PA 当指针在 arm64 上恒
	 * EFAULT，老写法会让"预检"永远认为首页不可读。 */
	va = k->map_prot((phys_addr_t)t->pa, sz, PAGE_KERNEL);
	if (!va)
		return -ENOMEM;

	/* 写前逐页预检：读不通的页一律不写。向 no-map / secure 页写
	 * 同样触发 permission fault，那才是真正没法救的 panic。 */
	for (off = 0; off < sz; off += 0x1000) {
		u32 probe;

		if (k->cfkn(&probe, (const char *)va + off, 4))
			break;
	}
	if (off == 0) {		/* 首页就不可读：整块放弃 */
		unmap_pa(k, va);
		return -EFAULT;
	}
	if (off < sz)
		sz = off;	/* 只写到第一个不可读页之前 */

	p = (u32 *)va;
	for (off = 0; off < sz; off += 0x1000) {
		unsigned long end = (off + 0x1000 <= sz) ? off + 0x1000 : sz;

		p[off / 4] = mk;
		p[end / 4 - 1] = ~mk;
		wrote++;
	}

	/* 回读也走 cfkn，不裸解引用（写前 sz 可能被截短，va 仍有效） */
	(void)k->cfkn(&rb, va, 4);
	len = scnprintf(buf, sizeof(buf),
			"write %s %#lx: pages=%lu first=%#x expect=%#x\n",
			t->name, t->pa, wrote, rb, mk);

	fp = k->open("/data/local/tmp/probe_write.log",
		     O_WRONLY | O_CREAT | O_APPEND, 0644);
	if ((unsigned long)fp <= (unsigned long)-4096UL) {
		k->write(fp, buf, len, &pos);
		k->close(fp, NULL);
	}
	unmap_pa(k, va);

	return 0;
}

static int __init daliprobe_init(void)
{
	struct kfn k;
	int i, ret = 0;

	if (!p_filp_open || !p_filp_close || !p_kernel_write || !p_cfkn ||
	    (!p_page_offset && !p_ioremap_prot)) {
		pr_err("daliprobe: 缺少符号地址参数，请从 /proc/kallsyms 取值后"
		       "用 p_xxx=0x... 传入\n");
		return -EINVAL;
	}

	k.va_base  = p_page_offset;
	k.map_prot = (ioremap_prot_t)p_ioremap_prot;
	k.unmap  = (iounmap_t)p_iounmap;
	k.open   = (filp_open_t)p_filp_open;
	k.close  = (filp_close_t)p_filp_close;
	k.write  = (kernel_write_t)p_kernel_write;
	k.cfkn   = (cfkn_t)p_cfkn;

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
