CROSS ?= aarch64-linux-gnu-
CC    := $(CROSS)gcc
LD    := $(CROSS)ld
OC    := $(CROSS)objcopy

CFLAGS := -O2 -ffreestanding -fno-stack-protector -fno-pic -mgeneral-regs-only \
          -march=armv8-a -Wall -Wextra -nostdlib -fno-builtin $(EXTRA_CFLAGS)
LDFLAGS := -T link.ld -nostdlib -static --no-dynamic-linker

KERNEL ?= payload/kernel_Image.gz
INITRD ?= payload/initrd.gz
DTB    ?= payload/dtb
OBJS := start.o shim.o fdt.o jump.o telemetry.o inflate.o payload.o

all: Image

payload.o: payload.S $(KERNEL) $(INITRD) $(DTB)
	$(CC) $(CFLAGS) -c $< -o $@

%.o: %.c fdt.h inflate.h
	$(CC) $(CFLAGS) -c $< -o $@

%.o: %.S
	$(CC) $(CFLAGS) -c $< -o $@

Image: $(OBJS) link.ld
	$(LD) $(LDFLAGS) -o shim.elf $(OBJS)
	$(OC) -O binary shim.elf $@
	python3 check_hdr.py $@

clean:
	rm -f *.o shim.elf Image
