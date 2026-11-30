/* 内嵌载荷：用 .incbin 直接粘进镜像，避免 objcopy 段在链接后变空 */
    .section .kernel, "a", %progbits
    .balign 4096
    .global __kernel_start
    .global __kernel_end
__kernel_start:
    .incbin "payload/kernel_Image"
__kernel_end:

    .section .initrd, "a", %progbits
    .balign 4096
    .global __initrd_start
    .global __initrd_end
__initrd_start:
    .incbin "payload/initrd.cpio.gz"
__initrd_end:
