# 补丁说明

每个补丁：现象、原因、做法、验证程度、撤销方法。全部在一台 Claw 8 EX AI+（主板 MS-1T91，手柄固件 bcdDevice 0423）、SteamOS 3.10.1 Preview、ClawDeck v0.2.0-beta.20 上得出。

统一用法：

```bash
sudo python3 ~/claw-fixes/claw-fixes.py check              # 只看
sudo python3 ~/claw-fixes/claw-fixes.py install [项目...]   # 装；不写项目名 = 全部
sudo python3 ~/claw-fixes/claw-fixes.py remove  [项目...]   # 撤销
```

所有补丁都只往 `/etc`、home 目录写文件，不改 SteamOS 的只读系统分区。`/etc` 下的文件都登记在 `/etc/atomic-update.conf.d/claw-*.conf`，让系统更新时保留。

---

## gyro：陀螺仪

**现象**：系统里没有陀螺仪，Steam 的控制器设置里看不到。

**原因**：陀螺仪挂在 Intel 的传感器中枢（ISH）后面，需要 MSI 的专用固件才会工作，SteamOS 没带。ClawDeck 有完整的陀螺仪支持，但它的安装流程用了 Bazzite 专有的 `rpm-ostree` 命令，在 SteamOS 上不能用。

**做法**：`gyro.py` 直接调用已安装的 ClawDeck 插件里的陀螺仪代码，只跳过那两条 Bazzite 专有命令：

- 内核参数 `firmware_class.path=/etc/firmware`：在 SteamOS 上由 ClawDeck 的 VRR fix 设置，这里只检查它在不在
- 把固件放进 initramfs：SteamOS 的传感器驱动不在 initramfs 里加载，不需要

装的东西：MSI 的 ISH 固件（由 ClawDeck 的代码从 MSI 官网下载，校验大小和 SHA-256）、HID-BPF 程序、`udev-hid-bpf` 工具（放在 `/etc/claw-gyro`，因为 3.10 的 `/usr/local` 是只读的）、两个辅助服务、InputPlumber 配置里的陀螺仪来源。

**依赖**：ClawDeck 插件及其 VRR fix。VRR fix 卸载后陀螺仪会失效。

**装完后**：必须完全关机再开机一次。

**验证**：已实测。装完冷启动后 `gyro_3d` 设备出现，Steam 里可校准、可在游戏中使用，多次重启后仍然有效。实测时固件用的是事先下载好的 MSI 压缩包（`--kit`），"安装时自动从 MSI 官网下载"这条路径走的是 ClawDeck 自己的代码，我没有单独验证。

**撤销**：`remove gyro`，然后完全关机再开机。

---

## sensorhub：休眠唤醒后游戏里手柄失灵

**现象**：装了陀螺仪之后，在 Proton 游戏运行中按电源键休眠，唤醒后游戏里手柄完全没反应。Steam 键和 Steam 界面里的手柄是正常的。

**原因**：SteamOS 让登录用户可以访问所有 `hidraw` 设备。Proton 里负责手柄的 `winedevice.exe` 会把它能访问的 `hidraw` 设备全部打开，其中包括传感器中枢的那个节点。休眠时这个设备会断开重连，`winedevice.exe` 随之退出，游戏就失去了手柄。

**做法**：一条 udev 规则，把传感器中枢的 `hidraw` 节点（`8087:0AC2`）改成仅 root 可访问。陀螺仪不受影响，InputPlumber 走的是 IIO 接口，辅助服务本来就以 root 运行。

**验证**：已实测。加规则前唤醒后必现；加规则后 `winedevice.exe` 在一次完整的休眠唤醒中存活，手柄正常。之后的日常使用中没有再出现。

**这个问题在 Bazzite 上装了 ClawDeck 陀螺仪的机器上很可能也存在**，我没有条件验证。

**撤销**：`remove sensorhub`。陀螺仪还装着时不建议撤销。

---

## volkeys：音量键

**现象**：按音量键没有任何反应。

**原因**：音量键的信号经过 InputPlumber，它需要一个 `keyboard` 输出设备才会把按键传给系统。SteamOS 的 `steamos-manager` 会给它认识的 Claw 机型（MS-1T41 / 1T42 / 1T52）加上这个输出，但机型清单里没有 MS-1T91。

**做法**：一个后台服务每 5 秒检查一次，发现 InputPlumber 缺少 `keyboard` 输出时，通过它的 D-Bus 接口补上（`deck-uhid` + `keyboard`）。

**验证**：已实测，包括重启后以及 Steam 重设输出设备后能自动恢复。

**撤销**：`remove volkeys`。

Valve 把 MS-1T91 加进机型清单后，这个补丁就不需要了。

---

## mcugyro：陀螺仪在所有游戏里常开

**现象**：没有在 Steam 里启用陀螺仪，但所有游戏里转动机身都会带动视角。

**原因**：手柄的单片机固件自带一个"陀螺仪映射到右摇杆"的功能，在 Windows 的 MSI Center 里开启后会保存在手柄里。到了 SteamOS 下它仍然生效，和 Steam 自己的陀螺仪叠加。

**做法**：把手柄配置存储区 `0x0029` 的第 0 位清零并保存到手柄的 ROM。改之前的原始数值会追加记录到 `/home/deck/claw-mcu-gyro-original.txt`。

**这是本仓库里唯一一项写手柄固件存储区的操作。** 地址和含义来自对 Windows 端工具代码的阅读，只在一台机器（手柄固件 0423）上写过。如果你的机器没有这个现象，这个开关本来就是关的，补丁检查到之后不会写任何东西。

**验证**：已实测。写入后快速转动机身，右摇杆读数保持为 0；重启后保持。

**撤销**：`sudo python3 ~/claw-fixes/claw-fixes.py restore-msi-gyro`（`remove` 不会动它）。

---

## debugport：Steam 调试端口

**现象**：没有可见现象，是安全问题。

**原因**：Decky 的安装会打开 Steam 的 CEF 远程调试接口。SteamOS 自带一个把它从本机 8080 转发到所有网络接口 8081 端口的服务。结果是同一 Wi-Fi 下的任何设备不需要密码就能连上，并在已登录的 Steam 客户端里执行代码。

**做法**：屏蔽（mask）`steam-web-debug-portforward.socket`。Decky 自己只用本机的 8080，不受影响。

**验证**：已实测。屏蔽前从另一台电脑能列出 Steam 的调试页面，屏蔽后连接被拒绝，Decky 和插件正常。

**撤销**：`remove debugport`。做 Decky 插件开发、需要从电脑远程调试时才需要撤销。

---

## nighttint：夜间模式色温不一致

**现象**：打开夜间模式后，Steam 菜单是暖色，其他界面和游戏不是，或者深浅不一。

**原因**：gamescope 只在自己合成画面时才加上夜间色调。平时它把各层画面直接交给显示硬件的多个平面，这款 Intel 显卡没有逐平面调色的能力，这些层就没有色调。打开 Steam 菜单时因为有背景模糊必须合成，色调才出现。

**做法**：一个后台服务每 4 秒看一次夜间模式是否开着。开着时让 gamescope 始终自己合成（`GAMESCOPE_COMPOSITE_FORCE=1`），关掉后还原。

**代价**：夜间模式开着时多用一点显卡和电，画面延迟略增。夜间模式关着时没有任何影响。

**验证**：已实测。强制合成后在用的硬件平面从 3 个变成 1 个，各界面色温一致；夜间模式关闭后服务不干预。

**撤销**：`remove nighttint`。

---

## wakefix：长时间休眠后唤醒变慢（试验性）

**现象**：睡了几个小时之后唤醒，整个系统明显变慢，15 到 90 秒后自己恢复。只睡几分钟不会出现。

**原因**：已测到直接原因，根源未明。变慢期间所有核心被压在最低频率 400 MHz；处理器自己的状态寄存器显示"封装功耗限制"生效（MSR 0x1B1 第 10 位、MSR 0x64F 第 10 位），恢复的那一刻标志同时消失。但当时实际功耗只有几瓦，温度很低，设定的功耗上限也没有变化（三次分别是 17、25、40 W）。也就是处理器或固件在长时间待机后误判为功耗超限。

**做法**：一个后台服务在每次唤醒时检查这个状态。出现时依次尝试四种办法，每种约 2.4 秒，哪种有效就停在哪种，并把结果记到 `/etc/claw-fixes/wakefix.log`：

1. 原样重写功耗上限
2. 把长期上限的统计窗口从 56 秒临时改成 1 秒
3. 把上限临时调高到 45 / 55 W
4. 关开一次限制

每一步结束都把原值写回。没有出现该状态时不改任何东西。

**验证**：四种办法各执行一遍后数值全部恢复原样；能正确识别唤醒。**是否真能缩短变慢的时间、哪一种有效，写这份文档时还没有数据**，需要若干次真实的长休眠才能知道。如果你装了它，欢迎把 `wakefix.log` 的内容反馈回来。

**撤销**：`remove wakefix`。不想冒任何风险的话，可以不装这一项，长时间不用时关机代替休眠。

---

## pins：ClawDeck 使用的组件版本

**现象**：ClawDeck v0.2.0-beta.20 安装 XeSS 驱动时选中的是调试版（`-debug`）压缩包；它自带的 OptiScaler 是 0.9.4，而部分游戏需要 0.9.5 以上（例如《影之刃零》，0.9.4 时游戏里不出现 DLSS 选项，帧生成无法启动）。

**原因**：ClawDeck 的版本文件里，驱动的文件名匹配模式是 `xess-xmx-linux-*.zip`，调试版排在前面被先选中；OptiScaler 0.9.5 发布于 ClawDeck beta.20 之后。

**做法**：修改 ClawDeck 插件目录里的 `assets/versions.json`：OptiScaler 至少 0.9.5，XeSS 驱动至少 20261120 且取普通包。校验值取自 GitHub 公布的值。**只在 ClawDeck 自带的版本更旧时才改**，ClawDeck 更新到更高版本后不会动它。只改版本记录，不下载、不安装任何东西；改完后在 ClawDeck 的 Setup 里点一次安装驱动才会实际更换。

**注意**：这让 ClawDeck 使用它的作者没有测试过的组件版本。出了问题先 `remove pins` 再判断。

**验证**：已实测。驱动 20261120 普通版自检正常；《影之刃零》用 OptiScaler 0.9.5 后帧生成可用。

**撤销**：`remove pins`，恢复 ClawDeck 自带的版本文件。已经装好的驱动和游戏里的 OptiScaler 不受影响。

ClawDeck 发布包含这些版本的新版后，这一项就不需要了。

---

## selfheal：持久化

把工具放一份到 `/etc/claw-fixes/tool`（root 所有），并装一个开机服务：每次开机 25 秒后检查一遍，缺了哪项补哪项。另外在桌面放"检查"和"修复"两个快捷方式。

**验证**：已实测开机自检能恢复被手动删除的补丁（音量键、传感器规则、版本设定）。**真实的 SteamOS 系统更新后的表现没有验证过**。

---

## diag：可选的诊断

不属于默认项，需要写出名字才会装：`install diag`。它在每次唤醒后的 3 分钟里，每 2.4 秒记录一次运行速度、功耗上限、频率和处理器状态寄存器，日志在 `/etc/claw-fixes/diag/resume-probe.log`。用来独立测量唤醒变慢持续了多久。`remove diag` 删除。
