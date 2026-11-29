CROSS ?= aarch64-linux-gnu-
CC    := $(CROSS)gcc
LD    := $(CROSS)ld
OC    := $(CROSS)objcopy

CFLAGS := -O2 -ffreestanding -fno-stack-protector -fno-pic -mgeneral-regs-only \
          -march=armv8-a -Wall -Wextra -nostdlib -fno-builtin
LDFLAGS := -T link.ld -nostdlib -static --no-dynamic-linker

KERNEL ?= payload/kernel_Image
INITRD ?= payload/initrd.cpio.gz
OBJS := start.o shim.o fdt.o kernel.o initrd.o

all: Image

kernel.o: $(KERNEL)
	cp -f $< kernel.bin
	$(OC) -I binary -O elf64-littleaarch64 -B aarch64 \
	      --rename-section .data=.kernel,alloc,load,readonly,code kernel.bin $@

initrd.o: $(INITRD)
	cp -f $< initrd.bin
	$(OC) -I binary -O elf64-littleaarch64 -B aarch64 \
	      --rename-section .data=.initrd,alloc,load,readonly,code initrd.bin $@

%.o: %.c fdt.h
	$(CC) $(CFLAGS) -c $< -o $@

%.o: %.S
	$(CC) $(CFLAGS) -c $< -o $@

Image: $(OBJS) link.ld
	$(LD) $(LDFLAGS) -o shim.elf $(OBJS)
	$(OC) -O binary shim.elf $@
	python3 check_hdr.py $@

clean:
	rm -f *.o shim.elf Image
