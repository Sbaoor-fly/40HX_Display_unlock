本目录中的脚本与二进制来自以下开源仓库/上游发行包（MIT License 或原作者条款）。
v1.7.0 起工具同步上游官方 v3.3.0（目录 v330/）；旧目录 v321/、v320/ 已移除（工具不再内置旧版本组件）。
===============================================================================
0) 上游 v3.3.0 官方组件（v1.7.0 起内置，目录 v330/）
===============================================================================
来源：上游 Cyridd/cmpunlocker v3.3.0 官方 Release 包 CMP40HX-Windows-v3.3.0.zip
      （tag v3.3.0，commit 0ad8a5752df609683a3766d6a9a05327bd909245；
       zip 7,994,396 字节，SHA256 f8b9414481b0739ec4e99f91613650c51a187dd5983535879c22240b7b7f6716）
      三个 exe 为官方发布二进制（非本地编译），原样内置并做 SHA256 校验。

  v330/40HXInstaller.exe
    8,523,776 字节
    SHA256 e079df60cfb490b91674021588a7e423492f90988868fee668eed193bec1cc34
    v3.3.0 官方安装器：-y -silent -lang zh 完整安装；显示栈（V19 / J1 DP++ / RTX 2070 软件 VBIOS）、
    -display-enable / -display-enable-swap / -display-enable-dpplus(-gsp) / -display-enable-gsp / -display-enable-nogsp、
    -display-status / -display-disable、-devid-swap / -nodevid-swap、-rebar / -norebar、-audio / -noaudio（AUDIO.CFG）、
    -gen3 / -gen2-only / -gen3-disable / -gen3-status / -gen3-delay-ms、-status / -uninstall。
    已移除 -gen3-enable / -gen2-enable / -task；NOLOG.CFG 由 EFI 读取（安装器保留已有 AUDIO/REBAR/NOLOG 策略）。

  v330/40HXCheck.exe
    7,583,232 字节
    SHA256 3d3b639f9ac18cd7a68900326476be51c2c775bbb28f4df54526df2d85bfd766
    v3.3.0 官方检查器：新 GUI + -json / -benchmark / -json -benchmark（PCIe 带宽基准、负载前后链路、
    SM/RT、INT8/FP16 算力、ReBAR BAR1）；本工具“实用工具 → PCIe 基准测试”使用。

  v330/40HXUninstaller.exe
    3,815,936 字节
    SHA256 33d059497c8f75e092250403fa4f43f47d94282266df607891e46bf311caf364
    v3.3.0 官方卸载器：-y -silent -lang zh（卸载 EFI / 启动项，并按需处理 NOLOG.CFG / AUDIO.CFG）。

  v330/efi/40HXUNLK-v3.3.0-full.efi
    547,840 字节
    SHA256 09877371bd0e4c01bf14a0a0667611b3bc191b6d613b24cfeb3a2e1230740dc4
    上游官方 v3.3.0 FULL EFI：算力 / RT / Gen3 + 显示配置 + DEVID + 内置 HDA 音频（AUDIO.CFG）+ EFI 日志开关（NOLOG.CFG）。

  v330/efi/40HXUNLK-v3.3.0-sm.efi
    551,424 字节
    SHA256 313db4d98f7acc43a21565e6d64c5f84b8ac7efab5047b1b0df26a486df6ccbc
    本地自编译 v3.3.0 FULL EFI（非上游官方发布）：基于上游 v3.3.0 源码（MIT，Copyright (c) 2026 Cyridd），
    只新增 SM.CFG 运行时开关（CMP40HX_SM_UNLOCK_V1=1/0：开启 +2 SM 解锁 → 36 SM；关闭保持 34 SM），
    其余与官方 v3.3.0 一致（含官方音频 / NOLOG）。源码补丁沿用 cmpunlocker-v3.2.1-sm-toggle.patch（4 处 hunk 需按 v3.3.0 手动合并），
    Rust 1.100.1 工具链 `cargo build --locked --offline --release --target x86_64-unknown-uefi -p cmp40-efi --bin cmp40-unlock-full --features unlock`。

  v330/v19/cmp40hx_v19.bin
    327,168 字节（SHA256 dfe7ed94af32ba160c79ca43cbbfd66d9cb77dbb5741d1772b27299b0f838e84，与 v3.2.1 相同）
  v330/display/patch_vbios.py
    SHA256 dfb71536a8e5c5e4189f1230c20791e7b7296f189a3f97d15015db8fd615465b（V19 / DP++ 生成与补丁，官方 3.3.0）
  v330/display/verify_display_state.py
    SHA256 5049dbc2fac9ed8621d439cf9bcbb79746d9797cb2c7a341520128c5ce86196c（显示状态验证，官方 3.3.0）
  v330/display/LICENSE
    V19 / DP++ 镜像许可（MIT）
  v330/README-upstream-v3.3.0.md / README-package-v3.3.0.md / HDA_AUDIO-upstream-v3.3.0.md /
  v330/EFI_RECOVERY-upstream-v3.3.0.md / FORK_CHANGES-upstream-v3.3.0.md / SHA256SUMS-upstream-v3.3.0.txt
    上游官方 3.3.0 说明、音频说明、恢复指南、变更摘要与哈希清单（原样附带）。

===============================================================================
（以下为历史记录：v3.2.1 / v3.2.0 组件已在 v1.7.0 从本目录移除）
===============================================================================
1) 上游 v3.2.1 + 7d56b33 组件（v1.4.8 内置 v3.2.1；v1.5.0 内置 7d56b33，目录 v321/）
===============================================================================
来源：上游 Cyridd/cmpunlocker（MIT）：
      - v3.2.1 tag（commit 7fbf611）发布包 CMP40HX-Windows-v3.2.1 提供官方 v3.2.1 FULL EFI、V19 VBIOS 等；
      - 提交 7d56b33 “Add J1 DP++ and optional GSP support to the Windows installer”（2026-12-28）提供
        J1 DP++ 安装器改动与 display/*.py 更新；该提交没有改动 EFI；
      - 40HXInstaller / 40HXCheck / 40HXUninstaller 三个 exe 由本地按 7d56b33 源码自行编译（非上游 Release 二进制）：
        Go 1.27.5，CGO_ENABLED=0，GOOS=windows，GOARCH=amd64，-trimpath -ldflags="-H=windowsgui -s -w"；
        上游 go test（40hxcore / display / inst40hx / check40x）全部通过。上游 main 在 7d56b33 之后的提交
        （ACP=936 / 注释过滤 / 文档）未纳入。

  v321/40HXInstaller.exe
    8,924,160 字节
    SHA256 af22461eeab115ee0182f4ae9c3efc43cc849b63d8f71e5b0c3322c0d4d468cc
    v3.2.1+DP++ 安装器（上游 7d56b33 源码自编译）：-y -silent -lang zh（部署 FULL EFI 到 \EFI\40HX\40HXUNLK.EFI 与
    \EFI\Boot\bootx64.efi，原文件备份 bootx64.efi.40hx.bak，注册启动项 “40HX Unlock”）；
    -gen3-enable / -gen3 / -gen3-delay-ms <200..60000> / -gen3-status / -gen2-only / -gen2-enable；
    -rebar；-devid-swap / -nodevid-swap；
    -display-enable / -display-enable-swap <V19> / -display-enable-swap-gsp <rom|v19> /
    -display-enable-dpplus <rom|v19>（J1 被动 DP→HDMI，1F0B / 1F06 / 1F07，GSP 关）/
    -display-enable-dpplus-gsp <rom|v19>（仅 1F06 / 1F07，GSP 开）/
    -display-disable / -display-status；
    -pcie-resume <dddd:bb:ss.0>（清除 PCIe 暂停）。
    内置 V19 生成：接受 327,168 B 原厂 ROM、1,047,040 B 整卡 dump 或已生成 V19（DP++ 选项额外接受已生成的 DP++ 镜像）；
    支持 90.06.67.00.06（→ V19 dfe7ed94… / DP++ 8664544f…）与 90.06.67.00.04
    （→ V19 b295b4ac… / DP++ 46842511…）两个变体。
  v321/40HXCheck.exe
    4,844,032 字节
    SHA256 b5160fb25f5f93c669be82813f56dabc5e96721380dd0ff17fab21af3a436e42
    只读状态检查器（工具在 verify_all 中按需调用 -json；含 pcie.logon_target_gen 字段；7d56b33 源码自编译）。
  v321/40HXUninstaller.exe
    4,359,680 字节
    SHA256 cae96d12a12a2dcf5e6be9534501ca9556e2004fd55ffab4c02ec105a6c67d10
    官方卸载器（-y -silent；7d56b33 源码自编译）：移除部署的 EFI、启动项并恢复 bootx64.efi 备份。
  v321/efi/40HXUNLK-v3.2.1-full.efi
    513,024 字节
    SHA256 627fa2c011786562064f837a6f47c98db3143bb5ac4ae01295cd14e1f849f648
    上游官方 v3.2.1 FULL EFI（算力 / RT / PCIe Gen3 / ASUS 显示解锁 / DEVID 切换）；
    默认（勾选“开启 SM 解锁”，SM.CFG=1）使用。
  v321/efi/40HXUNLK-v3.2.1-sm.efi
    513,536 字节
    SHA256 ecefa104d1509dbb85dd3ad965694da5fd12c80e91d4c476a278b507ed7d8b0a
    本地自编译 v3.2.1 FULL EFI（非上游官方发布）：基于上游 v3.2.1 源码（MIT，Copyright (c) 2026 Cyridd），
    仅新增运行时 SM 解锁开关：ESP \EFI\40HX\SM.CFG（CMP40HX_SM_UNLOCK_V1=1 开 / =0 关；
    加载参数 --no-sm-unlock / --sm-unlock 优先）。关闭时跳过 TPC +2 SM 解锁循环，保持 34 SM
    （DEVID 自动 → 1F06 RTX 2060 SUPER），显示 / DISPLAY.CFG / DEVID / Gen3 / ReBAR 逻辑与官方一致；
    开启时行为与官方 36 SM 一致。代码补丁：cmpunlocker-v3.2.1-sm-toggle.patch；
    许可全文：LICENSE-upstream-cmpunlocker.txt。仅在取消勾选“开启 SM 解锁”时由工具部署。
  v321/v19/cmp40hx_v19.bin
    327,168 字节
    SHA256 dfe7ed94af32ba160c79ca43cbbfd66d9cb77dbb5741d1772b27299b0f838e84
    上游 V19 原版 VBIOS 镜像（J5 HDMI 2.0b + J1 原生 DP 1.4a，与 v3.2.0 相同）；
    由官方 -display-enable 写入，工具可再就地打“高刷显存恒频补丁”（12 字节 + ROM[3] 校验和，
    打完后 SHA256 3f9435842bc75e8aaa243b75a7258d61c7b392f77d865c9c9bddd2842aa83a7a；
    幂等、可逆；仅 90.06.67.00.06 变体支持，0.04 变体不支持恒频补丁）。
    v1.5.0 / 上游 7d56b33 新增 J1 DP++ 镜像（被动式 DP→HDMI 转接线；标准 V19 改 8 个块 / 24 字节）：
    0.06 → 8664544fdca8c0f7212a1a8a8cbef1bbb3e93b5a46b99ae410ea3ca595e6e4d9，
    0.04 → 468425115652b02dbedd3ffeee053b74351da4e2fd4f9ec3e709f058946e2ad7；
    0.06 DP++ + 显存恒频补丁 → 45b1069f7ca046dd01798b36798c478d041cdf063005a5e584ae247fb28e7690（幂等、可逆）。
  v321/display/patch_vbios.py
    18,544 字节
    SHA256 f4f159361be224ec62af28d099678bcc7fa45eba7f1d317a8d8e9f472c9cfb89
    上游 7d56b33 显示工具：由原始 VBIOS 生成 V19（v19/v17/v16 档位），新增 --profile dpplus（由标准 V19 生成 J1 DP++ 镜像）。
  v321/display/generate_v19.py
    2,254 字节
    SHA256 f3af2e44752e3ad881ddbc641d56c5360763a89400881cb8af05ad01257b831e
    上游 V19 / DP++ 生成入口（7d56b33 更新；调用 patch_vbios.py）。
  v321/display/verify_display_state.py
    14,891 字节
    SHA256 5f9204f099f008639ef698bd2df4fb7740c47de95907a0b5af2a93e96cd5d611
    上游显示状态验证脚本（只读；与上游 v3.2.1 内容一致，本地为 LF 行尾）。
  v321/display/LICENSE
    1,132 字节
    SHA256 9d899e02b7e99a7fa9ea5cd8a46cc97a281eda4c3cffa7ce9700d10478b9a363
    上游显示工具许可文本（7d56b33 起新增 caot60002/cmp40hx-dpplus 的 MIT 声明）。
  v321/README-upstream-v3.2.1.md
    46,942 字节
    SHA256 5a3533da1f4a20dee662793339fb89bb8c407e126e6296503e610a60501a7521
    上游 windows/README.md（7d56b33，含 J1 DP++ 章节；文件名沿用 v3.2.1 时期）。
  v321/README-package-v3.2.1.md
    11,899 字节
    SHA256 cb25a2b0efc647063a1b23fabab2a6860ab0bcf7f2e8764651e8ec97277709cc
    上游 release-files/README.md（7d56b33）。
  v321/FORK_CHANGES-upstream-v3.2.1.md
    9,428 字节
    SHA256 32adbdb244a81a0c5c866ec7a2d8f29998f30c34929d5f8da5d0e82874dd537c
    上游 windows/FORK_CHANGES.md（7d56b33）。
  v321/EFI_RECOVERY-upstream-v3.2.1.md
    3,843 字节
    SHA256 f13a60feaf1bdc61b05872e28815fa2efaa925145dd644984e1436bc78ab6b26
    上游 EFI 恢复说明。

  --- 旧版 v3.2.0（目录 v320/，保留兼容）---
  v320/40HXInstaller.exe   8,244,736 B  SHA256 333d8259caf204b75ada3459468eeb107f8e7082cbec4b2626d03e4030122707
  v320/40HXCheck.exe       4,067,328 B  SHA256 c36291f5b21e721b63058f23d8427afc0dcd0aa557e0f8b3528d57a6f640b62d
  v320/40HXUninstaller.exe 3,788,288 B  SHA256 50c8dc3f847e57b470105a7ea04bd057d81d6711bed7fcd8c290c31def173e76
  v320/efi/40HXUNLK-v3.2.0-full.efi  513,024 B  SHA256 f2fb02a6e8f8683e5709b4c92725b58cfda77d0dbf41825b89f59fe0c2e31c2f
  v320/v19/cmp40hx_v19.bin           327,168 B  SHA256 dfe7ed94af32ba160c79ca43cbbfd66d9cb77dbb5741d1772b27299b0f838e84
  v320/display/patch_vbios.py        15,911 B   SHA256 08fbdcd6d41a84c68caff2ae55969987596fbdcafa34603f94b6755a598283f8
  v320/display/verify_display_state.py 15,429 B SHA256 963ca0a14bdbf662e07162eab54fc3cbae3122f14230c29bb587940be5627daf
  v320/display/LICENSE               1,102 B    SHA256 574d5e4120de24bd5c1ad08354152072955500c7ca1ecbef163b821de18624dd
  v320/README-upstream-v320.md       21,726 B   SHA256 38ac70a3b688c668589e888a68bfa0037a1fc6f352809190c54cd468a86c87ea
  v320/修复指南-upstream-v320.md      38,932 B   SHA256 b07c1f7387347269db16380cd450c1fb1490a33d28eed06eba155e429f92540f
  （v1.4.8 起运行时优先使用 v321/，v320/ 仅在自检中要求存在以保持向后兼容。）

  说明：v1.4.0 起不再内置旧的 40HXInstaller-v3.1.5.exe、旧 efi/ 目录（三个自编译 EFI）以及
  旧的 patch_vbios.py / verify_display_state.py 顶层副本；全部改由 v321/（及 v320/）提供。

===============================================================================
2) 上游 PoC 脚本与补丁（沿用自 v1.3.x）
===============================================================================
来源：https://github.com/cat3399/cmp40hx-display-unlock （MIT）
      同步提交 4312b98（2026-12-24，V19 / J1 原生 DP 1.4a 与高刷 WIP）
      许可证全文：LICENSE-upstream-cat3399.txt
      上游项目：https://github.com/Cyridd/cmpunlocker （MIT；v3.0.0 / v3.1.0 源码）

  uefi_boot_helper.py（本地增强）：
    - --cancel-next 在 BootNext 不存在时不报错；
    - 新增 --remove-daily：从 BootOrder 移除并删除 40HX 解锁启动项；
    - --install-daily 不再写 BootNext（只写 BootOrder[0] 并回读），避免部分主板重置；
    - v1.4.0 起工具的一键流程改用官方 40HXInstaller 注册 “40HX Unlock” 启动项，
      uefi_boot_helper.py 仅保留给旧启动项清理/兼容路径使用。
  cmpunlocker-v3.0.0-pdisp-7gate.patch / cmpunlocker-v3.1.0-0001..0003 /
  cmpunlocker-v3.1.5-display-swapfix.patch：
    源码构建参考补丁（v1.4.0 起不用于部署，仅保留供“从源码构建 EFI”高级入口与对照阅读）。
  cmpunlocker-v3.2.1-sm-toggle.patch（v1.4.8 新增）：
    相对上游 tag v3.2.1（windows/efi-rust）的源码补丁（5 个文件：core/src/fuse.rs、core/tests/fuse.rs、
    app/src/policy.rs、app/src/fuse.rs、app/src/unlock.rs），实现 SM.CFG 运行时开关与单元测试；
    用于构建 v321/efi/40HXUNLK-v3.2.1-sm.efi（Rust 1.100.1，目标 x86_64-unknown-uefi，
    cargo build --locked --offline --release --target x86_64-unknown-uefi -p cmp40-efi
    --bin cmp40-unlock-full --features unlock，PYTHON 指向 Python 3）。
  cmpunlocker-v3.2.1-probe.patch（只读 HDA 音频探测，2026-12-31 新增）：
    在 v3.2.1 + sm-toggle 补丁基础上再应用的源码补丁（6 个文件：core/src/pci.rs、
    app/src/hardware.rs、app/src/lib.rs、app/Cargo.toml、新增 app/src/probe.rs 与 app/src/probe_bin.rs），
    实现只读探测 EFI：只读 PCI 配置与 BAR0 寄存器（0x8A000 / 0x8A008 / 0x88488 / 0x8800C / 0x8A15C 等），
    日志追加到 \EFI\40HX\PROBE.TXT，然后链式启动 \EFI\40HX\40HXUNLK.EFI；不写任何 GPU 寄存器
    （仅固件未开 BAR0 内存解码时置位 PCI Command 的 Memory Space 位，日志会记录）。
    用于构建 v321/efi/40HXPROBE.EFI（cargo build ... --bin cmp40-probe --features unlock）；
    95,232 字节，SHA256 71fa1a89f390de847e265f732efa60512060f9799baba198e4bf65050649b8fc。
    部署/读取脚本 CMP40HX-Tool/probe_hda.py；说明见仓库根目录《音频解锁-只读探测说明.md》。
  cmpunlocker-v3.2.1-hda.patch（隐藏 HDA 暴露 + 资源修复实验，2026-12-31 新增；叠在 probe 补丁之上）：
    相对“v3.2.1 + sm-toggle + probe”再应用的源码补丁（4 个文件：app/Cargo.toml、app/src/lib.rs、
    新增 app/src/hda.rs 与 app/src/hda_bin.rs），实现暴露实验 EFI（参照 TuringUnlock 30HX 的
    hda30x.h，v2 流程）：
      1) 7 项前提全部满足且功能 1 仍隐藏时，向 BAR0+0x8A15C 写一次 0x4000000F（易失，重启恢复）；
      2) 带 LoadOption --return-to-bootloader 链式启动 \EFI\40HX\40HXUNLK.EFI，让解锁 EFI 做完
         熔丝/显示/DEVID 解锁后返回（而不是直接进 Windows）；
      3) 解锁后再查功能 1（10DE:10F9 / class 040300）：实机发现第一版写入后 Windows 能枚举到该
         设备，但报 Code 12 资源冲突（根端口非预取内存窗口刚好只有 GPU BAR0 的 16 MiB）；
      4) 若功能 1 可见：把父级根端口（00:01.0）非预取内存窗口向下扩 1 MiB，在新槽位给 fn1 的
         BAR0 分配地址并打开内存解码+总线主控；
      5) 自己加载并启动 Windows Boot Manager（\EFI\Microsoft\Boot\bootmgfw.efi）。
    全部是易失改动（含桥窗口寄存器、fn1 BAR/命令寄存器），不写 VBIOS/熔丝、不做 FLR；日志追加
    \EFI\40HX\HDAEXP.TXT。v1.6.0 起已合并进主工具作日常可选功能（默认不勾；界面“解锁音频输出（HDA 暴露 · 实验性）”
    或“启用音频输出 / 关闭音频输出”，由 core.ensure_audio_boot_first 把 “40HX HDA” 常驻 BootOrder 第一位）。
    用于构建 v321/efi/40HXHDA.EFI（cargo build ... --bin cmp40-hda --features unlock）；
    103,936 字节，SHA256 74841d615347acbb97e82d6c5b2b6a48dd60693bffe7d2c8df254d3789b62505。
    （注：应用本补丁后源码树多了 hda 模块，再编 cmp40-probe 会得到 95,744 字节 / 600a05df…，
    逻辑与已发布的 40HXPROBE.EFI 相同；仓库发布的 40HXPROBE.EFI 仍是仅 probe 补丁的构建。
    另：hda.rs 在 v1.6.1 又追加了合并版用的 merged_header / commit_log 等，再编 cmp40-hda 哈希会变，
    仓库的 40HXHDA.EFI 仍是本节的旧构建。）
    部署/读取脚本 CMP40HX-Tool/hda_expose.py（研究用；会临时置顶并在 --read 后移出）；说明见
    《音频解锁-只读探测说明.md》第七节（研究流程）与第八节（v1.6.0 已合并进主工具）。
  cmpunlocker-v3.2.1-audio-pr75.patch（v1.6.5 同步上游 PR #75；对应 Cyridd/cmpunlocker#75 的 efi-rust 改动）：
    相对上游 v3.2.1 的源码补丁（5 个文件：app/src/hardware.rs、新增 app/src/hda.rs、app/src/lib.rs、app/src/policy.rs、
    app/src/unlock.rs），音频步骤直接编入默认 FULL EFI（不再有单独 bin/feature），由 \EFI\40HX\AUDIO.CFG
    （CMP40HX_AUDIO_V1=1/0，--no-audio 可覆盖）控制，默认关闭：
      1) 解锁事务前：expose_phase1 复核 7 项门槛并写一次 BAR0+0x8A15C=0x4000000F（易失）；
      2) 解锁事务 + 熔丝 / 显示 / DEVID + ReBAR 完成后：phase2_after_unlock 重查功能 1，可见则扩根端口
         非预取窗口 1 MiB、分配 fn1 BAR0、开内存解码 + 总线主控；
      3) 结果追加 \EFI\40HX\HDAEXP.TXT（CMPUNLOCKER-HDA-CHAIN / RESULT / EXPOSE_SUMMARY），随后照常启动 Windows。
    本工具的自编译音频版 EFI = v3.2.1 + 本补丁 + sm-toggle.patch（SM.CFG 运行时切换）+ probe 探测入口
    （probe.rs/probe_bin.rs，不影响音频/解锁逻辑），产物 v321/efi/40HXUNLK-v3.2.1-audio.efi（540,160 字节，SHA256
    39ae5df6c34bf15517004792d1a43d5d4faf7f32c1b1ecc54f0f4182d680f242；确定性构建）。
    工具侧按勾选刷入不同 EFI：音频开 → 本版 + AUDIO.CFG=1；音频关 → 官方版（开 SM）或自编译 SM 版（关 SM）+ AUDIO.CFG=0；
    旧版独立 “40HX HDA” 启动项会被自动清理。说明见《音频解锁-只读探测说明.md》第九、十节。
  LICENSE-upstream-cmpunlocker.txt：上游 CMPUnlocker 的 MIT 许可全文（Copyright (c) 2026 Cyridd）。

===============================================================================
3) 本地脚本（PowerShell，位于本目录）
===============================================================================
  register_resume_task.ps1（v1.4.0 新增）：
    注册/移除登录任务 “40HX OneClick Resume”（AtLogOn + 25 秒延迟，调用当前程序
    --resume）；局部变量使用 $taskAction，避免与 Action 参数同名冲突。
  register_gen3_task.ps1（v1.4.8 支持 -TargetGen 2|3）：
    以 PowerShell 直接注册/重写 SYSTEM 登录任务 “40HX PCIe Gen3 Bring-up”
    （AtLogOn + 15 秒，动作 “40HXInstaller.exe -gen3 -silent” 或 “-gen2-only -silent”）。
  gen3_retry_run.ps1 / gen3_retry_install.ps1（v1.4.8：-TargetGen 2|3 + 常驻重试 + 自动带 -efi）：
    每轮先快速重试 -FastMinutes 分钟（默认 20，约每 5 秒调用 -gen3 -silent；Gen2 目标为
    -gen2-only -silent），成功即停本轮；没成功则退出本轮，由计划任务每 3 分钟再次触发，
    永不放弃（成功之后仍每 3 分钟复查，Gen3 回退会自动重新应用）。
    install 脚本把任务触发器改为 开机 +45 秒 / 登录 +15 秒 / 唤醒 / 每 3 分钟重复，账户仍为 SYSTEM；
    run 脚本调用安装器时若固定运行目录存在 data\files\40HXUNLK.EFI 则自动追加 -efi，
    使官方 EFI 与自编译 SM 可切换 EFI 均能通过官方安装器的镜像一致性校验。
    Gen3 目标每轮先写回缺失/被重置的 RMPcieLinkSpeed=5，Gen2 目标跳过；
    日志 C:\ProgramData\CMP40HX-Unlock\logs\gen3_retry.log。
  linkspeed_guard_run.ps1 / linkspeed_guard_install.ps1：
    RMPcieLinkSpeed 登录守护（AtLogOn + 5 秒，SYSTEM）；v1.4.8 起检测到任务为 -gen2-only
    模式时自动跳过（日志 “gen2-only mode: skip RMPcieLinkSpeed=0x5 guard”）。
  power_limit_run.ps1 / power_limit_install.ps1（v1.6.4 新增，思路移植自社区 11 代补丁包的
  220W功耗-开启/关闭.cmd，平台无关）：
    install 脚本注册/移除开机任务 “40HX Power Limit 220W”（AtStartup + 20 秒，SYSTEM，
    动作 powershell.exe -File power_limit_run.ps1 -Watts 220）；run 脚本等 nvidia-smi 就绪后
    对每张卡执行 nvidia-smi -i <GPU> -pl <Watts> 并记录回读（日志
    C:\ProgramData\CMP40HX-Unlock\logs\power_limit.log）。功耗上限是易失设置，重启后恢复默认，
    所以每次开机由该任务重设一次。两个脚本保持纯 ASCII（Windows PowerShell 5.1 会把无 BOM 的 UTF-8
    脚本按 ANSI 读取，中文注释可能吞掉换行）；install 脚本里任务动作变量用 $taskAction，不能写 $action
    （变量名不区分大小写，会与 [ValidateSet] 参数 $Action 冲突）。

===============================================================================
4) 文档（assets/docs/）
===============================================================================
  01–07：同步自上游 docs/ 的说明与取证文档（原样，仅作阅读参考）；
  08-上游v3.2.1-修复指南.md、09-上游v3.2.1-说明.md：上游 v3.2.1 说明与修复指南（v1.4.8）。

除上述上游官方组件外，本工具不包含任何 NVIDIA / ASUS 专有驱动文件；
VBIOS/驱动二进制不随仓库分发，请使用自己显卡导出的文件与 NVIDIA 官方驱动安装包。
