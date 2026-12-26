本目录中的脚本取自以下开源仓库（MIT License 分发），仅做了以下工具化修改：
1) apply_registry_overrides.ps1、rollback_registry_overrides.ps1（v1.3.0 重写为多设备自适应）：
     Get-ChildItem -Path $classRoot -ErrorAction Stop
   改为 -ErrorAction SilentlyContinue，以跳过显示类键下受 ACL 保护、枚举会抛
   PermissionDenied 的 Properties 子键；并进一步：
   - apply_registry_overrides.ps1：
       * 新增 -DevId 'auto'：扫描 VEN_10DE&DEV_(1F0B|1F07|1F06) 显示类键，结合
         Get-PnpDevice -PresentOnly 在位设备优先选中当前卡；1F06/1F07 仅在带
         SUBSYS_88041043 或 DriverDesc 含 CMP 40HX 时才视为本卡，避免误伤真 RTX 2070/2060S；
       * 写入 vbios（校验 0x4FE00 / 55AA / V19 SHA256）与 17 个 RM DWORD
         （含 RMPcieLinkSpeed=5、EnableGpuFirmware=0 等），删除 RmDisableGsp /
         RmDisableDisplay / EdidLock 风险键；-ForceConnectJ5 写 DevicesConnected=0x100；
       * 写入前由 Python 侧导出全部候选键 .reg 备份；脚本回读 vbios SHA 与关键值。
   - rollback_registry_overrides.ps1：
       * 目标匹配 1F0B，或 1F06/1F07 且带 SUBSYS_88041043 / CMP 40HX 描述；
         v1.3.10：真机切到 1F07 后显示类键的 PNPDeviceID 可能为空，单靠描述会漏目标；
         增加 Enum\PCI 的实机 SUBSYS + Driver→显示类键索引 discovery（等同 core._live_cmp_device_map）；
       * 删除键列表追加 RMPcieLinkSpeed、EnableGpuFirmware；恢复 AdapterType=1 / EnableMsHybrid=1。
2) uefi_boot_helper.py：
   - --cancel-next 在 BootNext 本就不存在时不再报错（直接提示已无 BootNext）；
   - 新增 --remove-daily：从 BootOrder 移除并删除本工具创建的 40HX 解锁启动项
     （按 desc='40HX Display Unlock Test' 或路径含 40hx-diag 识别），供“回滚全部改动”使用；
   - --install-daily 不再写 BootNext（上游原逻辑在写入 BootOrder 后还执行
     write_var("BootNext", slot)）：部分主板固件会在 BootNext 链式启动后把 Windows
     Boot Manager 重置回 BootOrder 第一，导致“设为日常后第二次重启仍黑屏”。现仅写
     BootOrder[0]=解锁槽位并回读校验，同时清除指向本槽位的残留 BootNext（例如之前
     --arm-oneshot 留下的）。
3) 新增本地脚本（v1.3.0，均带语法校验，不修改上游脚本）：
   - linkspeed_guard_run.ps1（v1.3.5）：SYSTEM 登录守护实际脚本；扫描匹配 CMP 40HX 的显示类键
     （VEN_10DE&DEV_1F0B，或 1F07 / 1F06 且带 SUBSYS_88041043 / DriverDesc 含 CMP 40HX），
     把缺失或被重置的 RMPcieLinkSpeed 写回 5（DWORD），日志
     C:\ProgramData\CMP40HX-Unlock\logs\linkspeed_guard.log；不改 vbios / GEN3.CFG / DEVID.CFG。
   - linkspeed_guard_install.ps1（v1.3.5）：注册/移除计划任务 “40HX RMPcieLinkSpeed Guard”
     （AtLogOn + 5 秒延迟，SYSTEM，最高权限，动作 powershell.exe -File linkspeed_guard_run.ps1）。
     v1.3.8 修复注册失败：param 的 [ValidateSet(...)][string]$Action 与局部
     $action = New-ScheduledTaskAction 在 PowerShell 中大小写不敏感同名，赋值 CIM 对象时抛出
     “MSFT_TaskExecAction 不是变量 Action 的有效值”；局部变量已改用 $taskAction。
   - register_gen3_task.ps1：以 PowerShell 直接注册/重写 SYSTEM 登录任务
     “40HX PCIe Gen3 Bring-up”（AtLogOn + 延迟 15 秒，动作 “40HXInstaller.exe -gen3 -silent”），
     避免依赖安装器 CLI（v3.1.5 安装器无 -task；v3.1.0 可回退 -task -y）。
   - gen3_retry_run.ps1：改写自整合包 gen3-retry-run.ps1 的“成功即停”重试包装：
     每 ~5 秒调用 40HXInstaller.exe -gen3 -silent，最多 20 分钟；
     检测 C:\ProgramData\40HXUnlock\gen3_status.txt 的 SUCCESS: 或候选安装器日志中的
     cur=Gen3 / already running at Gen3 / SUCCESS: 即停止；日志写
     C:\ProgramData\CMP40HX-Unlock\logs\gen3_retry.log。
     v1.3.5 起每轮先调用内联 Sync-CmpLinkSpeed 把缺失/被重置的 RMPcieLinkSpeed=5 写回全部 CMP 候选键。
   - gen3_retry_install.ps1：改写自整合包 gen3-retry-install.ps1 的安装/还原器：
     -Action Install 保留原触发器/账户，仅把任务动作换为 powershell.exe -File gen3_retry_run.ps1；
     -Action Restore 还原为 “40HXInstaller.exe -gen3 -silent”；均回读校验。
4) 内置 EFI 与参考补丁（v1.3.0 引入，v1.3.4 起只保留本工具自己构建的三个 EFI，
   与 release 目录三个 .efi 为同一份）：
   - efi/40HXUNLK-v3.1.5-allinone-silent-display.efi：477,184 字节，
     SHA256 7b33f33992cd7671bd578275375cfc810e845e35eb6e9f3087114e7f8ea2e8c9；
     本地融合构建（v3.1.5 + 7-Gate 合并版 gen3.rs + J5 交权 + 默认静默 + TPC +2 SM + DEVID）。
   - efi/40HXUNLK-v3.1.0-silent-display.efi：469,504 字节，
     SHA256 9001e272ed6527b245bb00f7ab9f6eab06a060c3265d4b2333080e11b2ee784f；
     本机以 Rust 1.100.1 对上游 v3.1.0 + 0001/0002/0003 补丁构建的静默 7-Gate 版本。
   - efi/40HXUNLK-v3.0.0-7gate-display.efi：480,256 字节，
     SHA256 769e5665d5f5d4fd923fd36a363c922491a42e64978f29c6ac5f71acc2f8b77b；
     本机自编译 v3.0.0 + 7-Gate 旧版（带控制台状态码输出，对照 / 排障用）。
   - cmpunlocker-v3.1.5-display-swapfix.patch：第三方整合包参考差异补丁（80,189 字节），
     仅供阅读对照，不自动用于构建。
   第三方整合包原版 EFI（485,376 字节，SHA256 147bcb03…）不再内置；
   本工具也不附带整合包的 40HXCheck.exe / 40HXUninstaller.exe 等 exe 与 VBIOS/驱动二进制；
   v1.3.7 起仅内置同款官方 40HXInstaller.exe v3.1.5（见第 6 条），用于部署固定运行组件与
   注册 Gen3 登录任务（不混用其 “40HX Unlock” 启动项流程）。
5) v1.3.3 全功能静默版 EFI（全部都能用）：
   来源：上游 Cyridd/cmpunlocker v3.1.5（MIT）源码 + 第三方整合包 7-Gate 合并版
   core/src/gen3.rs（SHA256 0b76c0c9…）；本地修改 app/src/gen3.rs 追加 J5 交权
   4 写（0x0000_d740=0x10e、sp0=d97c、d97c=sp0&!1、d970=0xe3a1、d074=3），
   app/src/console.rs 将 DISABLED 初值设为 true（默认静默，文件日志不变）并用
   #[used] 保留 CMPUNLOCKER-GEN3 / REBAR / DEVID: POLICY file= 三个探测标记。
   产物：assets/vendor/efi/40HXUNLK-v3.1.5-allinone-silent-display.efi（477,184 B，
   SHA256 7b33f33992cd7671bd578275375cfc810e845e35eb6e9f3087114e7f8ea2e8c9；同时拷贝
   release/cmp40-unlock-full-v3.1.5-allinone-silent-display.efi）。
   其余保持上游原样。

  仓库：https://github.com/cat3399/cmp40hx-display-unlock
  同步提交：4312b98（2026-12-24，"docs+poc: sync J1 native DisplayPort 1.4a breakthrough
                    (V19, Boot 40-41, high-refresh WIP)"）
  许可证全文：LICENSE-upstream-cat3399.txt

文件对应关系：
  patch_vbios.py                        <- poc/vbios/patch_vbios.py
    （上游由 patch_vbios_j5_hdmi20.py 更名并升级：默认 V19 = J5 HDMI 2.0b + J1 原生 DP 1.4a；
      支持 --profile v19 / v17 / v16。本工具按 profile 调用，原样打包未改）
  apply_registry_overrides.ps1          <- poc/windows/apply_registry_overrides.ps1
  rollback_registry_overrides.ps1       <- poc/windows/rollback_registry_overrides.ps1
  verify_display_state.py               <- poc/windows/verify_display_state.py
    （上游新增 OUTPUT_TECH_NAMES：HDMI=5 / DVI=4 / DP_EXT=10 / DP_EMB=11 等接口标识输出）
  uefi_boot_helper.py                   <- poc/uefi-boot/uefi_boot_helper.py
  cmpunlocker-v3.0.0-pdisp-7gate.patch  <- poc/uefi/cmpunlocker-v3.0.0-pdisp-7gate.patch
    （该补丁作用于上游 https://github.com/Cyridd/cmpunlocker v3.0.0 / 00051c8，
      仅在用户主动点击“打补丁并构建 EFI”且源码为 v3.0.0 时使用）

  register_gen3_task.ps1 / gen3_retry_run.ps1 / gen3_retry_install.ps1
  linkspeed_guard_run.ps1 / linkspeed_guard_install.ps1
    （v1.3.0 / v1.3.5 本地实现或改写自第三方整合包脚本，见上文第 3 条）
  efi/40HXUNLK-v3.1.5-allinone-silent-display.efi
    （全功能静默版，见上文第 4、5 条）
  efi/40HXUNLK-v3.1.0-silent-display.efi、efi/40HXUNLK-v3.0.0-7gate-display.efi
    （v3.1.0 静默版 / v3.0.0 旧版，见上文第 4 条）
  cmpunlocker-v3.1.5-display-swapfix.patch
    （整合包参考补丁，不自动构建使用）
  40HXInstaller-v3.1.5.exe
    （内置官方安装器 v3.1.5，见上文第 6 条）

  以下三个补丁来自社区包 40HX-Silent-Boot-v3.1.0 的 source/ 目录
  （作用于上游 Cyridd/cmpunlocker v3.1.0，上游为 MIT；仅随附补丁文本，
    未附带该社区包的任何 exe / EFI / VBIOS 二进制）：
  cmpunlocker-v3.1.0-0001-asset-staging.patch
    上游 v3.1.0 在 Windows 受限令牌下 prepare_assets.py 的 tempfile 私有 DACL
    可能导致暂存失败；改为在 OUT_DIR 下建普通暂存目录并用 os.replace 原子发布，
    不改变任何输入或参与哈希的字节。
  cmpunlocker-v3.1.0-0002-silent-console.patch
    给 app 增加 cargo feature `silent-console`：console::DISABLED 静态初值为 true，
    不依赖固件传入 --quiet/--no-console 即全程无 UEFI 控制台输出；同时保留官方
    40HXInstaller.exe -rebar / -gen3-enable 探测用的两个 #[used] 策略标记字节
    （CMPUNLOCKER-GEN3 / CMPUNLOCKER-REBAR），文件日志 \EFI\40HX\LOGS 不变。
    本工具构建 v3.1.0 时在 build_installer_efi.sh 基础上追加
    `--features unlock,silent-console`（生成临时脚本，不改上游脚本）。
   cmpunlocker-v3.1.0-0003-display-7gate.patch
    新版 7-Gate 显示解锁（PDISP / DispPLL / 66-write UPHY / SW_SYS_CAP）并新增
    J5 显示交权 4 行：GPIO[14]→AUX0 路由、AUX0 hybrid pad 上电 MODE=I2C、
    释放 I2C3_OVR（app/src/gen3.rs，使纯显示镜像同时覆盖 J5 与 J1）。
6) 内置官方 40HXInstaller.exe v3.1.5（v1.3.7）：
   来源：第三方整合包 40hx解锁整合(2070,DP,官驱)测试版v2 同款官方 40HXInstaller.exe
   （基于官方 40HX-Windows-v3.1.5 r2 / Cyridd/cmpunlocker v3.1.5 Windows 工具源码，
   MIT License，Copyright (c) 2026 Cyridd；整合包增加了显示解锁与 DEVID 切换支持）。
   文件：40HXInstaller-v3.1.5.exe，7,675,392 字节，
   SHA256 78e9b034c134d99f434c4f802e3ff82f6e76d6a451a4985995ce90ac52fe6295；
   特征：含 -gen3-enable / -devid-swap / DEVID.CFG（可识别 1F0B / 1F07 / 1F06）。
   用途：仅复制到固定目录注册 Gen3 登录任务（-gen3）；工具启动时校验大小 / SHA256 / 版本，
   校验失败则不使用。release/40HXInstaller.exe 为同一文件的独立副本。

assets/docs/ 下的 01–07 文档同步自上游 docs/ 目录（原样，仅作阅读参考）。

除内置官方 40HXInstaller.exe v3.1.5 外，本工具不包含任何 NVIDIA / ASUS 专有二进制文件
（VBIOS、微码、驱动等）。
