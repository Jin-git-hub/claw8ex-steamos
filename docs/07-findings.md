# 排查记录

给想进一步研究、或者想把这些修复送进上游项目的人看的。包括测到的事实、试过但走不通的办法，以及一次误判的经过。全部来自一台机器。

## 机器和软件

- MSI Claw 8 EX AI+，主板 MS-1T91，Intel Panther Lake，Arc B390，1920×1200 120 Hz
- 手柄单片机：USB `0db0:1901`，bcdDevice 0423，内核驱动 `hid_msi`
- SteamOS 3.10.1 Preview（BUILD 20261116.100），内核 7.3.1-valve3，Mesa 26.1.2，gamescope 3.17.0，InputPlumber 0.83.1
- ClawDeck v0.2.0-beta.20，xess-xmx-linux 20261120，OptiScaler 0.9.5

## SteamOS 自身的特点（影响补丁怎么做）

- `/usr` 和 `/usr/local` 在 3.10 上是只读的。`/etc` 是从 initramfs 阶段就挂载的可写层，所以放在 `/etc` 的工具在 udev 规则运行时已经可用
- 系统更新只保留 `/etc/atomic-update.conf.d/*.conf` 里列出的 `/etc` 文件
- 所有 `hidraw` 节点默认带 `uaccess`，登录用户都能打开
- `/tmp` 重启后清空

## 值得上游知道的

### 给 ClawDeck

1. **陀螺仪可以装在 SteamOS 上**，不需要 `rpm-ostree`：内核参数由 VRR fix 提供，SteamOS 的 `intel_ish_ipc` 不在 initramfs 里，固件放 `/etc/firmware` 即可；`udev-hid-bpf` 需要自备（Valve 的 `extra-3.10` 源里有包），并用 `--prefix /etc/...` 安装
2. **装了陀螺仪后，Proton 游戏休眠唤醒会丢手柄**（见 [04-fixes.md](04-fixes.md) 的 `sensorhub`）。原因是 `winedevice.exe` 打开了传感器中枢的 `hidraw` 节点。在 Bazzite 上很可能同样存在
3. **版本文件里驱动的匹配模式 `xess-xmx-linux-*.zip` 会选中 `-debug` 包**
4. **重启后不套用功耗档位**，直到打开面板或启动游戏（看开发记录已经在处理）
5. `write_override()` 会重启 InputPlumber，在这台机器上会让 Steam 多登记一个控制器，直到重启
6. 配合 20261120 驱动时，"XMX programs" 计数显示 0、"Low latency" 显示 off，是因为新驱动不再写 `map.txt`，日志措辞也变了

### 给 SteamOS / steamos-manager

- `msi-claw-intel.toml` 的机型清单里没有 MS-1T91，导致 InputPlumber 没有 `keyboard` 输出，音量键被丢弃
- `steam-web-debug-portforward.socket` 在装了 Decky（打开 CEF 调试）的机器上，把调试接口暴露给整个局域网

### 给 gamescope

- 在这款 Intel 显卡上，夜间模式的色调只在合成时生效，直通到硬件平面的层没有色调

## 手柄单片机

通过 `hidraw` 发 64 字节的包：`0F 00 00 3C <命令> 01 <地址高> <地址低> <长度> [数据]`。

| 命令 | 含义 |
|---|---|
| `0x04` | 读配置存储区（回复 `10 00 00 3C 05 ...`） |
| `0x21` | 写 |
| `0x22` | 保存到 ROM |
| `0x24` | 切换模式 |
| `0x28` | 复位 |

- 固件陀螺仪的配置在 `0x0029`–`0x0032`，`0x0029` 的第 0 位是总开关。实测机器上原值 `e1 00 11 04 00 19 65 ff ff 01`
- `hid_msi` 驱动会把它没有请求过的回复吃掉，从 `hidraw` 读不到。读回复要走 `usbmon`

地址含义来自对 Windows 端第三方工具代码的阅读，不是官方文档。

## 长休眠后唤醒变慢

5 次长休眠（数小时）后都出现，同期的短休眠都没有。

- 变慢期间所有核心的 `scaling_cur_freq` 都在 400 MHz（最低频率）
- `MSR 0x1B1`（封装热状态）第 10 位为 1，恢复后为 0
- `MSR 0x64F`（限频原因）低 16 位为 `0x8400`，恢复后为 `0x0000`。第 10 位是 PL1 功耗限制
- 温度读数离上限约 70°C，实际功耗几瓦
- 当时设定的上限三次分别是 17/19、25/27、40/50 W；`MSR 0x610` 是 40/50 W、窗口 56 秒；平台级限制（`MSR 0x65C`、`psys`）是关闭的
- 持续时间 15–90 秒，和 56 秒的统计窗口同一量级

推测是长时间 S0ix 之后功耗的滑动平均被算错。没有证实。`wakefix` 是为了弄清哪种操作能清掉这个状态而写的。

## 试过但不成立或走不通的

### "快捷菜单键会丢按键"是一次误判

曾经得出"快捷菜单键 141 次按下丢了 31 次"的结论，并为此做了两个修复。**结论是错的。**

- Steam 键在 AT 键盘设备上发的是 `KEY_F15` + `KEY_G` 的组合；快捷菜单键在 `MSI WMI hotkeys` 设备上发 `KEY_F15`
- 记录程序用内核探针统计 `KEY_F15`，没有区分设备，于是每次 Steam 键都被多算成一次"没送达的快捷菜单键"
- 按设备分开统计后：快捷菜单键和 Steam 键合计 300 多次，全部送达虚拟手柄，Steam 的日志里也都有响应

教训：统计按键要同时看设备，不能只看键码。

顺带确认的事实：快捷菜单键的按下和松开在同一瞬间发出（间隔 0 毫秒），虚拟手柄上表现为约 16 毫秒的脉冲；Steam 键间隔 2–9 毫秒。两者在这台机器上都没有丢失。

### 用中继设备拉长按键时间

做法是独占真实的 `MSI WMI hotkeys` 设备，另建一个同名、不同 `phys` 的 uinput 设备，并把 InputPlumber 的机型文件指向它。结果快捷菜单键完全失效。

原因：InputPlumber **同时**读 `/etc/inputplumber/devices.d/` 和 `/usr/share/inputplumber/devices/`，`/etc` 里的同名文件不会取代 `/usr/share` 里的那份。真实设备在改过的文件里匹配不上，就落到了原版文件上，另建出第二个组合设备和第二个虚拟手柄。

另外，InputPlumber 只接受名字在白名单里的虚拟输入设备（`MSI WMI hotkeys` 在其中）。

### 在游戏画面上叠加文字

`extras/hint.py` 是最后可用的做法。过程中确认的 gamescope 3.17 行为：

- 只有带 `STEAM_OVERLAY` 属性的顶层窗口才会被画到游戏上面
- 带这个属性且比屏幕窄的窗口归为"通知"层，不抢输入；和屏幕等宽或请求输入焦点的，会被当成 Steam 菜单那一类
- 通知层会被等比放大到撑满屏幕并居中，所以要用和屏幕几乎一样大、其余部分透明的窗口，文字才是原始大小
- 属性必须在窗口映射之前设好，否则 gamescope 会先把它拉成全宽
- `GAMESCOPE_EXTERNAL_OVERLAY` 这条路不通，位置被系统的性能浮层占着
- `gamescopectl screenshot` 默认只截底层画面，不含叠加层

### 通过 Steam 的调试接口改设置

Steam 界面里的 `SystemPerfStore` 有 `SetVRREnabled`、`SetFPSLimitEnabled` 等方法，可以读到当前的性能设置。没有用它来改设置。

## 指纹

模块是 Goodix `27c6:6090`，在 libfprint 的 `goodixmoc` 驱动支持列表里（SteamOS 源里的 1.94.100 版本也包含）。SteamOS 没有预装 `fprintd`。Steam 的游戏模式锁屏只有 PIN，界面文件和 `steamos-manager` 里都没有任何指纹相关的内容。没有尝试安装。

## 其他零散事实

- 3.8.14 恢复镜像：内核 6.16；有 `ipheth` 驱动和 `libimobiledevice` 的客户端工具，没有 `usbmuxd` 后台程序；没有本机的 Wi-Fi 固件
- Valve 3.8 软件源里的 6.16 内核包（核对的是 `linux-neptune-616-6.16.7.valve1-1`）带有 `rndis_host`、`cdc_ether`、`cdc_ncm`、`cdc_eem`、`cdc_mbim`、`ipheth`、`r8152`、`ax88179_178a`、`asix` 等 USB 网卡驱动。恢复镜像里具体是哪一个 6.16 小版本没有确认
- 安装后的分区：`nvme0n1p1` esp，`p2`/`p3` efi-A/B（`EFI/steamos/grub.cfg`），`p4`/`p5` rootfs，`p6`/`p7` var，`p8` home
- 内置硬盘系统的日志：home 分区的 `.steamos/offload/var/log/journal`
- 换显卡驱动（Mesa 26.3.0 → 26.3.1）后，每个游戏的着色器缓存都会重新处理一遍
- 电池的 `current_now` 会在一个值和它的两倍之间跳
