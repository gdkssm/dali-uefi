# dali BootShim Phase 0 —— aarch64 裸机载荷
# 产出 Image（带 arm64 头）、Image.gz（LK 唯一认可的格式）
CROSS  ?= aarch64-linux-gnu-
CLANG  ?= 0

ifeq ($(CLANG),1)
CC      := clang --target=aarch64-linux-gnu
LD      := ld.lld
CFLAGS  := -O2 -ffreestanding -fno-stack-protector -fno-pic -mgeneral-regs-only -Wall
LDFLAGS := -T link.ld -nostdlib --no-dynamic-linker -static
OBJCOPY := $(CROSS)objcopy
else
CC      := $(CROSS)gcc
LD      := $(CROSS)ld
CFLAGS  := -O2 -ffreestanding -fno-stack-protector -fno-pic -fno-builtin -mgeneral-regs-only -Wall
LDFLAGS := -T link.ld -nostdlib -static
OBJCOPY := $(CROSS)objcopy
endif

all: Image.gz

start.o: start.S
	$(CC) $(CFLAGS) -c $< -o $@

shim.o: shim.c
	$(CC) $(CFLAGS) -c $< -o $@

shim.elf: start.o shim.o link.ld
	$(LD) $(LDFLAGS) -o $@ start.o shim.o

Image: shim.elf
	$(OBJCOPY) -O binary $< $@
	@python3 check_hdr.py $@

Image.gz: Image
	gzip -9 -n -c $< > $@
	@ls -l Image Image.gz

clean:
	rm -f *.o shim.elf Image Image.gz

.PHONY: all clean
