# MSI Claw 8 EX AI+ 安装官方 SteamOS：步骤、脚本和补丁

把 Valve 官方 SteamOS 装到 **MSI Claw 8 EX AI+（CG3EM，主板 MS-1T91，Intel Panther Lake / Arc B390）** 上的完整记录，以及装好之后让陀螺仪、音量键、休眠唤醒等功能正常工作的一组补丁。

English summary: [README.en.md](README.en.md)

> **先读这一段**
>
> - 这是**一台机器、一次安装**的实录，不是官方支持的方案。Valve 没有把这款机型列入 SteamOS 支持名单。
> - 安装会**清空整块内置硬盘**，包括 Windows 和 MSI 的出厂恢复分区。
> - 每一步都标了验证程度：**已实测**（在那台机器上实际做过并确认有效）或**未实测**（照理可行，但没有人按这份文档走通过）。请留意这个标注。
> - 使用后果自负。

## 能用到什么程度

基于 SteamOS 3.10.1（Preview 通道，内核 7.3.1），2026 年 11 月。

| 功能 | 状态 | 靠什么 |
|---|---|---|
| 游戏模式、桌面模式、Wi-Fi、蓝牙、声音、亮度、触屏 | 正常 | 系统自带（3.10 起） |
| 手柄、背键 M1/M2、Steam 键、快捷菜单键 | 正常 | 系统自带的 InputPlumber + [ClawDeck](https://github.com/IHulkSmashI/ClawDeck) 的按键映射 |
| 功耗档位（8–35 W）、风扇、充电上限 | 正常 | ClawDeck |
| XeSS 超分和帧生成（XMX 硬件加速） | 正常 | ClawDeck 安装的 [xess-xmx-linux](https://github.com/HHHHanasak1/xess-xmx-linux) |
| 30–120 Hz 可变刷新率 | 正常 | ClawDeck 的 VRR fix |
| **陀螺仪** | 正常 | 本仓库 `gyro`（把 ClawDeck 仅支持 Bazzite 的陀螺仪功能装到 SteamOS 上） |
| **音量键** | 正常 | 本仓库 `volkeys` |
| **休眠唤醒后游戏里手柄失灵** | 已修 | 本仓库 `sensorhub` |
| **陀螺仪在所有游戏里常开**（Windows 下开过 MSI 自带陀螺仪的机器） | 已修 | 本仓库 `mcugyro` |
| **夜间模式下 Steam 菜单和其他界面色温不一致** | 已修 | 本仓库 `nighttint` |
| 长时间休眠后唤醒，系统慢 15–90 秒 | 原因已查明，修复是试验性的 | 本仓库 `wakefix` |
| 指纹 | 游戏模式不支持（Steam 的锁屏只有 PIN） | — |
| RGB 灯 | 没有控制方式 | — |

## 三步走

| 步骤 | 做什么 | 文档 |
|---|---|---|
| 1 | 在电脑上准备安装 U 盘 | [docs/01-usb.md](docs/01-usb.md) |
| 2 | 在掌机上用文本终端安装，再联网升级到 3.10 | [docs/02-install.md](docs/02-install.md) |
| 3 | 装 Decky 和 ClawDeck，然后运行本仓库的补丁 | [docs/03-post-install.md](docs/03-post-install.md) |

第 3 步的补丁部分是一条命令：

```bash
# 掌机桌面模式的 Konsole 里
git clone https://github.com/Jin-git-hub/claw8ex-steamos.git
cd claw8ex-steamos
bash fixes/setup.sh
```

它只在 MS-1T91 主板上运行，缺少前置条件时会停下来告诉你缺什么。装完后桌面上会多出"Claw 补丁：检查"和"Claw 补丁：修复"两个图标，SteamOS 系统更新后点一下"检查"即可。

## 其他文档

- [docs/04-fixes.md](docs/04-fixes.md)：每个补丁解决什么问题、原因是什么、怎么撤销、验证到什么程度
- [docs/05-usage.md](docs/05-usage.md)：陀螺仪怎么设、帧生成怎么开、功耗档位、着色器缓存等使用上的事
- [docs/06-troubleshooting.md](docs/06-troubleshooting.md)：安装和使用中遇到过的问题和解法
- [docs/07-findings.md](docs/07-findings.md)：排查记录，包括试过但走不通的办法，供想进一步研究的人参考

## 仓库内容

```
image/patch_image.py     给官方恢复镜像加上本机需要的启动参数（Windows / macOS / Linux 通用）
install/iphone-net.sh    安装阶段用 iPhone 的 USB 共享网络联网时需要的小脚本
fixes/setup.sh           一键安装全部补丁
fixes/claw-fixes.py      补丁管理工具：check / install / remove
fixes/gyro.py            陀螺仪安装（由 claw-fixes.py 调用）
fixes/wakefix.py         长休眠唤醒变慢的试验性修复（由 claw-fixes.py 安装）
fixes/resume-probe.sh    可选的诊断：记录每次唤醒后 3 分钟的运行状态
extras/hint.py           小工具：在游戏画面顶部显示一行文字
```

仓库里**没有**任何二进制文件、系统镜像或厂商固件。SteamOS 镜像从 Valve 下载，陀螺仪固件由脚本从 MSI 官网下载并校验，`udev-hid-bpf` 从 Valve 的软件源下载。

## 验证程度一览

| 部分 | 状态 |
|---|---|
| 启动参数本身（`nomodeset 3 pci=noaer modprobe.blacklist=rtsx_pci`） | 已实测：能进文本登录并完成安装 |
| `image/patch_image.py` | 已在官方镜像上核对：只改了 3 行启动项共 171 个字节，文件系统完好，`--undo` 后与原镜像逐字节相同。**没有用它做出的 U 盘在真机上启动过**；实测那次是在 macOS 上手工编辑的，做法见 [docs/01-usb.md](docs/01-usb.md) |
| 在 Windows / Linux 上写 U 盘 | 未实测，实测是在 macOS 上用 `dd` |
| 文本终端安装、联网升级 | 已实测一次 |
| 安装阶段联网 | iPhone USB 共享网络已实测。安卓手机和 USB 网卡**未实测**，只核对过安装环境的内核里有对应驱动 |
| 各补丁的安装和效果 | 已实测，见 [docs/04-fixes.md](docs/04-fixes.md) 里逐项的说明 |
| `fixes/setup.sh` | 在已装好的机器上运行过（各项识别为已安装并跳过）；缺少 ClawDeck 时会停下且不做改动、`udev-hid-bpf` 的下载这两条路径在沙盒里测过。**没有在一台全新安装的系统上从头跑过** |
| 补丁在 SteamOS 系统更新后是否保留 | **未验证**，装机以来没有遇到过系统更新。有开机自检兜底 |

## 致谢

这份东西是站在别人的工作上的：

- [ClawDeck](https://github.com/IHulkSmashI/ClawDeck)（IHulkSmashI）：功耗、XeSS、VRR、按键映射，以及本仓库陀螺仪补丁所调用的全部陀螺仪代码
- [xess-xmx-linux](https://github.com/HHHHanasak1/xess-xmx-linux)（HHHHanasak1）：XeSS 的 XMX 驱动
- [onexplayer3-steamos-setup](https://github.com/HHHHanasak1/onexplayer3-steamos-setup)：文本终端安装流程的出处
- Kisenir：Claw 陀螺仪的 HID-BPF 方法（经 ClawDeck）
- [InputPlumber](https://github.com/ShadowBlip/InputPlumber)、[OptiScaler](https://github.com/optiscaler/OptiScaler)、[Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader)、[udev-hid-bpf](https://gitlab.freedesktop.org/libevdev/udev-hid-bpf)
- Valve 的 SteamOS

本仓库与 MSI、Valve、Intel 以及上述任何项目没有关联。

## 许可

脚本和文档以 MIT 许可发布，见 [LICENSE](LICENSE)。
