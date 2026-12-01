#ifndef INFLATE_H
#define INFLATE_H
#include <stdint.h>

/* 解压 gzip 流到 dst（容量 cap）。成功返回解压字节数，失败返回 -1。
 * kick != NULL 时每处理 1 MB 输出调用一次（喂狗用）。 */
long gunzip(void *dst, unsigned long cap, const void *src, unsigned long len,
            void (*kick)(void));

#endif
