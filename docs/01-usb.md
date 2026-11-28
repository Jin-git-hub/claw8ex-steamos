# 第 1 步：准备安装 U 盘

在任意一台电脑上做。目标是一个能让 Claw 8 EX AI+ 启动到**文本登录界面**的 SteamOS 安装盘。

## 为什么不能直接用官方镜像

Valve 提供的恢复镜像最新是 `steamdeck-oobe-repair-20260707.10-3.8.14`，内核 6.16，没有这款机器的显卡驱动，图形界面起不来。给内核加四个参数后，它会启动到文本终端，可以在那里完成安装，之后再联网升级到带驱动的 3.10。

```
nomodeset 3 pci=noaer modprobe.blacklist=rtsx_pci
```

| 参数 | 作用 |
|---|---|
| `nomodeset` | 不加载显卡驱动，用固件提供的基本显示 |
| `3` | 启动到文本终端，不启动图形界面 |
| `pci=noaer` | 关掉 PCI 错误上报，否则屏幕被报错刷满 |
| `modprobe.blacklist=rtsx_pci` | 不加载读卡器驱动，它在这台机器上会卡住启动 |

## 需要准备

- U 盘，8 GB 以上，里面的东西会被清空
- USB-C 扩展坞或转接头，**USB 键盘**（安装全程要敲命令）
- 联网方式三选一，3.8.14 里没有这台机器的 Wi-Fi 固件，升级完成前无线不可用：
  - iPhone 加数据线：实测可用，但要事先往 U 盘里多放两个文件（见第 5 节）
  - 安卓手机加数据线：未实测，不需要额外文件，还能共享手机连着的 Wi-Fi
  - USB 有线网卡：未实测，不需要额外文件

## 1. 下载镜像

从 Valve 的官方目录下载 `steamdeck-oobe-repair-20260707.10-3.8.14.img.bz2`（约 3.4 GB）：

https://steamdeck-images.steamos.cloud/recovery/

目录里日期更新的那个（2026-09-22）是 Steam Frame 用的镜像，不是 x86 掌机用的，不要下错。

下载完成后核对：文件大小 3357999306 字节，MD5 `a5aede7c26d189e95c9836ae67c402f5`。

## 2. 解压

得到一个约 8.1 GB 的 `.img` 文件（8120172544 字节）。

- Windows：用 [7-Zip](https://www.7-zip.org/) 右键解压
- macOS / Linux：`bunzip2 -k steamdeck-oobe-repair-20260707.10-3.8.14.img.bz2`

## 3. 加上启动参数

有两种做法，选一种。

### 做法 A：用脚本改镜像文件（推荐）

需要 Python 3。Windows 可以从 Microsoft Store 安装。

```bash
python3 image/patch_image.py steamdeck-oobe-repair-20260707.10-3.8.14.img
```

Windows 上把 `python3` 换成 `py`。成功时会显示找到 3 行启动项并全部改好。

它的做法是直接改镜像里的启动菜单文件，不需要挂载任何东西：把每行里两个只对 AMD 显卡有用的参数（`amd_iommu=off amdgpu.lockup_timeout=...`）原位替换成上面四个参数，文件长度不变。

> **验证程度**：在官方镜像上核对过：只有 3 行启动项被改动（共 171 个字节），挂载后读到的 `grub.cfg` 内容正确、文件系统完好，`--undo` 之后与原镜像逐字节相同。但**没有用它做出来的 U 盘在真机上启动过**，实测那次用的是做法 B。两者的差别只是少了两个对 Intel 机器不起作用的 AMD 参数。

改完后再写盘（见下一节）。

### 做法 B：先写盘，再手工改 U 盘上的文件（实测用的办法）

先按下一节把**未修改**的镜像写进 U 盘，然后挂载 U 盘上名为 `efi` 的 FAT 分区，编辑 `EFI/steamos/grub.cfg`：找到以 `steamenv_boot linux /boot/vmlinuz-linux-neptune-616` 开头的行（一共 3 行，第一行在第 117 行附近），在每行**行尾**加一个空格和四个参数。

- macOS：`diskutil list` 找到 U 盘上的 `efi` 分区，`diskutil mount /dev/diskNs2`，用文本编辑器改，改完推出
- Linux：`sudo mount /dev/sdX2 /mnt`，然后
  `sudo sed -i '/steamenv_boot.*vmlinuz/s/$/ nomodeset 3 pci=noaer modprobe.blacklist=rtsx_pci/' /mnt/EFI/steamos/grub.cfg`，再 `sudo umount /mnt`
- Windows：这个分区默认不会分配盘符，需要用 `diskpart` 手动分配（未实测），不如用做法 A

## 4. 写入 U 盘

写盘会清空目标盘。**务必确认选的是 U 盘**，选错会毁掉电脑上的数据。

- Windows：[Rufus](https://rufus.ie/)（选"DD 镜像模式"）或 [balenaEtcher](https://etcher.balena.io/)。未实测
- macOS（实测）：
  ```bash
  diskutil list                       # 找到 U 盘是 /dev/diskN
  diskutil unmountDisk /dev/diskN
  sudo dd if=steamdeck-oobe-repair-20260707.10-3.8.14.img of=/dev/rdiskN bs=4m status=progress
  ```
- Linux：`sudo dd if=....img of=/dev/sdX bs=4M status=progress conv=fsync`。未实测

macOS 写完后可能弹出"此磁盘不可读"，点"推出"即可，不要点"初始化"。

## 5. 如果要用 iPhone 联网，往 U 盘里再放两个文件

3.8.14 的安装环境里有 iPhone 网络共享的驱动，但缺少配对用的后台程序 `usbmuxd`。需要把它带进去。

1. 从 Valve 的软件源下载这个包（约 36 KB）：
   https://steamdeck-packages.steamos.cloud/archlinux-mirror/extra-3.8/os/x86_64/usbmuxd-1.1.1-4-x86_64.pkg.tar.zst
   SHA-256：`1a51644531fb305d9d7d9e7bb7e1ddf7c9d11b17be7117690199d08e49df978f`
2. 把它**改名为 `usbmuxd.pkg.tar.zst`**（脚本按这个名字找）。
3. 把它和本仓库的 `install/iphone-net.sh` 一起，拷进**安装 U 盘上名为 `efi` 的那个分区**的根目录。就是做法 B 里放 `grub.cfg` 的那个 FAT 分区，是 U 盘上的第 2 个分区。
   - macOS（实测）：写完盘后重新插入 U 盘，`efi` 分区会自动出现在访达里；没有出现就 `diskutil list` 找到它再 `diskutil mount /dev/diskNs2`。拷完后推出
   - Linux：`sudo mount /dev/sdX2 /mnt`，拷进去，`sudo umount /mnt`。未实测
   - Windows：这个分区可能不会自动分配盘符。未实测；不行的话改用下面的备选办法

往这个分区里多放两个文件不影响 U 盘启动。

**备选办法（未实测）**：把这两个文件放到另一个 FAT32 格式的 U 盘上，到时挂载那个 U 盘即可。

用安卓手机或 USB 网卡联网的话不需要这一步，做法见[第 2 步第 7 节](02-install.md)。

## 下一步

[第 2 步：安装系统](02-install.md)
