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

    /* 内核与 initrd 由 objcopy 生成的段，2 MiB 对齐 */
    .kernel : ALIGN(0x200000) {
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
    __payload_size = (__image_end + 0x1FFFFF) & ~0x1FFFFF;

    .bss : ALIGN(16) {
        __bss_start = .;
        *(.bss*) *(COMMON)
        __bss_end = .;
        . = ALIGN(16);
        . += 0x40000;
        __stack_top = .;
    }

}
