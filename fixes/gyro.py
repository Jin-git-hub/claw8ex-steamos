#!/usr/bin/env python3
"""MSI Claw 8 EX AI+ (MS-1T91) 陀螺仪 -> SteamOS。

这不是一套新方法：它调用掌机上已安装的 ClawDeck 插件自带的陀螺仪代码（Kisenir 的方法），
只是跳过其中两条 Bazzite 专有的 rpm-ostree 命令：
  * 内核参数 firmware_class.path=/etc/firmware：SteamOS 上由 ClawDeck 的 VRR 修复设置，这里只检查它在不在；
  * 把固件放进 initramfs：仅当传感器驱动在 initramfs 里加载时才需要；那种情况下本脚本拒绝安装。

用法（桌面模式 Konsole）：
  sudo python3 gyro.py check      只检查，不改动任何东西
  sudo python3 gyro.py install    安装（--kit <MSI ISH kit 的 zip> 离线取固件；
                                               --uhb <udev-hid-bpf 可执行文件> 系统里没有这个工具时提供）
  sudo python3 gyro.py status     安装并冷启动后查看是否生效
  sudo python3 gyro.py remove     完整撤销
"""
import glob
import gzip
import os
import re
import shutil
import subprocess
import sys

PLUGIN_DIRS = tuple(filter(None, (os.environ.get("CLAW_PLUGIN_DIR"), "/home/deck/homebrew/plugins/ClawDeck")))
KEEP_DIR = "/etc/atomic-update.conf.d"
KEEP_CONF = KEEP_DIR + "/claw-gyro-steamos.conf"
STOCK_IP_CONF = "/usr/share/inputplumber/devices/50-msi_claw8_ex_ai_cg3em.yaml"
# SteamOS 3.10: /usr (with its local/ folder) is on the read-only root. /etc is a writable overlay mounted from the
# initramfs on, so a tool kept there is available whenever udev runs its rule, and it can be kept across updates.
UHB_PREFIX = "/etc/claw-gyro"
UHB_LOCAL = UHB_PREFIX + "/bin/udev-hid-bpf"
ATTACH_UNIT = "claw-gyro-attach.service"
ATTACH_TEXT = """[Unit]
Description=Claw gyro: attach the HID-BPF program if it was not attached when the sensor hub appeared
After=local-fs.target systemd-udev-settle.service

[Service]
Type=exec
ExecStart=/bin/sh -c 'sleep 8; grep -qs gyro_3d /sys/bus/iio/devices/*/name || udevadm trigger --action=add --subsystem-match=hid --sysname-match="001F:8087:0AC2.*"'

[Install]
WantedBy=multi-user.target
"""


def opt(name):
    """A file option's value as an absolute path (a bare name would be searched in PATH when executed)."""
    a = sys.argv[1:]
    v = a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else None
    return os.path.abspath(v) if v else None


def find_uhb():
    return shutil.which("udev-hid-bpf") or (UHB_LOCAL if os.path.isfile(UHB_LOCAL) else None)


def say(tag, text):
    print(f"[{tag:^4}] {text}")


def run(cmd, timeout=60):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def load_clawdeck():
    """ClawDeck's own modules, from the installed plugin."""
    for d in PLUGIN_DIRS:
        if os.path.isfile(os.path.join(d, "py_modules", "clawdeck", "gyro.py")):
            sys.path.insert(0, os.path.join(d, "py_modules"))
            from clawdeck import buttons, gyro  # noqa: PLC0415
            return d, gyro, buttons
    return None, None, None


def hid_bpf_kernel():
    """True / False / None(unknown): is HID-BPF built into the running kernel?"""
    try:
        with gzip.open("/proc/config.gz", "rt") as f:
            for ln in f:
                if ln.startswith("CONFIG_HID_BPF="):
                    return ln.strip().endswith("=y")
                if ln.startswith("# CONFIG_HID_BPF is not set"):
                    return False
    except OSError:
        pass
    ks = read("/proc/kallsyms")
    if ks:
        return "hid_bpf_" in ks
    return None


def ish_in_initramfs():
    """True / False / None(unknown): does the ISH driver load from the initramfs (before /etc exists)?"""
    rel = os.uname().release
    builtin = read(f"/usr/lib/modules/{rel}/modules.builtin")
    if re.search(r"/intel[-_]ish[-_]ipc\.ko", builtin):
        return True
    m = re.search(r"BOOT_IMAGE=\S*?vmlinuz-(\S+)", read("/proc/cmdline"))
    if not m or not shutil.which("lsinitcpio"):
        return None
    img = f"/boot/initramfs-{m.group(1)}.img"
    if not os.path.isfile(img):
        return None
    ok, out = run(["lsinitcpio", img], 90)
    if not ok:
        return None
    return bool(re.search(r"intel[-_]ish", out))


def kernel_ish_lines():
    for cmd in (["journalctl", "-k", "-b", "--no-pager", "-o", "cat"], ["dmesg"]):
        ok, out = run(cmd, 30)
        if ok and out:
            return [ln for ln in out.splitlines() if re.search(r"ish|hid-sensor", ln, re.I)][-8:]
    return []


def check(verbose=True):
    """Collect the facts. Returns (blockers, warnings)."""
    block, warn = [], []
    osr = read("/etc/os-release")
    is_steamos = bool(re.search(r"^ID=\"?steamos", osr, re.M))
    ver = re.search(r"^VERSION_ID=\"?([^\"\n]+)", osr, re.M)
    say("OK" if is_steamos else "FAIL", f"系统: {'SteamOS ' + (ver.group(1) if ver else '') if is_steamos else '不是 SteamOS'}，内核 {os.uname().release}")
    if not is_steamos:
        block.append("不是 SteamOS")

    board = read("/sys/class/dmi/id/board_name").strip()
    say("OK" if board == "MS-1T91" else "FAIL", f"主板: {board or '读不到'}（需要 MS-1T91）")
    if board != "MS-1T91":
        block.append("不是 Claw 8 EX AI+ (MS-1T91)")

    plugin, gyro, _buttons = load_clawdeck()
    if gyro is None:
        say("FAIL", "没找到 ClawDeck 插件（/home/deck/homebrew/plugins/ClawDeck）")
        block.append("未安装 ClawDeck")
        return block, warn
    bpf = os.path.join(gyro.FILES, gyro.BPF_NAME)
    say("OK" if os.path.isfile(bpf) else "FAIL", f"ClawDeck 插件: {plugin}，陀螺仪程序 {'在' if os.path.isfile(bpf) else '不在'}")
    if not os.path.isfile(bpf):
        block.append("这个 ClawDeck 版本里没有陀螺仪程序")

    uhb, given = find_uhb(), opt("--uhb")
    if uhb:
        say("OK", f"udev-hid-bpf: {uhb}")
    elif given and os.path.isfile(given):
        say("OK", f"udev-hid-bpf: 系统里没有，将把随附的 {given} 安装到 {UHB_LOCAL}")
    else:
        say("FAIL", "udev-hid-bpf: 系统里没有（可用 --uhb <文件> 提供）")
        block.append("系统里没有 udev-hid-bpf（加载陀螺仪程序需要它）")

    hb = hid_bpf_kernel()
    say({True: "OK", False: "FAIL", None: "??"}[hb], "内核 HID-BPF 支持: " + {True: "有", False: "没有", None: "无法判断"}[hb])
    if hb is False:
        block.append("内核没有 HID-BPF 支持")
    elif hb is None:
        warn.append("无法判断内核是否支持 HID-BPF")

    cmdline = read("/proc/cmdline")
    m = re.search(r"firmware_class\.path=(\S+)", cmdline)
    if m and m.group(1) == gyro.FW_DIR:
        say("OK", f"内核参数 firmware_class.path={gyro.FW_DIR} 已生效")
    elif m:
        say("FAIL", f"firmware_class.path 已被设成 {m.group(1)}，不是 {gyro.FW_DIR}")
        block.append("firmware_class.path 指向别处")
    else:
        say("FAIL", "内核参数里没有 firmware_class.path=/etc/firmware")
        block.append("缺少内核参数：请先在 ClawDeck 的 Fixes 页安装 VRR fix 并重启")

    dev = read(os.path.join(gyro.ISH_PCI, "device")).strip()
    say("OK" if dev in gyro.PTL_ISH_IDS else "FAIL", f"传感器中枢 (ISH) PCI 设备: {dev or '没找到'}")
    if dev not in gyro.PTL_ISH_IDS:
        block.append("没找到 Panther Lake 的传感器中枢")

    ini = ish_in_initramfs()
    if ini is True:
        say("FAIL", "传感器驱动在 initramfs 里加载：固件必须放进启动镜像，本脚本不做这件事")
        block.append("ISH 驱动在 initramfs 中（需要改启动镜像）")
    elif ini is False:
        say("OK", "传感器驱动不在 initramfs 里：启动后才加载，能读到 /etc/firmware")
    else:
        say("??", "无法判断传感器驱动是否在 initramfs 里")
        warn.append("无法判断 ISH 驱动的加载时机")

    ok, ipv = run(["inputplumber", "--version"], 15)
    act, _ = run(["systemctl", "is-active", "--quiet", "inputplumber"], 15)
    say("OK" if act else "FAIL", f"InputPlumber: {ipv.splitlines()[0] if ok and ipv else '版本读不到'}，服务{'运行中' if act else '未运行'}")
    if not act:
        block.append("InputPlumber 服务没有运行")
    say("OK" if os.path.isfile(STOCK_IP_CONF) else "??", f"InputPlumber 自带的本机配置: {'有' if os.path.isfile(STOCK_IP_CONF) else '没有'}")
    if not os.path.isfile(STOCK_IP_CONF):
        warn.append("InputPlumber 没有自带 Claw 8 EX 的配置")

    say("OK" if os.path.isdir(KEEP_DIR) else "??", f"系统更新保留列表目录 {KEEP_DIR}: {'有' if os.path.isdir(KEEP_DIR) else '没有'}")
    if not os.path.isdir(KEEP_DIR):
        warn.append("没有保留列表目录：SteamOS 更新后需要重装一次")

    cur = gyro._file_sha(gyro.FW_DEST)
    if cur is not None and cur != gyro.FW_SHA256:
        say("FAIL", f"{gyro.FW_DEST} 已存在，但不是测试过的 MSI 固件")
        block.append("已有另一份 ISH 固件")
    say("--", f"当前状态: 陀螺仪文件{'已安装' if gyro.installed() else '未安装'}；gyro_3d 设备{'存在' if gyro.iio('gyro_3d') else '不存在'}")

    if verbose:
        lines = kernel_ish_lines()
        print("       内核日志里和传感器中枢有关的最后几行:")
        for ln in lines or ["(没有，或需要用 sudo 运行才能读到)"]:
            print("         " + ln[:150])
    return block, warn


def verdict(block, warn):
    print()
    if block:
        print("结论: 现在不能安装。原因:")
        for b in block:
            print("  - " + b)
    else:
        print("结论: 条件满足，可以运行 install。" + ("（有不确定项，见下）" if warn else ""))
    for w in warn:
        print("  ? " + w)


def need_root():
    if os.geteuid() != 0:
        sys.exit("请用 sudo 运行： sudo python3 " + " ".join(sys.argv))


def install(kit=None, force=False):
    need_root()
    block, warn = check(verbose=False)
    verdict(block, warn)
    if block and not force:
        sys.exit(1)
    _plugin, gyro, buttons = load_clawdeck()
    fetch = None
    if kit:
        data = open(kit, "rb").read()
        fetch = lambda _url: data  # noqa: E731
    print("\n开始安装…")
    done = []
    try:
        if gyro._file_sha(gyro.FW_DEST) is None:
            print("  1/5 取 MSI 传感器固件" + ("（来自本地 kit）" if kit else "（从 MSI 官网下载）") + "，校验大小和 sha256")
            gyro._write(gyro.FW_DEST, gyro._fetch_firmware(fetch))
            done.append("firmware")
        else:
            print("  1/5 MSI 固件已在位")
        print("  2/5 放置陀螺仪 HID-BPF 程序和辅助脚本")
        with open(os.path.join(gyro.FILES, gyro.BPF_NAME), "rb") as f:
            gyro._write(gyro.BPF_DEST, f.read())
        done.append("bpf")
        for h in gyro.HELPERS:
            with open(os.path.join(gyro.FILES, h), "rb") as f:
                gyro._write(os.path.join(gyro.HELPER_DIR, h), f.read(), 0o755)
        done.append("helpers")
        for u, text in gyro.UNITS.items():
            gyro._write(os.path.join(gyro.UNIT_DIR, u), text.encode())
        done.append("units")
        print("  3/5 安装 udev 规则（udev-hid-bpf install）")
        src = os.path.join(gyro.FILES, gyro.BPF_NAME)       # never BPF_DEST itself (ClawDeck #180)
        exe, given = find_uhb(), opt("--uhb")
        if exe and exe != UHB_LOCAL:
            cmd = [exe, "install", "--force", src]
        elif exe:
            cmd = [exe, "install", "--prefix", UHB_PREFIX, "--force", src]
        else:
            os.chmod(given, 0o755)
            os.makedirs(os.path.dirname(UHB_LOCAL), exist_ok=True)
            cmd = [given, "install", "--prefix", UHB_PREFIX, "--install-exe", "--force", src]
        ok, out = run(cmd, 60)
        if not ok or not os.path.exists(gyro.RULE_DEST):
            raise RuntimeError(f"udev 规则: {out or '没有生成 ' + gyro.RULE_DEST}")
        done.append("rule")
        gyro._write(os.path.join(gyro.UNIT_DIR, ATTACH_UNIT), ATTACH_TEXT.encode())
    except Exception as e:  # noqa: BLE001
        gyro._undo_files(done)
        sys.exit(f"安装失败，已撤销写入的文件: {e}")
    run(["systemctl", "daemon-reload"])
    print("  4/5 启用两个后台服务")
    run(["systemctl", "enable", ATTACH_UNIT])
    ok, out = run(["systemctl", "enable", "--now", *gyro.UNITS])
    if not ok:
        gyro._undo_files(done)
        sys.exit(f"服务启用失败，已撤销: {out}")
    print("  5/5 给 InputPlumber 配置加上陀螺仪来源")
    r = buttons.write_override(imu=True)
    if not r.get("ok"):
        gyro.disable()
        sys.exit(f"InputPlumber 配置失败，已撤销: {r.get('error')}")
    if os.path.isdir(KEEP_DIR):
        keep = ["## claw-gyro-steamos: 让陀螺仪相关文件在 SteamOS 更新后保留。remove 时会删除本文件。",
                gyro.FW_DEST, gyro.BPF_DEST, gyro.RULE_DEST, gyro.HELPER_DIR + "/*",
                *[os.path.join(gyro.UNIT_DIR, u) for u in gyro.UNITS],
                *[os.path.join(gyro.UNIT_DIR, "multi-user.target.wants", u) for u in gyro.UNITS],
                os.path.join(gyro.UNIT_DIR, ATTACH_UNIT),
                os.path.join(gyro.UNIT_DIR, "multi-user.target.wants", ATTACH_UNIT),
                UHB_LOCAL]
        with open(KEEP_CONF, "w", encoding="utf-8") as f:
            f.write("\n".join(keep) + "\n")
    print("\n安装完成。接下来：")
    print("  1. 完全关机（Steam 菜单 > 电源 > 关机），等十秒，再开机。必须是冷启动，重启不行。")
    print("  2. 开机后运行： sudo python3 " + sys.argv[0] + " status")
    print("  3. 生效后在 Steam 设置 > 控制器 里校准陀螺仪。")


def status():
    _plugin, gyro, buttons = load_clawdeck()
    if gyro is None:
        sys.exit("没找到 ClawDeck 插件")
    hub = gyro.hub_present()
    g, a = gyro.iio("gyro_3d"), gyro.iio("accel_3d")
    say("OK" if gyro.installed() else "FAIL", f"陀螺仪文件: {'已安装' if gyro.installed() else '未安装'}")
    say("OK" if hub else "FAIL", f"传感器中枢 HID 设备: {'已出现' if hub else '没出现'}")
    say("OK" if g else "FAIL", f"gyro_3d: {g or '没有'}；accel_3d: {a or '没有'}")
    for u in gyro.UNITS:
        act, _ = run(["systemctl", "is-active", "--quiet", u])
        say("OK" if act else "FAIL", f"服务 {u}: {'运行中' if act else '未运行'}")
    say("OK" if buttons.imu_in_override() else "FAIL", f"InputPlumber 配置含陀螺仪来源: {'是' if buttons.imu_in_override() else '否'}")
    say("OK" if find_uhb() else "FAIL", f"udev-hid-bpf: {find_uhb() or '没有'}；规则文件{'在' if os.path.exists(gyro.RULE_DEST) else '不在'}")
    ok, out = run([find_uhb() or "udev-hid-bpf", "list-loaded"], 20) if find_uhb() else (False, "")
    print("       已加载的 HID-BPF 程序: " + (out.replace("\n", " | ")[:200] if out else "(无)"))
    print("       内核日志:")
    for ln in kernel_ish_lines() or ["(读不到，请用 sudo)"]:
        print("         " + ln[:150])
    print()
    if g and hub:
        print("结论: 陀螺仪已被系统识别。到 Steam 设置 > 控制器 里校准，并在游戏的手柄布局里启用陀螺仪。")
    elif gyro.kernel_says() == "fw_rejected":
        print("结论: 固件被传感器中枢拒绝（多半是驱动在读到 /etc/firmware 之前就加载了）。请把以上输出发回。")
    elif hub:
        print("结论: 传感器中枢起来了，但陀螺仪程序没挂上。请把以上输出发回。")
    else:
        print("结论: 还没生效。如果刚装完，请确认做的是完全关机再开机；否则把以上输出发回。")


def remove():
    need_root()
    _plugin, gyro, _buttons = load_clawdeck()
    if gyro is None:
        sys.exit("没找到 ClawDeck 插件")
    r = gyro.disable()
    run(["systemctl", "disable", ATTACH_UNIT])
    for f in (KEEP_CONF, os.path.join(gyro.UNIT_DIR, ATTACH_UNIT)):
        try:
            os.remove(f)
        except OSError:
            pass
    shutil.rmtree(UHB_PREFIX, ignore_errors=True)
    run(["systemctl", "daemon-reload"])
    print("已撤销:", r)
    print("完全关机再开机后，系统回到安装前的状态。")


def main():
    args = sys.argv[1:]
    mode = args[0] if args else "check"
    kit = opt("--kit")
    if mode == "check":
        verdict(*check())
    elif mode == "install":
        install(kit, "--force" in args)
    elif mode == "status":
        status()
    elif mode == "remove":
        remove()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
