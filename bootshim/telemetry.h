#ifndef TELEMETRY_H
#define TELEMETRY_H

#include <stdint.h>

/* 把文本写进 ramoops console 环缓冲尾部，Android 起来后可读
 * /sys/fs/pstore/console-ramoops-0 里的 "DALI:" 行作为证据。 */
void tm_log(const char *s);
void tm_hex(uint64_t v);

/* 依据 PE 头求内核真实入口（.text 节 RVA），非 PE 镜像则返回 base */
uint64_t kernel_entry(uint64_t base);

#endif
