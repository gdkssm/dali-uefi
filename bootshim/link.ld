ENTRY(_start)

SECTIONS
{
    . = 0;
    __image_start = .;

    .text : ALIGN(16) {
        *(.text.head)
        *(.text .text.*)
    }

    .rodata : ALIGN(8) { *(.rodata .rodata.*) }
    .data   : ALIGN(8) { *(.data .data.*) }

    . = ALIGN(8);
    __image_end = .;

    .bss (NOLOAD) : ALIGN(16) {
        *(.bss .bss.*)
        *(COMMON)
    }

    . = ALIGN(16);
    . += 0x10000;               /* 64 KiB 栈 */
    __stack_top = .;

    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}

ASSERT(__image_end - __image_start <= 0x100000, "payload exceeds 1 MiB image_size")
