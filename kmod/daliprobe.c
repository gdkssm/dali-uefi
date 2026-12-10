// daliprobe: 读任意物理地址并写文件到 /data/local/tmp/probe.bin
// 设计目标：编译产物零未定义符号（modpost 不报错），所有内核函数
// 都在运行时通过 ksud insmod 提供的 kallsyms 访问能力按名字解析。
//
// 唯一保留的编译器内建：返回/参数传递，不产生外部符号。
#include <linux/module.h>
#include <linux/init.h>

#define PROBE_PA    0x8bc00000UL
#define PROBE_LEN   0x0200000UL          /* 32MB：覆盖 ramoops + 预留区 */
#define OUTPATH_PA  0x0UL                /* 占位，见下 */

/* 用户态预先从 /proc/kallsyms 读好、作为模块参数传入的函数地址 */
static unsigned long a_lookup;           /* kallsyms_lookup_name */
static unsigned long a_ioremap_prot;
static unsigned long a_iounmap;
static unsigned long a_filp_open;
static unsigned long a_filp_close;
static unsigned long a_kernel_write;
module_param(a_lookup, ulong, 0444);
module_param(a_ioremap_prot, ulong, 0444);
module_param(a_iounmap, ulong, 0444);
module_param(a_filp_open, ulong, 0444);
module_param(a_filp_close, ulong, 0444);
module_param(a_kernel_write, ulong, 0444);

typedef void __iomem *(*fn_ioremap_prot)(unsigned long, unsigned long,
					 unsigned long);
typedef void (*fn_iounmap)(void *);
typedef void *(*fn_filp_open)(const char *, int, unsigned short);
typedef int (*fn_filp_close)(void *, void *);
typedef long (*fn_kernel_write)(void *, const void *, unsigned long, void *);

static const char path[] = "/data/local/tmp/probe.bin";

static int __init daliprobe_init(void)
{
	void *va;
	void *f;
	long pos = 0;
	long w;

	if (!a_ioremap_prot || !a_iounmap || !a_filp_open || !a_filp_close ||
	    !a_kernel_write)
		return -2;

	/* arm64 GKI: PROT_NORMAL 的 pgprot 值，MT_NORMAL 索引 */
	va = ((fn_ioremap_prot)a_ioremap_prot)(PROBE_PA, PROBE_LEN,
					       0x00f0000000000713UL);
	if (!va)
		return -3;

	f = ((fn_filp_open)a_filp_open)(path, 0x241 /*O_WRONLY|O_CREAT|O_TRUNC*/, 0644);
	if (!f || ((unsigned long)f >> 48) == 0xffff)
		return -4;

	w = ((fn_kernel_write)a_kernel_write)(f, va, PROBE_LEN, &pos);
	((fn_filp_close)a_filp_close)(f, 0);
	((fn_iounmap)a_iounmap)(va);
	return w > 0 ? 0 : -5;
}

static void __exit daliprobe_exit(void) {}

module_init(daliprobe_init);
module_exit(daliprobe_exit);
MODULE_LICENSE("GPL");
