/* 内嵌载荷：用 .incbin 直接粘进镜像，避免 objcopy 段在链接后变空 */
    .section .kernel, "a", %progbits
    .balign 4096
    .global __kernel_start
    .global __kernel_end
__kernel_start:
    .incbin "payload/kernel_Image.gz"
__kernel_end:

    .section .initrd, "a", %progbits
    .balign 4096
    .global __initrd_start
    .global __initrd_end
__initrd_start:
    .incbin "payload/initrd.gz"
__initrd_end:

/* 自己的 DTB：LK 传进来的厂商 DT 用不了，必须换成我们编的 dali DTS */
    .section .dtb, "a", %progbits
    .balign 4096
    .global __dtb_start
    .global __dtb_end
__dtb_start:
    .incbin "payload/dtb"
__dtb_end:
