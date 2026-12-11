// daliprobe v2: 多区域物理内存读取，用于确认 ioremap 读路径是否有效
//   /data/local/tmp/probe_8bc.bin  <- 0x8bc00000 (memblock reserved, 疑似 MET)
//   /data/local/tmp/probe_aec.bin  <- 0xAEC00000 (ramoops/console 区)
//   /data/local/tmp/probe_aec1.bin <- 0xAEC01000 (stepmark 区, 已知会被写过)
// 函数地址由 insmod 时传入（见下方 module_param 说明），跨重启可用。
// 不引用任何内核导出符号，避免 modpost 报 undefined。
#include <linux/module.h>
#include <asm/pgtable-types.h>
#undef PAGE_KERNEL
#define PAGE_KERNEL ((pgprot_t){ .pgprot = 0x0040000000000703ULL })

#define PA_SIZE      0x10000UL

typedef void *(*ioremap_prot_t)(phys_addr_t, size_t, pgprot_t);
typedef void  (*iounmap_t)(const void *);
typedef void *(*filp_open_t)(const char *, int, umode_t);
typedef int   (*filp_close_t)(void *, void *);
typedef ssize_t (*kernel_write_t)(void *, const void *, size_t, loff_t *);

/*
 * 函数地址改为模块参数：KASLR 每次开机都会重新滑动 text base，
 * 写死的绝对地址重启后必然失效（call 到未映射页 = 当场 oops）。
 * 由设备侧在 insmod 时从 /proc/kallsyms 现抓（root 可读，kptr_restrict=0）：
 *
 *   K=/proc/kallsyms
 *   ksud insmod daliprobe.ko \
 *     p_ioremap_prot=0x$(grep -w ioremap_prot $K | cut -d' ' -f1) \
 *     p_iounmap=0x$(grep -w iounmap $K | cut -d' ' -f1) \
 *     p_filp_open=0x$(grep -w filp_open $K | cut -d' ' -f1) \
 *     p_filp_close=0x$(grep -w filp_close $K | cut -d' ' -f1) \
 *     p_kernel_write=0x$(grep -w kernel_write $K | cut -d' ' -f1)
 *
 * 默认全 0 = 拒绝加载，宁可 insmod 失败也不要 oops。
 */
static unsigned long p_ioremap_prot;
static unsigned long p_iounmap;
static unsigned long p_filp_open;
static unsigned long p_filp_close;
static unsigned long p_kernel_write;
module_param(p_ioremap_prot, ulong, 0444);
module_param(p_iounmap,       ulong, 0444);
module_param(p_filp_open,     ulong, 0444);
module_param(p_filp_close,    ulong, 0444);
module_param(p_kernel_write,  ulong, 0444);

struct target {
	unsigned long pa;
	const char *path;
};

static const struct target targets[] = {
	{ 0x8bc00000UL, "/data/local/tmp/probe_8bc.bin" },
	{ 0xaec00000UL, "/data/local/tmp/probe_aec.bin" },
	{ 0xaec01000UL, "/data/local/tmp/probe_aec1.bin" },
};

static int dump_one(ioremap_prot_t f_map, iounmap_t f_unmap,
		    filp_open_t f_open, filp_close_t f_close,
		    kernel_write_t f_write, const struct target *t)
{
	static const char hdr[] = "DALIPROBE2";
	void *va, *fp;
	ssize_t n;
	loff_t pos = 0;

	va = f_map((phys_addr_t)t->pa, (size_t)PA_SIZE, PAGE_KERNEL);
	if (!va)
		return -ENOMEM;

	fp = f_open(t->path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
	if ((unsigned long)fp > (unsigned long)-4096UL) {
		f_unmap(va);
		return (int)(long)fp;
	}

	f_write(fp, hdr, sizeof(hdr) - 1, &pos);
	n = f_write(fp, va, (size_t)PA_SIZE, &pos);
	f_close(fp, NULL);
	f_unmap(va);

	return n > 0 ? 0 : -EIO;
}

static int __init daliprobe_init(void)
{
	ioremap_prot_t  f_ioremap;
	iounmap_t       f_iounmap;
	filp_open_t     f_open;
	filp_close_t    f_close;
	kernel_write_t  f_write;
	int i, ret = 0;

	if (!p_ioremap_prot || !p_iounmap || !p_filp_open ||
	    !p_filp_close || !p_kernel_write) {
		pr_err("daliprobe: 缺少符号地址参数，请从 /proc/kallsyms 取值后"
		       "用 p_xxx=0x... 传入\n");
		return -EINVAL;
	}

	f_ioremap = (ioremap_prot_t)p_ioremap_prot;
	f_iounmap = (iounmap_t)p_iounmap;
	f_open    = (filp_open_t)p_filp_open;
	f_close   = (filp_close_t)p_filp_close;
	f_write   = (kernel_write_t)p_kernel_write;

	for (i = 0; i < ARRAY_SIZE(targets); i++) {
		int r = dump_one(f_ioremap, f_iounmap, f_open, f_close,
				 f_write, &targets[i]);
		if (r)
			ret = r;
	}

	return ret;
}

static void __exit daliprobe_exit(void)
{
}

module_init(daliprobe_init);
module_exit(daliprobe_exit);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("dali physical memory probe");
