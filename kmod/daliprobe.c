// daliprobe v2: 多区域物理内存读取，用于确认 ioremap 读路径是否有效
//   /data/local/tmp/probe_8bc.bin  <- 0x8bc00000 (memblock reserved, 疑似 MET)
//   /data/local/tmp/probe_aec.bin  <- 0xAEC00000 (ramoops/console 区)
//   /data/local/tmp/probe_aec1.bin <- 0xAEC01000 (stepmark 区, 已知会被写过)
// 函数地址由 /proc/kallsyms 读出后写死（同一开机周期内 KASLR 不变）。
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

#define A_IOREMAP_PROT 0xffffffe05f039d58UL
#define A_IOUNMAP      0xffffffe05f3c8160UL
#define A_FILP_OPEN    0xffffffe05f3ca5b4UL
#define A_FILP_CLOSE   0xffffffe05f3ca80cUL
#define A_KERNEL_WRITE 0xffffffe05f3cc564UL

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
	ioremap_prot_t  f_ioremap = (ioremap_prot_t)A_IOREMAP_PROT;
	iounmap_t       f_iounmap = (iounmap_t)A_IOUNMAP;
	filp_open_t     f_open    = (filp_open_t)A_FILP_OPEN;
	filp_close_t    f_close   = (filp_close_t)A_FILP_CLOSE;
	kernel_write_t  f_write   = (kernel_write_t)A_KERNEL_WRITE;
	int i, ret = 0;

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
