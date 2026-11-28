# 遇到过的问题

按出现的阶段排列。

## 安装阶段

### BIOS 里 Secure Boot 是灰色的

先在 Security 页设一个管理员密码，再回来改。还不行就看 Secure Boot 子菜单里有没有 Secure Boot Mode，从 Standard 改成 Custom。

### 设了 U 盘启动，还是进了 Windows 或者停在盾牌画面

- 关掉 BIOS 的快速启动
- U 盘要在开机前插好
- 拔过一次 U 盘之后，BIOS 可能把启动顺序改回去了，重新设一次；或者在"保存与退出"页用启动覆盖直接选 U 盘
- 换一个 USB-C 口

### 从 U 盘启动后屏幕被报错刷满，像卡住了

没有卡住，是声卡驱动在刷 `ASoC error`。按一两下回车，登录后敲 `sudo dmesg -n 1`。

按回车完全没反应、键盘 Caps Lock 灯也不随按键亮灭，才是真的卡死。

### 安装跑了几分钟就重启了，又回到 U 盘的登录界面

正常。内置硬盘写入很快。登录后 `lsblk -o NAME,SIZE,FSTYPE,LABEL` 看 `nvme0n1` 下面是不是变成了 8 个分区。

### 拔掉 U 盘从硬盘启动，停在微星盾牌画面

系统其实启动了，只是文字没显示出来。按 [02-install.md](02-install.md) 第 5 节，从 U 盘启动去改硬盘上的两个 `grub.cfg`：加四个参数，并去掉 `fbcon=vc:4-6`。只加参数不去掉 `fbcon` 那一项，仍然会停在盾牌画面。

### iPhone 插上后不弹"信任"，也没有网

3.8.14 里只有 iPhone 网络共享的内核驱动和配对用的客户端工具，没有后台程序 `usbmuxd`。先运行 `install/iphone-net.sh`（见 [01-usb.md](01-usb.md) 第 5 节），再插手机。

还要确认：数据线能传数据（有些线只能充电）、iPhone 是解锁亮屏状态、个人热点的"允许其他人加入"开着。

这个后台程序是临时启动的，重启掌机后需要重新运行一次脚本。

### 安卓手机插上后没有网

见 [02-install.md](02-install.md) 第 7 节末尾的排查步骤。最常见的原因是 USB 网络共享的开关在重新插线后自动关掉了，或者数据线只能充电。

### 升级中断

重新敲一遍 `sudo steamos-update`，多数情况下会接着下。

## 使用阶段

### 陀螺仪装完不出现

必须完全关机再开机，重启不行。还不出现就运行 `sudo python3 ~/claw-fixes/gyro.py status`，看是哪一环没起来。

### 休眠唤醒后游戏里手柄没反应

见 [04-fixes.md](04-fixes.md) 的 `sensorhub`。已经发生的那一次只能重启游戏。

### Steam 里多出了一个控制器

**不要手动重启 `inputplumber` 服务。** 它重启的瞬间，物理手柄会直接暴露给 Steam 并被登记成另一个控制器。重启掌机即可恢复。

同理，不要靠修改 `/etc/inputplumber/devices.d/` 里的机型文件来"移走"某个输入设备：InputPlumber 同时也读 `/usr/share/inputplumber/devices/` 里的同名文件，被移走的设备会落到那一份上，另建出第二个虚拟手柄。

### 音量键没反应

`sudo python3 ~/claw-fixes/claw-fixes.py check` 看 `volkeys` 一项。在桌面模式下调音量会同时出现 KDE 和 Steam 两个音量提示，游戏模式下只有 Steam 的。

### 游戏启动时停在"正在启动"很久

两种情况：

- 换过显卡驱动后第一次启动，Steam 在重新处理着色器缓存。等，或者点跳过
- Steam 在等服务器回应。按 B 取消再点一次

### 游戏主菜单背景是黑的，但游戏内画面正常

多半是主菜单的背景视频没播出来，Proton 下偶尔会这样。重启游戏试一次。不影响游玩。

### 开了帧生成，帧数没有变化

游戏里自己的帧生成开关没有打开，或者改完没有重启游戏。见 [05-usage.md](05-usage.md)。

### 睡了很久之后唤醒，系统很慢

等一分钟左右会自己恢复。原因和试验性修复见 [04-fixes.md](04-fixes.md) 的 `wakefix`。

### 夜间模式下不同界面颜色不一样

见 `nighttint`。

### 新装的游戏特别卡

看 ClawDeck 的功耗档位。没有单独设置过的游戏沿用默认档位；另外 ClawDeck beta.20 重启后要打开一次面板才会套用档位。

### 系统更新后某项功能没了

进桌面模式点"Claw 补丁：检查"，有红色的就点"修复"。陀螺仪被重装的话还要完全关机再开机一次。

## 想恢复原状

```bash
sudo python3 ~/claw-fixes/claw-fixes.py remove
sudo python3 ~/claw-fixes/claw-fixes.py restore-msi-gyro    # 仅当你想要回手柄固件自带的陀螺仪
```

然后完全关机再开机。想回到 Windows 需要自己准备的 Windows 恢复 U 盘，本仓库不涉及。
