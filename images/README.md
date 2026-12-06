# 闀滃儚瀛樻。锛坸z 鍘嬬缉锛岃В鍘嬶細`xz -dk *.xz`锛?
鍏ㄩ儴涓鸿澶囧垎鍖哄師濮嬮暅鍍忥紝鍙洿鎺?`dd` 鍐欏洖瀵瑰簲鍒嗗尯銆?
| 鏂囦欢 | md5锛堝師闀滃儚锛?| 鍒嗗尯 | 璇存槑 |
|---|---|---|---|
| `boot_b_p35.img.xz` | `060fe15f256fe9a5938e5324750489d7` | boot_b | 鑷紪 gzip 鍐呮牳锛堟棤鍐呭缓 initramfs锛夛紝涓婁竴鐗堝湪鐢?|
| `boot_b_p58.img.xz` | `59817394c3f40c8f30f1c765d87a905d` | boot_b | run 9 (`ce50cae`)锛歚ufshcd_core_init` 鏀瑰悕缁曢粦鍚嶅崟锛涘緟鍒峰啓楠岃瘉 UFS probe |
| `init_boot_b_orig.img.xz` | `120e7d3e1ca84348531ad015dbe1c71a` | init_boot_b | 鍘熷巶锛屽洖婊氱敤 |
| `init_boot_b_p37.img.xz` | `844355cdd6a61255ed9e49e1a7387492` | init_boot_b | 棣栦釜璺戦€?busybox rootfs 鐨勭増鏈?|
| `init_boot_b_p50.img.xz` | `ba98c8c8e1a8e1fd225abd6bd60f82af` | init_boot_b | depmod 椤哄簭鍔犺浇妯″潡 |
| `init_boot_b_p54.img.xz` | `e4176754326ba0ea644382e0efa35464` | init_boot_b | 棣栨鍏ㄥ UFS/ISE 妯″潡鍔犺浇锛堥『搴忔湁璇紝4 涓け璐ワ級 |
| `init_boot_b_p55.img.xz` | `c4990bb4afffb4bae196f51c0012c9fa` | init_boot_b | 澶氶亶鍔犺浇锛屼粛缂?`mtk-ise-mailbox` |
| `init_boot_b_p56.img.xz` | `aa2e77a5a4cf1be66822505e85b1099a` | init_boot_b | 妯″潡鍏ㄩ儴鍔犺浇鎴愬姛锛孶FS 鏈粦瀹?|
| `init_boot_b_p57.img.xz` | `f4fd22bd34d1f4adc89a016fcf42ce18` | init_boot_b | 璇佹槑鍗＄偣鏄?`ufshcd_core_init` 琚?LK 榛戝悕鍗曡烦杩?|
| `init_boot_b_p130.img.xz` | `1d2f9c78a74e1537059d5026dc0b48dc` | init_boot_b | 璺?dump 妯″潡 + debugfs deferred 瀹氫綅 |
| `init_boot_b_p131.img.xz` | `cce8d7e19645daf63a76621aa3f70e86` | init_boot_b | 淇妯″潡椤哄簭锛堟湭楠岃瘉锛?|
| `init_boot_b_p142.img.xz` | `2a94a8a8ab90f498b57c8903b48ebc07` | init_boot_b | **UFS 鎵撻€?*锛氬閬嶅姞杞?+ 榛戝悕鍗曪紝`/dev/sdc` 鍙 96 涓垎鍖?|
| `misc_b_try1.img.xz` | `0fc826b5aa2633a000a2466abceff922` | misc | B 妲戒竴娆″皾璇曪紙prio 15, retry 1锛夛紝娴?B 妲藉墠蹇呭啓 |

鍘熷巶 `boot_b`锛坄6c7640b978282acde08ab63907bc603f`锛変笌 `vendor_boot_b`锛坄872d75bb280ce6c96f42878d6cb184b1`锛変綋绉ぇ锛?0MB+锛夛紝鏈叆搴擄紱boot_b 鍙€氳繃 p35 闀滃儚 + `kernel/mkboot.py` 鍐嶇敓銆?
鏍￠獙锛歚md5sum -c MD5SUMS`锛堥拡瀵硅В鍘嬪悗鐨?.img锛夈€?