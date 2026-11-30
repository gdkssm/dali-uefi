#ifndef TELEMETRY_H
#define TELEMETRY_H

#include <stdint.h>

/* 把日志写进 ramoops console 区，并伪造 persistent_ram_buffer 头，
 * 让下一次启动的内核把它当成"上一轮启动的 console 记录"读出来：
 *   Android 起来后 /sys/fs/pstore/console-ramoops-N，内容是 "DALI: ..." */
void tm_init(void);
void tm_log(const char *s);
void tm_hex(uint64_t v);

/* arm64 Image 入口：offset 0（ccmp 伪装 MZ），+4 是 b primary_entry */
uint64_t kernel_entry(uint64_t base);

#endif
