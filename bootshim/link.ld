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

    /* 内核放在 2 MiB 对齐处；LK 跳到镜像基址执行我们的代码 */
    .kernel : ALIGN(0x200000) {
        __kernel_start = .;
        KEEP(*(.kernel))
        __kernel_end = .;
    }

    /* 内核启动会清零 [base+0x200000, base+0x200000+image_size)，
     * 因此 initrd 必须落在这之后再往后留一点，原地使用、不做拷贝。 */
    . = ALIGN(0x200000);
    . += 0x1800000;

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
