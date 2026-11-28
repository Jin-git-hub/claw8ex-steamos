# 第 2 步：安装系统

在掌机上做，全程用外接键盘在文本终端里敲命令。这一步**已在一台 Claw 8 EX AI+ 上实测走通一次**，下面按实际发生的顺序写，包括中途遇到的两个坑。

> **会清空整块内置硬盘。** Windows、里面的资料、MSI 的出厂恢复分区都会消失。想留后路的话，先在 Windows 里做一个恢复 U 盘。

## 准备

- 掌机电量 50% 以上。两个 USB-C 口要插键盘和 U 盘（或手机），安装时多半接不了电源。有带供电的扩展坞更好
- 第 1 步做好的安装 U 盘
- USB 键盘

## 1. BIOS 设置

接上键盘，开机时进入 BIOS 设置。

1. **关闭 Secure Boot**：在 Security 页的 Secure Boot 子菜单里设为 Disabled。
   如果这一项是灰色改不了：先在 Security 页设一个管理员密码（Administrator Password），再回来改。装完系统后可以把密码清掉。
2. **关闭快速启动**（Fast Boot）。开着它有时会跳过 U 盘检测。
3. **把 U 盘设为第一启动项**：Boot 页的 Boot Option #1 选成 `USB Hard Disk: UEFI: <你的 U 盘>`。
   也可以不改顺序，在"保存与退出"页用启动覆盖（Boot Override）直接选 U 盘启动一次。
4. 保存并重启。

关闭 Secure Boot 前注意：如果 Windows 开着 BitLocker 或设备加密，之后再进 Windows 可能要恢复密钥。

## 2. 从 U 盘启动

屏幕会滚动文字，可能有成片的 `ASoC error (-22)` 之类的报错，这是已知现象，不是死机。

- 如果出现三项菜单，选第一项 **Current Installer**。**不要**选 `ERASE USER DATA FROM DECK`。
- 停下来后按一两下回车，会出现 `steamdeck login:`。输入 `deck` 回车，不需要密码。
- 登录后先敲这条，让内核不再往屏幕上刷报错：

```bash
sudo dmesg -n 1
```

之后如果又有报错刷出来，不用管，照常把命令敲完回车即可。

## 3. 确认目标盘

```bash
clear
lsblk -o NAME,SIZE,MODEL
```

内置硬盘应该叫 `nvme0n1`，U 盘是 `sda`。安装脚本默认装到 `nvme0n1`。如果你的内置盘不叫这个名字，停下来，不要继续照抄下面的命令。

**到这一步为止硬盘没有被改动。** 现在反悔还来得及：长按电源键关机，拔掉 U 盘。

## 4. 安装

```bash
cd ~/tools
sed -i 's/zenity/true/g' ./repair_device.sh
sudo ./repair_device.sh all
```

第二条是去掉脚本里的图形确认框，因为现在没有图形界面。所以第三条一回车就直接开始清盘安装，不会再问。

屏幕会陆续打印 `Imaging OS partition A` 之类的步骤。实测几分钟就完成了，结束后自动重启，并且又从 U 盘启动回到 `steamdeck login:`。

确认装成功：重新登录后

```bash
sudo dmesg -n 1
lsblk -o NAME,SIZE,FSTYPE,LABEL
```

`nvme0n1` 下面应该变成 8 个分区，带有 `esp`、`efi`、`rootfs`、`var`、`home` 这些标签。

## 5. 给硬盘上的系统加启动参数（坑一）

刚装进硬盘的系统还是 3.8.14，同样需要那四个启动参数，否则开机会一直停在微星盾牌画面。另外它的启动参数里有一项 `fbcon=vc:4-6`，会把文字界面藏到第 4–6 号终端上，在这台机器上的表现同样是"停在盾牌画面"，也要去掉。

仍然在 U 盘启动的环境里，对两个启动分区各做一遍：

```bash
sudo mount /dev/nvme0n1p2 /mnt
sudo sed -i '/vmlinuz/s/$/ nomodeset 3 pci=noaer modprobe.blacklist=rtsx_pci/' /mnt/EFI/steamos/grub.cfg
sudo sed -i 's/fbcon=vc:4-6//' /mnt/EFI/steamos/grub.cfg
grep -c nomodeset /mnt/EFI/steamos/grub.cfg
sudo umount /mnt
```

`grep` 应该输出 **3**。输出 0 说明 `sed` 敲错了没生效，输出 6 说明执行了两遍，这两种情况都不要继续，先把文件看清楚。

然后把上面五条里的 `p2` 换成 `p3` 再做一遍。

```bash
sudo poweroff
```

完全关机后**拔掉 U 盘**，开机。十几秒后应该直接出现 `steamdeck login:`。

如果拔了 U 盘开机还是停在盾牌画面：等 30 秒，盲打 `deck` 回车，再盲打 `sudo chvt 4` 回车，看屏幕是否切到登录界面。还不行就重新从 U 盘启动，检查上面的修改有没有写进去。实测时遇到过 BIOS 在拔掉 U 盘后把启动顺序改回去的情况，需要重新进 BIOS 选一次 U 盘。

硬盘系统的日志在 home 分区：从 U 盘启动后挂载 `nvme0n1p8`，看 `.steamos/offload/var/log/journal`。

## 6. 登录并设置密码

```bash
passwd
sudo dmesg -n 1
```

`passwd` 输入密码时屏幕上什么都不显示，是正常的。这个密码以后 `sudo` 和装插件都要用。

## 7. 联网

### 用 iPhone（实测）

需要第 1 步第 5 节放进安装 U 盘的那两个文件。掌机只有两个 USB-C 口，键盘占一个，所以 U 盘和 iPhone 要轮流插在另一个口上。

**先启动配对服务。** 插上安装 U 盘，等 5 秒：

```bash
sudo mount /dev/sda2 /mnt
sudo bash /mnt/iphone-net.sh
sudo umount /mnt
```

第二条应该显示 `OK: usbmuxd is running`。如果 `mount` 说找不到 `/dev/sda2`，用 `lsblk` 看 U 盘实际叫什么。

脚本只做一件事：把 `usbmuxd` 解压到 `/home/deck/usbmuxd-tmp` 并启动它，不往系统里安装任何东西。

**再换上 iPhone。** 拔掉 U 盘，在那个口插上 iPhone：

1. iPhone 上打开 设置 → 个人热点 → 允许其他人加入
2. 用**能传数据**的线连接掌机，保持 iPhone 解锁亮屏
3. iPhone 弹出"要信任此电脑吗"，点信任，输入锁屏密码。没有弹出就在掌机上敲 `idevicepair pair`
4. 再敲一遍 `idevicepair pair`，应显示 `SUCCESS: Paired with device`

> **这个服务是临时启动的，掌机一重启就没了。** 配对、联网、下面第 8 节的升级，要在这一次开机里做完，中间不要关机或重启。不得不重启的话，把上面的步骤重做一遍。

### 用安卓手机（未实测）

> **验证程度**：没有用安卓手机实际走过这一步。依据是：安卓的 USB 网络共享用的是标准的 USB 网卡协议（RNDIS 或 NCM），我核对了 Valve 的 3.8 软件源里的 6.16 内核包，对应的驱动 `rndis_host`、`cdc_ether`、`cdc_ncm` 都在。照理插上就能用，但请当作未经验证的步骤。

和 iPhone 相比有三个好处：不需要事先往 U 盘里放任何文件；重启后不用重新运行脚本；手机可以把它连着的 Wi-Fi 共享出来，不必消耗流量（升级要下载几个 GB）。

1. 手机解锁，用**能传数据**的线接到掌机空着的那个 USB-C 口。
2. 手机上打开 USB 网络共享。不同品牌位置不同，大致是：
   - 原生安卓 / Pixel：设置 → 网络和互联网 → 热点和网络共享 → USB 网络共享
   - 小米：设置 → 个人热点 → USB 网络共享
   - 华为 / 荣耀：设置 → 移动网络 → 个人热点 → 更多共享设置 → USB 共享网络
   - 三星：设置 → 连接 → 移动热点和网络共享 → USB 网络共享
   - 找不到就在设置里搜"USB"
3. 等 10 秒，做下面的"检查"。安卓共享出来的地址一般是 `192.168.x.x` 或 `10.x.x.x`。

注意：

- 这个开关只有在数据线连着时才能打开，**每次重新插线都要再开一次**。
- 手机弹出"USB 用途"时不要选"仅充电"。有的手机要先选"传输文件"，USB 网络共享的开关才能点。
- 手机想共享 Wi-Fi 的话，先让手机连上 Wi-Fi 再开共享。

**没有网的时候怎么查：**

```bash
lsusb                    # 应该能看到手机
ip -br addr              # 有没有多出一块网卡（常见名字 usb0 或 enp 开头）
```

- `lsusb` 里没有手机：线只能充电，或者接口没接好。换线、换口。
- 多出了网卡但后面没有地址：让系统去取一次地址，把 `usb0` 换成你看到的网卡名：
  ```bash
  nmcli device status
  sudo nmcli device connect usb0
  ```
- 没有多出网卡：手机上的 USB 网络共享没有真正打开，拔线重插后再开一次。

### 用 USB 有线网卡（未实测）

插上网卡和网线即可，不需要其他操作。常见芯片的驱动（Realtek `r8152`、ASIX `ax88179_178a` / `asix`）在同一个内核包里都有。同样没有实际试过。

### 检查

```bash
ip -br addr
ping -c 3 valvesoftware.com
```

第一条应该多出一行带地址的网卡（iPhone 是 `172.20.10.x`），第二条应该是 `0% packet loss`。

## 8. 升级到 3.10

```bash
steamos-select-branch -l
sudo steamos-select-branch preview
sudo steamos-update
```

下载量几个 GB，时间取决于网速。期间不要关机、不要拔手机。可以这时拔掉键盘换上电源，升级过程不需要键盘。

跑完后：

```bash
sudo reboot
```

升级后的第一次启动比较慢。正常的话会进入**游戏模式**的首次设置向导，这时 Wi-Fi、触屏、手柄都能用了，键盘和手机可以拔掉。

进 设置 → 系统 确认版本是 3.10.x，更新通道是 Preview。

### 关于通道

| 通道 | 2026-11 时的版本 | 说明 |
|---|---|---|
| Stable | 3.9.5 | 比较旧 |
| Beta | 3.9.6 | |
| **Preview** | **3.10.1** | 本文档用的通道，内核 7.3 |
| Main | 3.11.0 | 开发分支，随时可能出问题 |

本仓库的补丁只在 Preview 3.10.1 上测试过。

## 下一步

[第 3 步：装机后配置](03-post-install.md)
