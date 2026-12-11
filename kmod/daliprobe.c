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
#undef PAGE_KERNEL
#define PAGE_KERNEL ((pgprot_t){ .pgprot = 0x0040000000000703ULL })

#define PA_SIZE      0x10000UL
#define WR_MAGIC     0xDEADBEEFUL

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
module_param(p_ioremap_prot, ulong, 0444);
module_param(p_iounmap,       ulong, 0444);
module_param(p_filp_open,     ulong, 0444);
module_param(p_filp_close,    ulong, 0444);
module_param(p_kernel_write,  ulong, 0444);
module_param(p_write,         int,   0444);

struct target {
	unsigned long pa;
	const char *path;
};

/* 写模式往这三处都打标记，只要有一处活下来就够；读模式只 dump 前两处 */
static const struct target targets[] = {
	{ 0x8bc00000UL, "/data/local/tmp/probe_8bc.bin"  },
	{ 0x8bc80000UL, "/data/local/tmp/probe_8bc8.bin" },
	{ 0xaec00000UL, "/data/local/tmp/probe_aec.bin"  },
	{ 0xaec01000UL, "/data/local/tmp/probe_aec1.bin" },
};

struct kfn {
	ioremap_prot_t  map;
	iounmap_t       unmap;
	filp_open_t     open;
	filp_close_t    close;
	kernel_write_t  write;
};

static int dump_one(const struct kfn *k, const struct target *t)
{
	static const char hdr[] = "DALIPROBE3";
	void *va, *fp;
	ssize_t n;
	loff_t pos = 0;

	va = k->map((phys_addr_t)t->pa, (size_t)PA_SIZE, PAGE_KERNEL);
	if (!va)
		return -ENOMEM;

	fp = k->open(t->path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
	if ((unsigned long)fp > (unsigned long)-4096UL) {
		k->unmap(va);
		return (int)(long)fp;
	}

	k->write(fp, hdr, sizeof(hdr) - 1, &pos);
	n = k->write(fp, va, (size_t)PA_SIZE, &pos);
	k->close(fp, NULL);
	k->unmap(va);

	return n > 0 ? 0 : -EIO;
}

/* 写标记：每 4KB 页首写 magic，尾再写 ~magic，便于判断是否被部分覆盖 */
static int mark_one(const struct kfn *k, const struct target *t)
{
	void *va, *fp;
	u32 *p;
	unsigned long off;
	loff_t pos = 0;
	char buf[64];
	int len;

	va = k->map((phys_addr_t)t->pa, (size_t)PA_SIZE, PAGE_KERNEL);
	if (!va)
		return -ENOMEM;

	p = (u32 *)va;
	for (off = 0; off < PA_SIZE; off += 0x1000) {
		p[off / 4] = (u32)WR_MAGIC;
		p[(off + 0x1000) / 4 - 1] = ~(u32)WR_MAGIC;
	}

	/* 立刻回读校验，确认写入真的落到 DRAM 而不是被丢掉 */
	len = scnprintf(buf, sizeof(buf), "write %#lx: [0]=%#x last=%#x\n",
			t->pa, p[0], p[(PA_SIZE / 4) - 1]);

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

	for (i = 0; i < ARRAY_SIZE(targets); i++) {
		int r = p_write ? mark_one(&k, &targets[i])
				: dump_one(&k, &targets[i]);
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
MODULE_DESCRIPTION("dali physical memory probe/marker");
