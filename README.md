# CMP40HX 显示输出解锁工具

面向 **ASUS CMP 40HX**（TU106，`10DE:1F0B`，J5 DVI-D + J1 原生 DisplayPort）的纯软件显示输出解锁与 Gen3 调优工具集：
不刷写显卡 SPI、不改驱动文件，通过 VBIOS 软件覆盖、注册表覆盖、UEFI 解锁 EFI 与一次性/日常启动项完成解锁出图。

> 详细原理、使用步骤、命令行参数与完整变更记录见 **[CMP40HX-Tool/README.md](CMP40HX-Tool/README.md)**；
> 面向最终用户的图文式说明见 [`CMP40HX-Tool/assets/使用说明.txt`](CMP40HX-Tool/assets/使用说明.txt)。

## 仓库结构

| 路径 | 说明 |
| --- | --- |
| `CMP40HX-Tool/src/` | 工具源码：`core.py` 核心逻辑、`app.py` Tkinter 界面、`main.py` 入口/命令行/自检 |
| `CMP40HX-Tool/assets/` | 内置 EFI 镜像、官方 `40HXInstaller.exe`、上游补丁与脚本、取证文档、图标与使用说明 |
| `CMP40HX-Tool/build.py` | 打包单文件 `CMP40HX_DisplayUnlock_Tool.exe`（PyInstaller） |
| `CMP40HX-Reset-All.py` + `一键还原所有设定.cmd` | 独立的一键还原脚本（回滚注册表 / ESP / 启动项 / Gen3 调优） |
| `CMP40HX-Tool/build_reset.py` | 把一键还原脚本打包为独立 `CMP40HX_Reset_All.exe` |
| `一键还原使用说明.md` | 一键还原工具的使用与回滚范围说明 |
| `PCIe链路1.1根因与修复.md` | 本机 PCIe 链路停在 Gen1（1.1）问题的根因分析与修复记录 |
| `issue_en.md` | 上游问题的英文复现与排查记录 |

## 快速开始

1. 从 GitHub **Releases** 下载 `CMP40HX_DisplayUnlock_Tool.exe`（或按下方步骤自行构建），右键 **以管理员身份运行**。
2. 在“**1 · 准备**”页：
   - 选择 GPU-Z 导出的本卡原始 VBIOS（327,168 字节 `.rom`/`.bin`；也支持带 IFR 头的整卡转储）；
   - 生成补丁 VBIOS（V19 双口 / V17 J5 HDMI / V16 纯 DVI-D）；
   - 选择内置 EFI（默认 v3.1.5 全功能静默版）或自备 `.efi`。
3. 在“**2 · 写入并试跑**”页执行“**一键执行**”，按提示重启并验证出图；
   确认稳定后可在“**3 · 验证与文档**”页运行显示状态验证。
4. 需要完全恢复时使用“**回滚全部改动**”，或使用独立的一键还原工具。

> ⚠ 解锁基于 UEFI 启动期的易失性状态，首次操作前请备份 ESP，并准备核显 / 远程桌面 / Windows 恢复 U 盘；
> 详细风险提示见程序启动时的“风险提示 · 操作前必读”弹窗。

## 自行构建

环境：Windows 10/11 x64、Python 3.12（需带 tkinter）、PyInstaller。

```bash
# 打包图形界面工具 → CMP40HX-Tool/release/CMP40HX_DisplayUnlock_Tool.exe
python CMP40HX-Tool/build.py

# 打包独立一键还原 exe → CMP40HX_Reset_All.exe
python CMP40HX-Tool/build_reset.py
```

运行自检（不修改系统设置）：

```bash
python CMP40HX-Tool/src/main.py --selftest
python CMP40HX-Tool/src/main.py --gui-selftest 2.5
```

## 发布新版本（GitHub Actions）

推送到 `main` 不会触发构建；**推送任意 tag 会自动构建并发布 Release**（[`.github/workflows/release.yml`](.github/workflows/release.yml)）：

```bash
git tag -a v1.3.16 -m "v1.3.16"
git push origin v1.3.16
```

工作流在 `windows-latest` 上执行：源码编译检查 → 源码自检 → 打包 `CMP40HX_DisplayUnlock_Tool.exe` → 打包 `CMP40HX_Reset_All.exe` → 成品 exe 自检 → 生成 `SHA256SUMS.txt` → 发布到该 tag 对应的 GitHub Release（附带产物 Artifact，也可在 Actions 里手动 `workflow_dispatch` 只构建不发布）。

## 致谢与许可

- 解锁脚本与 UEFI 补丁思路来自 [cat3399/cmp40hx-display-unlock](https://github.com/cat3399/cmp40hx-display-unlock)（MIT）
  与 [Cyridd/cmpunlocker](https://github.com/Cyridd/cmpunlocker)（MIT），
  随附脚本的许可文本见 `CMP40HX-Tool/assets/vendor/LICENSE-upstream-cat3399.txt`。
- 内置的官方 `40HXInstaller.exe` 与 EFI 镜像仅用于本工具的一键流程，版权归其原作者所有。
- 本仓库中的原始 VBIOS 转储与个人备份不随仓库分发，请使用自己显卡导出的文件。
