# 第 3 步：装机后配置

系统已经是 3.10 并能进入游戏模式。这一步装两个插件，然后运行本仓库的补丁。

## 1. 安装 Decky Loader

Decky 是 Steam 的插件管理器，后面的 ClawDeck 靠它运行。

1. 按 Steam 键 → 电源 → 切换到桌面模式
2. 用浏览器打开 https://decky.xyz ，下载安装器并运行，选推荐安装。它会问你在安装时设的密码
3. 双击桌面上的 Return to Gaming Mode 回到游戏模式

## 2. 安装 ClawDeck

[ClawDeck](https://github.com/IHulkSmashI/ClawDeck) 是针对 Intel 版 Claw 的 Decky 插件，功耗档位、XeSS、VRR、按键映射都靠它。它由 IHulkSmashI 维护，和本仓库无关。

1. 按快捷菜单键（右侧的"…"键），进入 Decky（插头图标）
2. 点右上角齿轮，打开 Developer mode
3. 左侧进入 Developer → Install plugin from URL，填入 ClawDeck 最新 release 里 `ClawDeck.zip` 的地址。release 页面：
   https://github.com/IHulkSmashI/ClawDeck/releases
4. 快捷菜单 → ClawDeck，在 Setup 里依次点：
   - **Install the XeSS XMX driver**
   - **Install the VRR fix**
5. **重启掌机**

VRR fix 这一步不能省：本仓库的陀螺仪补丁依赖它设置的一个内核参数。

本文档写作时用的是 ClawDeck v0.2.0-beta.20。

## 3. 运行本仓库的补丁

在桌面模式打开 Konsole：

```bash
git clone https://github.com/Jin-git-hub/claw8ex-steamos.git
cd claw8ex-steamos
bash fixes/setup.sh
```

没有 `git` 的话，从 GitHub 页面下载 ZIP 解压，效果一样。

脚本会先检查前置条件（机型、系统、ClawDeck、VRR fix），不满足就停下来并说明缺什么，不做任何改动。满足的话：

1. 把工具复制到 `~/claw-fixes`
2. 从 Valve 的软件源下载 `udev-hid-bpf`（陀螺仪需要，约 1 MB）
3. 询问一次 sudo 密码，安装全部补丁
4. 最后打印每一项的状态

只想看状态、不想改动：`bash fixes/setup.sh check`

### 它装了什么

| 项目 | 作用 |
|---|---|
| `gyro` | 陀螺仪 |
| `sensorhub` | 休眠唤醒后游戏里手柄不失灵 |
| `volkeys` | 音量键 |
| `mcugyro` | 关闭手柄固件自带的"陀螺仪映射到右摇杆" |
| `debugport` | 关闭 Steam 调试端口对局域网的开放 |
| `nighttint` | 夜间模式色温一致 |
| `wakefix` | 长休眠唤醒后变慢的试验性修复 |
| `pins` | 让 ClawDeck 使用 OptiScaler 0.9.5 和非调试版的 XeSS 驱动 |
| `selfheal` | 开机自检：系统更新后缺了哪项自动补上；桌面放两个快捷方式 |

每一项的原因、做法和撤销方法见 [04-fixes.md](04-fixes.md)。不想要其中某一项，装完后单独撤销：

```bash
sudo python3 ~/claw-fixes/claw-fixes.py remove mcugyro
```

也可以只装指定的几项：

```bash
sudo python3 ~/claw-fixes/claw-fixes.py install gyro volkeys sensorhub selfheal
```

## 4. 让陀螺仪生效

陀螺仪装完后需要一次**冷启动**：Steam 菜单 → 电源 → 关机，等十秒，再开机。重启不行，传感器中枢只在冷启动时加载固件。

开机后：

1. 设置 → 控制器，应该能看到陀螺仪并可以校准
2. 具体在游戏里怎么用见 [05-usage.md](05-usage.md)

## 5. 检查

桌面模式的桌面上有两个图标：

- **Claw 补丁：检查**：逐项显示状态，只看不改
- **Claw 补丁：修复**：缺什么补什么

命令行等价于：

```bash
sudo python3 ~/claw-fixes/claw-fixes.py check
sudo python3 ~/claw-fixes/claw-fixes.py install
```

每次 SteamOS 系统更新之后看一眼"检查"。补丁文件都登记在系统更新的保留列表里，并且开机时会自检补齐，但这套机制在真实的系统更新中还没有被验证过。

## 6. 建议顺手做的设置

- **充电上限**：ClawDeck 里设成 80%，经常插电玩的话对电池好
- **功耗档位**：在 ClawDeck 的 Power 页选。Steam 自带的 TDP 滑块在这台机器上无效
- **BIOS 管理员密码**：如果为了关 Secure Boot 设过，可以进 BIOS 清掉。Secure Boot 保持关闭
- **安装 U 盘**：留一段时间当救援盘

## 全部卸载

```bash
sudo python3 ~/claw-fixes/claw-fixes.py remove
```

然后完全关机再开机。`mcugyro` 改的是手柄固件里的一个开关，`remove` 不会动它，想恢复用 `sudo python3 ~/claw-fixes/claw-fixes.py restore-msi-gyro`。
