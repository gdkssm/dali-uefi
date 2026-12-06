ENTRY(_start)
SECTIONS
{
    . = 0;
    __image_start = .;

    .text : {
        *(.text.head)
        *(.text*)
    }

    .rodata : ALIGN(8) { *(.rodata*) }

    /* 内核以 gzip 内嵌，只在镜像里占位，解压目标由 shim 决定（0x90000000），
     * 所以这里不需要 2 MiB 对齐，也不必为内核预留清零区 —— 越紧凑越好，
     * 整个镜像必须 < 0x1088000 才能保住 boot_b 的 vbmeta 原位。 */
    .kernel : ALIGN(0x1000) {
        __kernel_start = .;
        KEEP(*(.kernel))
        __kernel_end = .;
    }

    .initrd : ALIGN(0x1000) {
        __initrd_start = .;
        KEEP(*(.initrd))
        __initrd_end = .;
    }

    .data : ALIGN(8) { *(.data*) }

    __image_end = .;
    __payload_size = __image_end;

    .bss : ALIGN(16) {
        __bss_start = .;
        *(.bss*) *(COMMON)
        __bss_end = .;
        . = ALIGN(16);
        . += 0x40000;
        __stack_top = .;
    }
}
