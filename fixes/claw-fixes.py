#!/usr/bin/env python3
"""claw-fixes：MSI Claw 8 EX AI+ (MS-1T91) 在 SteamOS 上的本机补丁，合并管理。

默认项（install 不写项目名时全部处理，开机自检也会逐项补齐）：
  gyro        陀螺仪：MSI 传感器固件 + HID-BPF 程序 + 后台服务（由同目录的 gyro.py 完成）
  sensorhub   传感器中枢的 hidraw 节点仅 root 可访问。否则 Proton 游戏的手柄服务会打开它，
              休眠唤醒后该服务消失，游戏里手柄失灵
  volkeys     音量键：保持 InputPlumber 带有 keyboard 输出（steamos-manager 还不认识 MS-1T91）
  mcugyro     关闭手柄固件自带的"陀螺仪映射到右摇杆"（手柄配置 0x0029 的 bit0），避免和 Steam 的陀螺仪叠加
  debugport   关闭 Steam 调试接口对局域网的转发（8081 端口）。装了 Decky 之后这个端口对同一 Wi-Fi 下的
              所有设备开放，不需要密码就能操作已登录的 Steam 界面。Decky 只用本机的 8080，不受影响
  pins        ClawDeck 固定的两个版本：OptiScaler 至少 0.9.5，XeSS XMX 驱动至少 20261120 且取普通包
              （ClawDeck beta.20 固定的是 0.9.4 和会选中 -debug 包的 20261115）。只在 ClawDeck 自带的版本
              更旧时才改，ClawDeck 更新到更高版本后不会动它。只改版本记录，不下载、不安装任何东西
  nighttint   夜间模式色温不一致：这台机器的显卡不能给每个显示层单独调色，gamescope 只有在自己合成画面时
              才加夜间色调，所以 Steam 菜单（有模糊，必须合成）和其他界面（各层直通显示芯片）色温不同。
              一个后台服务在夜间模式开着时让 gamescope 始终合成（GAMESCOPE_COMPOSITE_FORCE=1），关掉后还原
  wakefix     长时间休眠后唤醒，系统会慢 15 到 90 秒：处理器误报"功耗超限"，把所有核心压在最低频率。
              一个后台服务在每次唤醒时检查这个状态，出现时依次尝试四种办法解除（重写功耗上限、缩短统计
              窗口、临时调高上限、关开限制），并把结果记到 /etc/claw-fixes/wakefix.log。试验性：哪一种
              有效要靠几次真实的长休眠才能确认
  selfheal    持久化：把本工具放一份到 /etc/claw-fixes/tool（root 所有），并装一个开机服务，
              每次开机检查一遍，系统更新后缺了哪项就自动补上；另在桌面放两个快捷方式
可选项（只有写出名字才安装，开机自检不碰它）：
  diag        临时诊断记录：唤醒后 3 分钟的运行状态记录。问题查清后用 remove diag 删除

用法（桌面模式 Konsole；一般由仓库里的 setup.sh 代为安装到 ~/claw-fixes 并运行）：
  sudo python3 claw-fixes.py check                 只检查，不改动任何东西
  sudo python3 claw-fixes.py install [项目...]      安装/修复；不写项目名 = 全部默认项（缺什么补什么）
  sudo python3 claw-fixes.py remove  [项目...]      撤销；不写项目名 = 全部
  sudo python3 claw-fixes.py restore-msi-gyro      重新打开手柄固件自带的陀螺仪
SteamOS 系统更新后运行一次 install 即可恢复。装了 gyro 之后需要完全关机再开机一次。
"""
import fnmatch
import glob
import json
import os
import re
import select
import struct
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ALL = ("gyro", "sensorhub", "volkeys", "mcugyro", "debugport", "pins", "nighttint", "wakefix", "selfheal")
OPTIONAL = ("diag",)            # temporary diagnostics: never installed by default or at boot
KEEP_DIR = "/etc/atomic-update.conf.d"

SENSOR_RULE = "/etc/udev/rules.d/72-claw-sensorhub-root-only.rules"
SENSOR_KEEP = KEEP_DIR + "/claw-sensorhub.conf"
SENSOR_RULE_TEXT = """# MSI Claw 8 EX: keep the sensor hub raw HID node (hid-ishtp 8087:0AC2, the gyro) root-only.
# Without this every logged-in program may open it; Proton games (wine) do, and their controller
# service then disappears across suspend, leaving the game without a gamepad after wake.
# The gyro itself is unaffected: InputPlumber reads it through IIO and the helper services run as root.
KERNEL=="hidraw*", KERNELS=="*8087:0AC2*", TAG-="uaccess", MODE="0600"
"""

VOL_SCRIPT = "/etc/claw-fixes/volkeys.sh"
VOL_UNIT = "claw-volkeys.service"
VOL_UNIT_PATH = "/etc/systemd/system/" + VOL_UNIT
VOL_KEEP = KEEP_DIR + "/claw-volkeys.conf"
VOL_SCRIPT_TEXT = """#!/bin/bash
# MSI Claw 8 EX AI+ (MS-1T91) on SteamOS: the volume keys reach the system only through InputPlumber, which needs a
# "keyboard" output device to pass them on. steamos-manager adds that output for the Claw boards it knows
# (MS-1T41/1T42/1T52: target_devices = ["deck-uhid", "keyboard"]) but does not know MS-1T91 yet, so the keys are dropped.
# This keeps the same two outputs set. It only acts when the keyboard output is missing.
SVC=org.shadowblip.InputPlumber
IF=org.shadowblip.Input.CompositeDevice
while :; do
  for p in $(busctl tree --list "$SVC" 2>/dev/null | grep -E "/CompositeDevice[0-9]+$"); do
    cur=$(busctl get-property "$SVC" "$p" "$IF" TargetDevices 2>/dev/null) || continue
    case "$cur" in
      *"/target/keyboard"*) ;;
      *"/target/gamepad"*) busctl call "$SVC" "$p" "$IF" SetTargetDevices as 2 deck-uhid keyboard >/dev/null 2>&1 \\
                             && echo "added the keyboard output to $p" ;;
    esac
  done
  sleep 5
done
"""
VOL_UNIT_TEXT = """[Unit]
Description=Claw 8 EX: keep InputPlumber keyboard output so the volume keys work
After=inputplumber.service

[Service]
ExecStart=/bin/bash /etc/claw-fixes/volkeys.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
"""

TOOL_DIR = "/etc/claw-fixes/tool"
HEAL_UNIT = "claw-fixes-heal.service"
HEAL_UNIT_PATH = "/etc/systemd/system/" + HEAL_UNIT
HEAL_KEEP = KEEP_DIR + "/claw-fixes-heal.conf"
HEAL_UNIT_TEXT = """[Unit]
Description=Claw 8 EX: re-apply the local fixes if a system update removed any of them
After=multi-user.target inputplumber.service
ConditionPathExists=/etc/claw-fixes/tool/claw-fixes.py

[Service]
Type=exec
ExecStart=/bin/sh -c 'sleep 25; exec /usr/bin/python3 /etc/claw-fixes/tool/claw-fixes.py install gyro sensorhub volkeys mcugyro debugport pins nighttint wakefix --auto'

[Install]
WantedBy=multi-user.target
"""
VERSIONS = "/home/deck/homebrew/plugins/ClawDeck/assets/versions.json"
NOTES = "/home/deck/claw-fixes/notes"
OPTI_PIN = {"version": "0.9.5",
            "url": "https://github.com/optiscaler/OptiScaler/releases/download/v0.9.5/Optiscaler_0.9.5-final.20261116.7z",
            "sha256": "77e3ed76bed04e1fb32bacb5a72799ff172f3da22ed5231c0cf3e84fe6761662"}     # the digest GitHub publishes
XESS_PIN_TAG = "20261120"
PIN_MARK = "Changed locally"
DIAG_DIR = "/etc/claw-fixes/diag"
DIAG_UNITS = {
    "claw-resumewatch.service": """[Unit]
Description=Claw 8 EX (temporary diagnostic): record speed limits for 3 minutes after each wake-up
After=suspend.target

[Service]
ExecStart=/etc/claw-fixes/diag/resume-probe.sh after

[Install]
WantedBy=suspend.target
""",
}
DIAG_FILES = ("resume-probe.sh",)
NT_SCRIPT = "/etc/claw-fixes/nighttint.py"
NT_UNIT = "claw-nighttint.service"
NT_UNIT_PATH = "/etc/systemd/system/" + NT_UNIT
NT_KEEP = KEEP_DIR + "/claw-nighttint.conf"
NT_SCRIPT_TEXT = r'''#!/usr/bin/env python3
"""claw-nighttint: keep Steam's night mode the same colour on every screen (MSI Claw 8 EX, Intel graphics).

gamescope adds the night-mode tint when it composites the picture itself. On this graphics chip it cannot tint the
layers it hands straight to the display hardware, so the Steam menu (blurred, always composited) and everything
else differ. While night mode is on, this sets GAMESCOPE_COMPOSITE_FORCE=1 so every frame is composited; when night
mode goes off it puts the value back to 0 (only if it was the one that set it). Runs as the desktop user.
"""
import re, struct, subprocess, time

def prop(name):
    try:
        r = subprocess.run(["xprop", "-root", name], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0 or "=" not in r.stdout:
        return None
    return [int(x) for x in re.findall(r"-?\d+", r.stdout.split("=", 1)[1])]

def night_on():
    v = prop("GAMESCOPE_COLOR_NIGHT_MODE")
    if not v:
        return False
    return struct.unpack("<f", struct.pack("<I", v[0] & 0xFFFFFFFF))[0] > 0.001      # first value: strength of the tint

ours = False
while True:
    force = prop("GAMESCOPE_COMPOSITE_FORCE")       # None outside Game Mode (no gamescope): do nothing then
    if force is not None:
        on = night_on()
        if on and force[:1] != [1]:
            subprocess.run(["xprop", "-root", "-f", "GAMESCOPE_COMPOSITE_FORCE", "32c", "-set", "GAMESCOPE_COMPOSITE_FORCE", "1"], check=False)
            ours = True
            print("night mode is on: compositing forced", flush=True)
        elif not on and ours and force[:1] == [1]:
            subprocess.run(["xprop", "-root", "-f", "GAMESCOPE_COMPOSITE_FORCE", "32c", "-set", "GAMESCOPE_COMPOSITE_FORCE", "0"], check=False)
            ours = False
            print("night mode is off: compositing back to automatic", flush=True)
        elif on:
            ours = True
    time.sleep(4)
'''
NT_UNIT_TEXT = """[Unit]
Description=Claw 8 EX: same night-mode colour on every screen (force gamescope compositing while night mode is on)

[Service]
User=deck
Environment=DISPLAY=:0
ExecStart=/usr/bin/python3 -u /etc/claw-fixes/nighttint.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
"""
WF_SCRIPT = "/etc/claw-fixes/wakefix.py"
WF_LOG = "/etc/claw-fixes/wakefix.log"
WF_UNIT = "claw-wakefix.service"
WF_UNIT_PATH = "/etc/systemd/system/" + WF_UNIT
WF_KEEP = KEEP_DIR + "/claw-wakefix.conf"
WF_UNIT_TEXT = """[Unit]
Description=Claw 8 EX: end the slow phase after a long sleep (processor stuck at its lowest frequency)

[Service]
ExecStart=/usr/bin/python3 -u /etc/claw-fixes/wakefix.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
"""
DBG_SOCKET = "steam-web-debug-portforward.socket"
DBG_SERVICE = "steam-web-debug-portforward.service"
DBG_MASK = "/etc/systemd/system/" + DBG_SOCKET
DBG_KEEP = KEEP_DIR + "/claw-debugport.conf"
TOOL_FILES = ("claw-fixes.py", "gyro.py", "wakefix.py")      # needed for the boot self-check
TOOL_EXTRA = ("uhb", "kit.zip", "resume-probe.sh")           # copied along when present (uhb: fetched by setup.sh;
                                                             # kit.zip: MSI's sensor kit, only for offline installs)
DESKTOP = {
    "Claw-Fixes-Check.desktop": ("Claw 补丁：检查", "check"),
    "Claw-Fixes-Repair.desktop": ("Claw 补丁：修复", "install"),
}

MCU_GYRO_ADDR = 0x0029          # controller profile memory 0x0029..0x0032: firmware gyro; bit0 of 0x0029 = enable
MCU_NOTE = "/home/deck/claw-mcu-gyro-original.txt"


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


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".claw-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def keep(path, comment, items):
    if os.path.isdir(KEEP_DIR):
        write(path, "\n".join(["## " + comment, *items]) + "\n")


def need_root():
    if os.geteuid() != 0:
        sys.exit("请用 sudo 运行： sudo python3 " + " ".join(sys.argv))


def is_claw():
    return read("/sys/class/dmi/id/board_name").strip() == "MS-1T91"


def gyromod():
    """The gyro installer next to this file (gyro.py, i.e. claw-gyro-steamos.py)."""
    try:
        import gyro as g  # noqa: PLC0415
        if not hasattr(g, "load_clawdeck"):
            raise ImportError("gyro.py is not the installer")
        return g
    except Exception as e:  # noqa: BLE001
        print("  (同目录下没有可用的 gyro.py: %s)" % e)
        return None


# ---------------------------------------------------------------- InputPlumber files of the gyro and the key map
IPCONF_KEEP = KEEP_DIR + "/claw-inputplumber.conf"


def ipconf_state(b):
    """(device file has the gyro source, device file uses ClawDeck's key map, key map file present, on a keep list)"""
    dev = read(b.DEVICE_OVERRIDE)
    return ("name: gyro_3d" in dev, "capability_map_id: %s" % b.MAP_ID in dev, os.path.isfile(b.MAP_OVERRIDE),
            b.DEVICE_OVERRIDE in read(IPCONF_KEEP) and b.MAP_OVERRIDE in read(IPCONF_KEEP))


def ipconf_install(b):
    """Puts back ClawDeck's two InputPlumber files when a system update dropped them, and registers them to be kept.
    The text comes from ClawDeck's own code (buttons.py) and the stock device file. ClawDeck's write_override() is
    not used: it restarts InputPlumber, which on this machine leaves a second controller in Steam until a reboot."""
    imu, swap, mapfile, kept = ipconf_state(b)
    changed = []
    try:
        if not mapfile:
            write(b.MAP_OVERRIDE, b.MAP_TEXT)
            changed.append("按键映射")
        if not (imu and swap):
            text = b.device_override_text(imu=True, swap_map=True, accel=b.accel_in_override())
            if text is None:
                print("  gyro: 系统里没有这款机型的 InputPlumber 文件，无法恢复陀螺仪来源"); return
            write(b.DEVICE_OVERRIDE, text)
            changed.append("陀螺仪来源")
    except Exception as e:  # noqa: BLE001 - a ClawDeck whose buttons.py changed must not break the other fixes
        print("  gyro: 恢复 InputPlumber 文件时出错，未改动: %s" % e); return
    if not kept or changed:
        keep(IPCONF_KEEP, "claw-inputplumber: keeps ClawDeck's InputPlumber device file (gyro source) and key map for the Claw 8 EX.",
             [b.DEVICE_OVERRIDE, b.MAP_OVERRIDE])
    if changed:
        print("  gyro: 已恢复 InputPlumber 的%s，重启掌机后生效（不要手动重启 inputplumber 服务）" % "和".join(changed))


# ---------------------------------------------------------------- sensor hub node
def sensorhub_node():
    for h in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        if "8087:00000AC2" in read(h + "/device/uevent").upper():
            return "/dev/" + os.path.basename(h)
    return None


def sensorhub_state():
    rule = read(SENSOR_RULE).strip() == SENSOR_RULE_TEXT.strip()
    node = sensorhub_node()
    if not node:
        return rule, None, None
    mode = os.stat(node).st_mode & 0o777
    ok, acl = run(["getfacl", "-p", node])
    user_acl = bool(re.search(r"^user:[A-Za-z0-9_]+:", acl, re.M)) if ok else None
    return rule, node, (mode & 0o077 == 0 and not user_acl)


def sensorhub_install():
    rule, _node, tight = sensorhub_state()
    if rule and tight is not False and os.path.exists(SENSOR_KEEP):
        print("  sensorhub: 已在位，跳过"); return
    write(SENSOR_RULE, SENSOR_RULE_TEXT)
    keep(SENSOR_KEEP, "claw-sensorhub: keeps the rule that makes the sensor hub raw node root-only (controller after wake).", [SENSOR_RULE])
    run(["udevadm", "control", "--reload"])
    node = sensorhub_node()
    if node:
        run(["udevadm", "trigger", "--action=change", node]); time.sleep(1)
        run(["setfacl", "-b", node]); os.chmod(node, 0o600)
    print("  sensorhub: 规则已写入" + ("，当前节点 %s 已收紧。已在运行的游戏需重启一次才生效" % node if node else "（传感器中枢当前不存在，开机后自动生效）"))


def sensorhub_remove():
    for f in (SENSOR_RULE, SENSOR_KEEP):
        try: os.remove(f)
        except OSError: pass
    run(["udevadm", "control", "--reload"])
    node = sensorhub_node()
    if node:
        run(["udevadm", "trigger", "--action=change", node])
    print("  sensorhub: 规则已删除（重启后完全恢复原状）")


# ---------------------------------------------------------------- volume keys
def volkeys_state():
    files = read(VOL_SCRIPT).strip() == VOL_SCRIPT_TEXT.strip() and read(VOL_UNIT_PATH).strip() == VOL_UNIT_TEXT.strip()
    en, _ = run(["systemctl", "is-enabled", "--quiet", VOL_UNIT])
    act, _ = run(["systemctl", "is-active", "--quiet", VOL_UNIT])
    ok, tree = run(["busctl", "tree", "--list", "org.shadowblip.InputPlumber"])
    kb = None
    if ok:
        comps = re.findall(r"^\S*/CompositeDevice\d+$", tree, re.M)
        if comps:
            kb = all("/target/keyboard" in run(["busctl", "get-property", "org.shadowblip.InputPlumber", p, "org.shadowblip.Input.CompositeDevice", "TargetDevices"])[1] for p in comps)
    return files, en, act, kb


def volkeys_install():
    files, en, act, _kb = volkeys_state()
    if files and en and act and os.path.exists(VOL_KEEP):
        print("  volkeys: 已在位，跳过"); return
    write(VOL_SCRIPT, VOL_SCRIPT_TEXT, 0o755)
    write(VOL_UNIT_PATH, VOL_UNIT_TEXT)
    keep(VOL_KEEP, "claw-volkeys: keeps the Claw 8 EX volume-key fix across SteamOS updates.",
         [VOL_SCRIPT, VOL_UNIT_PATH, "/etc/systemd/system/multi-user.target.wants/" + VOL_UNIT])
    run(["systemctl", "daemon-reload"])
    ok, out = run(["systemctl", "enable", "--now", VOL_UNIT])
    run(["systemctl", "restart", VOL_UNIT])
    print("  volkeys: " + ("服务已启用" if ok else "启用失败: " + out))


def volkeys_remove():
    run(["systemctl", "disable", "--now", VOL_UNIT])
    for f in (VOL_UNIT_PATH, VOL_SCRIPT, VOL_KEEP):
        try: os.remove(f)
        except OSError: pass
    try: os.rmdir(os.path.dirname(VOL_SCRIPT))
    except OSError: pass
    run(["systemctl", "daemon-reload"])
    print("  volkeys: 已撤销（重启后音量键回到无效状态）")


# ---------------------------------------------------------------- controller firmware gyro
def mcu_paths():
    """(hidraw node of the controller's config interface, usb bus, usb device number) or None."""
    for h in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        u = read(h + "/device/uevent")
        if "0DB0" in u.upper() and "/input1" in u:
            usb = os.path.realpath(h + "/device")
            while usb != "/" and not os.path.exists(usb + "/busnum"):
                usb = os.path.dirname(usb)
            try:
                return "/dev/" + os.path.basename(h), int(read(usb + "/busnum")), int(read(usb + "/devnum"))
            except ValueError:
                return None
    return None


def mcu_read(addr, n):
    """Read controller profile memory. The request goes out over hidraw; the reply is taken from usbmon,
    because the kernel driver hides replies it did not ask for. Returns bytes or None."""
    p = mcu_paths()
    if not p:
        return None
    node, bus, dev = p
    run(["modprobe", "usbmon"])
    try:
        mon = open("/sys/kernel/debug/usb/usbmon/%du" % bus, "rb", buffering=0)
    except OSError:
        return None
    os.set_blocking(mon.fileno(), False)
    fd = os.open(node, os.O_RDWR)
    pkt = bytes([0x0F, 0, 0, 0x3C, 0x04, 0x01, addr >> 8, addr & 0xFF, n]); pkt += bytes(64 - len(pkt))
    time.sleep(0.05)
    try: mon.read(1 << 20)
    except Exception: pass  # noqa: BLE001
    os.write(fd, pkt)
    buf = b""; end = time.time() + 0.6
    while time.time() < end:
        if select.select([mon], [], [], 0.05)[0]:
            c = mon.read(1 << 16)
            if c: buf += c
    os.close(fd); mon.close()
    res = None
    for ln in buf.decode("ascii", "replace").splitlines():
        m = re.match(r"\S+ \d+ C Ii:%d:%03d:\d+ \S+ \d+ = (.*)" % (bus, dev), ln)
        if m:
            try: data = bytes.fromhex(m.group(1).replace(" ", ""))
            except ValueError: continue
            if len(data) > 8 + n and data[0] == 0x10 and data[4] == 0x05 and data[6] == (addr >> 8) and data[7] == (addr & 0xFF):
                res = data[9:9 + n]
    return res


def mcu_write(addr, val):
    p = mcu_paths()
    if not p:
        return False
    fd = os.open(p[0], os.O_RDWR)
    pkt = bytes([0x0F, 0, 0, 0x3C, 0x21, 0x01, addr >> 8, addr & 0xFF, 0x01, val]); pkt += bytes(64 - len(pkt))
    os.write(fd, pkt); time.sleep(0.1)
    s = bytes([0x0F, 0, 0, 0x3C, 0x22]); s += bytes(64 - len(s))
    os.write(fd, s); time.sleep(0.3)
    os.close(fd)
    return True


def mcugyro_set(enable):
    cur = mcu_read(MCU_GYRO_ADDR, 10)
    if cur is None:
        print("  mcugyro: 读不到手柄配置（需要 root 和 usbmon），未改动"); return
    want = (cur[0] | 1) if enable else (cur[0] & 0xFE)
    if want == cur[0]:
        print("  mcugyro: 手柄自带陀螺仪已经是%s状态 (0x0029=%02x)" % ("开启" if enable else "关闭", cur[0])); return
    with open(MCU_NOTE, "a", encoding="utf-8") as f:
        f.write("%s claw-fixes: block 0029..0032 was %s; writing 0029=%02x\n" % (time.strftime("%F %T"), cur.hex(" "), want))
    mcu_write(MCU_GYRO_ADDR, want)
    back = mcu_read(MCU_GYRO_ADDR, 10)
    print("  mcugyro: 0x0029 %02x -> %02x，回读 %s" % (cur[0], want, back.hex(" ") if back else "失败"))


# ---------------------------------------------------------------- Steam debugging port
def debugport_state():
    """(masked, listening on a non-local address)"""
    _ok, en = run(["systemctl", "is-enabled", DBG_SOCKET])
    _ok, ss = run(["ss", "-tlnH"])
    open_ = bool(re.search(r"(?m)^\S+\s+\S+\s+\S+\s+(\*|0\.0\.0\.0|\[::\]):8081\s", ss))
    return en.strip().splitlines()[-1:] == ["masked"], open_


def debugport_install():
    masked, open_ = debugport_state()
    if masked and not open_ and os.path.exists(DBG_KEEP):
        print("  debugport: 已关闭，跳过"); return
    run(["systemctl", "mask", "--now", DBG_SOCKET])
    run(["systemctl", "stop", DBG_SERVICE])
    keep(DBG_KEEP, "claw-debugport: keeps the Steam CEF debugging port forward (8081 on all interfaces) switched off.", [DBG_MASK])
    masked, open_ = debugport_state()
    print("  debugport: " + ("8081 端口已关闭" if masked and not open_ else "未能关闭 (masked=%s, 仍在监听=%s)" % (masked, open_)))


def debugport_remove():
    run(["systemctl", "unmask", DBG_SOCKET])
    try: os.remove(DBG_KEEP)
    except OSError: pass
    run(["systemctl", "start", DBG_SOCKET])
    print("  debugport: 已恢复系统默认（8081 端口重新对局域网开放）")


# ---------------------------------------------------------------- ClawDeck's pinned versions
def _ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])


def _picks_debug(tag, pattern):
    return fnmatch.fnmatch(("xess-xmx-linux-%s-debug.zip" % tag).lower(), str(pattern).lower())


def pins_state():
    """None when ClawDeck's version file cannot be read, else (data, optiscaler ok, driver ok)."""
    try:
        with open(VERSIONS, encoding="utf-8") as f:
            d = json.load(f)
        o, x = d["optiscaler"], d["xess_xmx_linux"]
        opti_ok = _ver(o["version"]) >= _ver(OPTI_PIN["version"])
        xess_ok = str(x["tag"]) >= XESS_PIN_TAG and not _picks_debug(x["tag"], x.get("asset_glob", "*"))
        return d, opti_ok, xess_ok
    except (OSError, ValueError, KeyError, TypeError):
        return None


def xess_installed():
    """(tag, is the -debug build) of the XeSS XMX driver package in use, from ClawDeck's per-game environment file."""
    env = read("/home/deck/.local/share/clawdeck/xmx.env") + read("/home/deck/.config/environment.d/50-xess-xmx.conf")
    m = re.search(r"/(xess-xmx-linux-(\d+)[^/]*)/(?:kernels|run/)", env)
    return (m.group(2), "-debug" in m.group(1)) if m else (None, None)


def pins_install():
    st = pins_state()
    if st is None:
        print("  pins: 读不到 ClawDeck 的版本文件（没装 ClawDeck，或它的格式变了），未改动"); return
    d, opti_ok, xess_ok = st
    if opti_ok and xess_ok:
        print("  pins: ClawDeck 固定的版本已满足要求，跳过"); return
    raw = read(VERSIONS)
    if PIN_MARK not in raw:                       # ClawDeck's own file: keep a copy before the first change
        write(os.path.join(NOTES, "clawdeck-versions.json.original"), raw)
        try: shutil.chown(os.path.join(NOTES, "clawdeck-versions.json.original"), "deck", "deck")
        except (LookupError, OSError): pass
    o, x = d["optiscaler"], d["xess_xmx_linux"]
    done = []
    if not opti_ok:
        was = o["version"]
        o.update(OPTI_PIN)
        o["note"] = "%s by claw-fixes: OptiScaler %s -> %s (sha256 = the digest GitHub publishes for the asset). A ClawDeck update replaces this file." % (PIN_MARK, was, OPTI_PIN["version"])
        done.append("OptiScaler %s -> %s" % (was, OPTI_PIN["version"]))
    if not xess_ok:
        was = "%s (%s)" % (x["tag"], x.get("asset_glob"))
        if str(x["tag"]) < XESS_PIN_TAG:
            x["tag"] = XESS_PIN_TAG
        x["asset_glob"] = "xess-xmx-linux-%s.zip" % x["tag"]     # the standard archive; a wildcard also matches the -debug one
        x["note"] = "%s by claw-fixes: was %s. A ClawDeck update replaces this file." % (PIN_MARK, was)
        done.append("XeSS 驱动 %s -> %s 普通包" % (was, x["tag"]))
    st0 = os.stat(VERSIONS)
    tmp = VERSIONS + ".claw-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2, ensure_ascii=False); f.write("\n")
    os.chmod(tmp, st0.st_mode & 0o7777); os.chown(tmp, st0.st_uid, st0.st_gid)
    os.replace(tmp, VERSIONS)
    print("  pins: " + "；".join(done))
    tag, dbg = xess_installed()
    if tag and (tag < str(x["tag"]) or dbg):
        print("  pins: 现在装着的驱动是 %s%s；在 ClawDeck 的 Setup 里点一次安装 XeSS 驱动就会换成 %s 普通版" % (tag, " 调试版" if dbg else "", x["tag"]))


def pins_remove():
    for name in ("clawdeck-versions.json.original", "clawdeck-versions.json.beta20-original"):
        bak = os.path.join(NOTES, name)
        if os.path.isfile(bak) and PIN_MARK in read(VERSIONS):
            st0 = os.stat(VERSIONS)
            write(VERSIONS, read(bak), st0.st_mode & 0o7777)
            os.chown(VERSIONS, st0.st_uid, st0.st_gid)
            print("  pins: 已恢复 ClawDeck 自带的版本文件（%s）。已经装好的驱动和游戏里的 OptiScaler 不受影响" % name); return
    print("  pins: 版本文件没有被本工具改过，或找不到备份，未改动")


# ---------------------------------------------------------------- temporary diagnostics (optional)
def diag_state():
    act, _ = run(["systemctl", "is-active", "--quiet", "claw-keywatch.service"])     # removed 2026-11-28; listed if left over
    en, _ = run(["systemctl", "is-enabled", "--quiet", "claw-resumewatch.service"])
    return act, en, os.path.isdir(DIAG_DIR)


def diag_install():
    missing = [f for f in DIAG_FILES if not os.path.isfile(os.path.join(HERE, f)) and not os.path.isfile(os.path.join(DIAG_DIR, f))]
    if missing:
        print("  diag: 同目录下缺少 %s，无法安装" % " ".join(missing)); return
    for f in DIAG_FILES:
        if os.path.isfile(os.path.join(HERE, f)):
            write(os.path.join(DIAG_DIR, f), read(os.path.join(HERE, f)), 0o755)
    for unit, text in DIAG_UNITS.items():
        write("/etc/systemd/system/" + unit, text)
    run(["systemctl", "daemon-reload"])
    run(["systemctl", "enable", "claw-resumewatch.service"])
    print("  diag: 唤醒记录已启用（日志在 %s）" % DIAG_DIR)


def diag_remove():
    act, en, there = diag_state()
    if not (act or en or there):
        return
    run(["systemctl", "disable", "--now", "claw-keywatch.service"])
    run(["systemctl", "disable", "claw-resumewatch.service"])
    for unit in (*DIAG_UNITS, "claw-keywatch.service"):
        try: os.remove("/etc/systemd/system/" + unit)
        except OSError: pass
    run(["systemctl", "daemon-reload"])
    tr = "/sys/kernel/tracing"                     # the key watcher's kernel probe
    for path, text in ((tr + "/instances/clawkey/events/kprobes/clawkey/enable", "0"), (tr + "/kprobe_events", "-:clawkey\n")):
        try:
            fd = os.open(path, os.O_WRONLY | (os.O_APPEND if path.endswith("kprobe_events") else os.O_TRUNC))
            os.write(fd, text.encode()); os.close(fd)
        except OSError:
            pass
    try: os.rmdir(tr + "/instances/clawkey")
    except OSError: pass
    kept = []
    for f in sorted(glob.glob(DIAG_DIR + "/*.log")):   # the logs go to the notes folder, the rest is deleted
        dst = os.path.join(NOTES, "diag-" + os.path.basename(f))
        try:
            os.makedirs(NOTES, exist_ok=True); shutil.copyfile(f, dst); shutil.chown(dst, "deck", "deck"); kept.append(os.path.basename(dst))
        except (OSError, LookupError):
            pass
    shutil.rmtree(DIAG_DIR, ignore_errors=True)
    print("  diag: 两个临时诊断已删除" + ("，日志留在 %s: %s" % (NOTES, " ".join(kept)) if kept else ""))


# ---------------------------------------------------------------- night mode tint
def nighttint_state():
    files = read(NT_SCRIPT).strip() == NT_SCRIPT_TEXT.strip() and read(NT_UNIT_PATH).strip() == NT_UNIT_TEXT.strip()
    en, _ = run(["systemctl", "is-enabled", "--quiet", NT_UNIT])
    act, _ = run(["systemctl", "is-active", "--quiet", NT_UNIT])
    return files, en, act


def nighttint_install():
    files, en, act = nighttint_state()
    if files and en and act and os.path.exists(NT_KEEP):
        print("  nighttint: 已在位，跳过"); return
    write(NT_SCRIPT, NT_SCRIPT_TEXT, 0o755)
    write(NT_UNIT_PATH, NT_UNIT_TEXT)
    keep(NT_KEEP, "claw-nighttint: keeps the service that makes Steam's night mode the same colour on every screen.",
         [NT_SCRIPT, NT_UNIT_PATH, "/etc/systemd/system/multi-user.target.wants/" + NT_UNIT])
    run(["systemctl", "daemon-reload"])
    ok, out = run(["systemctl", "enable", NT_UNIT])
    run(["systemctl", "restart", NT_UNIT])
    print("  nighttint: " + ("服务已启用" if ok else "启用失败: " + out))


def nighttint_remove():
    run(["systemctl", "disable", "--now", NT_UNIT])
    for f in (NT_UNIT_PATH, NT_SCRIPT, NT_KEEP):
        try: os.remove(f)
        except OSError: pass
    run(["systemctl", "daemon-reload"])
    run(["runuser", "-u", "deck", "--", "env", "DISPLAY=:0", "xprop", "-root", "-f", "GAMESCOPE_COMPOSITE_FORCE", "32c", "-set", "GAMESCOPE_COMPOSITE_FORCE", "0"])
    print("  nighttint: 已撤销（夜间模式下 Steam 菜单和其他界面的色温会再次不一致）")


# ---------------------------------------------------------------- slow phase after a long sleep
def wakefix_state():
    src = os.path.join(HERE, "wakefix.py")
    files = read(WF_UNIT_PATH).strip() == WF_UNIT_TEXT.strip() and bool(read(WF_SCRIPT)) and (
        not os.path.isfile(src) or read(src) == read(WF_SCRIPT))
    en, _ = run(["systemctl", "is-enabled", "--quiet", WF_UNIT])
    act, _ = run(["systemctl", "is-active", "--quiet", WF_UNIT])
    text = read(WF_LOG)
    return files, en, act, len(re.findall(r"woke after", text)), len(re.findall(r"THROTTLED", text)), len(re.findall(r"back to normal", text))


def wakefix_install():
    files, en, act, _w, _t, _c = wakefix_state()
    if files and en and act and os.path.exists(WF_KEEP):
        print("  wakefix: 已在位，跳过"); return
    src = os.path.join(HERE, "wakefix.py")
    if os.path.isfile(src) and os.path.abspath(src) != WF_SCRIPT:
        write(WF_SCRIPT, read(src), 0o755)
    if not read(WF_SCRIPT):
        print("  wakefix: 同目录下没有 wakefix.py，无法安装"); return
    write(WF_UNIT_PATH, WF_UNIT_TEXT)
    keep(WF_KEEP, "claw-wakefix: keeps the service that ends the slow phase after a long sleep.",
         [WF_SCRIPT, WF_UNIT_PATH, "/etc/systemd/system/multi-user.target.wants/" + WF_UNIT])
    run(["systemctl", "daemon-reload"])
    ok, out = run(["systemctl", "enable", WF_UNIT])
    run(["systemctl", "restart", WF_UNIT])
    print("  wakefix: " + ("服务已启用（试验性，结果记在 %s）" % WF_LOG if ok else "启用失败: " + out))


def wakefix_remove():
    run(["systemctl", "disable", "--now", WF_UNIT])
    for f in (WF_UNIT_PATH, WF_SCRIPT, WF_KEEP):
        try: os.remove(f)
        except OSError: pass
    run(["systemctl", "daemon-reload"])
    print("  wakefix: 已撤销（记录保留在 %s）" % WF_LOG)


# ---------------------------------------------------------------- self-heal (persistence)
def selfheal_state():
    tool = all(os.path.isfile(os.path.join(TOOL_DIR, f)) for f in TOOL_FILES)
    same = tool and read(os.path.join(TOOL_DIR, "claw-fixes.py")) == read(os.path.abspath(__file__))
    unit = read(HEAL_UNIT_PATH).strip() == HEAL_UNIT_TEXT.strip()
    en, _ = run(["systemctl", "is-enabled", "--quiet", HEAL_UNIT])
    return tool, same, unit, en


def selfheal_install():
    tool, same, unit, en = selfheal_state()
    if HERE != TOOL_DIR:
        missing = [f for f in TOOL_FILES if not os.path.isfile(os.path.join(HERE, f))]
        if missing:
            print("  selfheal: 同目录下缺少 %s，无法安装" % " ".join(missing)); return
        os.makedirs(TOOL_DIR, exist_ok=True)
        for f in (*TOOL_FILES, *(x for x in TOOL_EXTRA if os.path.isfile(os.path.join(HERE, x)))):
            dst = os.path.join(TOOL_DIR, f)
            shutil.copyfile(os.path.join(HERE, f), dst + ".claw-tmp")
            os.chmod(dst + ".claw-tmp", 0o755 if f in ("uhb", "claw-fixes.py") else 0o644)
            os.chown(dst + ".claw-tmp", 0, 0)
            os.replace(dst + ".claw-tmp", dst)
        os.chown(TOOL_DIR, 0, 0); os.chmod(TOOL_DIR, 0o755)
    write(HEAL_UNIT_PATH, HEAL_UNIT_TEXT)
    # the gyro "attach" safety net stays, but its 8 s wait must not hold up multi-user.target
    attach = "/etc/systemd/system/claw-gyro-attach.service"
    txt = read(attach)
    if "Type=oneshot" in txt:
        write(attach, txt.replace("Type=oneshot", "Type=exec"))
    keep(HEAL_KEEP, "claw-fixes-heal: keeps the tool and the boot service that re-applies the Claw 8 EX fixes after an update.",
         [TOOL_DIR + "/*", HEAL_UNIT_PATH, "/etc/systemd/system/multi-user.target.wants/" + HEAL_UNIT])
    run(["systemctl", "daemon-reload"])
    ok, out = run(["systemctl", "enable", HEAL_UNIT])
    desk = "/home/deck/Desktop"
    if os.path.isdir(desk) and os.path.isdir("/home/deck/claw-fixes"):
        for name, (title, cmd) in DESKTOP.items():
            path = os.path.join(desk, name)
            write(path, "[Desktop Entry]\nType=Application\nName=%s\nTerminal=false\nIcon=applications-system\n"
                        "Exec=konsole --hold -e sudo python3 /home/deck/claw-fixes/claw-fixes.py %s\n" % (title, cmd), 0o755)
            try: shutil.chown(path, "deck", "deck")
            except (LookupError, OSError): pass
    print("  selfheal: 工具已放到 %s，开机自检服务%s" % (TOOL_DIR, "已启用" if ok else "启用失败: " + out))


def selfheal_remove():
    run(["systemctl", "disable", HEAL_UNIT])
    for f in (HEAL_UNIT_PATH, HEAL_KEEP, *("/home/deck/Desktop/" + n for n in DESKTOP)):
        try: os.remove(f)
        except OSError: pass
    shutil.rmtree(TOOL_DIR, ignore_errors=True)
    run(["systemctl", "daemon-reload"])
    print("  selfheal: 已撤销")


# ---------------------------------------------------------------- commands
def check():
    board = read("/sys/class/dmi/id/board_name").strip()
    say("OK" if is_claw() else "FAIL", "主板: %s（需要 MS-1T91）" % (board or "读不到"))
    g = gyromod()
    if g:
        _plugin, cg, _b = g.load_clawdeck()
        if cg is None:
            say("FAIL", "gyro: 没找到 ClawDeck 插件")
        else:
            inst, dev = cg.installed(), cg.iio("gyro_3d")
            say("OK" if inst and dev else ("FAIL" if not inst else "??"),
                "gyro: 文件%s；gyro_3d 设备%s%s" % ("已安装" if inst else "未安装", "存在" if dev else "不存在", "" if dev or not inst else "（刚装完需要完全关机再开机）"))
            m = re.search(r"firmware_class\.path=(\S+)", read("/proc/cmdline"))
            say("OK" if m and m.group(1) == cg.FW_DIR else "FAIL", "gyro: 内核参数 firmware_class.path %s（由 ClawDeck 的 VRR fix 提供）" % ("已生效" if m and m.group(1) == cg.FW_DIR else "缺失"))
            imu, swap, mapfile, kept = ipconf_state(_b)
            say("OK" if imu and swap and mapfile and kept else "FAIL", "gyro: InputPlumber 配置里陀螺仪来源%s，按键映射%s，系统更新保留%s" % (
                "在" if imu else "不在", "在" if swap and mapfile else "不在", "已登记" if kept else "未登记"))
    rule, node, tight = sensorhub_state()
    say("OK" if rule and tight is not False else "FAIL", "sensorhub: 规则%s；节点 %s %s" % ("在" if rule else "不在", node or "(当前不存在)", {True: "仅 root 可访问", False: "仍对普通程序开放", None: ""}[tight]))
    files, en, act, kb = volkeys_state()
    say("OK" if files and en and act and kb is not False else "FAIL", "volkeys: 文件%s，开机自启%s，运行%s；InputPlumber 的 keyboard 输出%s" % (
        "在" if files else "缺失或被改动", "是" if en else "否", "是" if act else "否", {True: "在", False: "不在", None: "无法判断"}[kb]))
    if os.geteuid() == 0:
        cur = mcu_read(MCU_GYRO_ADDR, 10)
        if cur is None:
            say("??", "mcugyro: 读不到手柄配置")
        else:
            say("OK" if not cur[0] & 1 else "FAIL", "mcugyro: 手柄固件自带陀螺仪%s (0x0029..0032 = %s)" % ("已关闭" if not cur[0] & 1 else "开启中，会和 Steam 的陀螺仪叠加", cur.hex(" ")))
    else:
        say("??", "mcugyro: 需要 sudo 才能读取手柄配置")
    masked, open_ = debugport_state()
    say("OK" if masked and not open_ else "FAIL", "debugport: Steam 调试端口 8081 %s" % ("已关闭" if masked and not open_ else "对局域网开放"))
    files, en, act = nighttint_state()
    def xp(name):                                  # read from the session's own display, as the desktop user
        cmd = ["env", "DISPLAY=:0", "xprop", "-root", name]
        ok, out = run((["runuser", "-u", "deck", "--"] if os.geteuid() == 0 else []) + cmd, 8)
        return [int(x) for x in re.findall(r"-?\d+", out.split("=", 1)[1])] if ok and "=" in out else None
    night, force = xp("GAMESCOPE_COLOR_NIGHT_MODE"), xp("GAMESCOPE_COMPOSITE_FORCE")
    night_on = bool(night) and struct.unpack("<f", struct.pack("<I", night[0] & 0xFFFFFFFF))[0] > 0.001
    now = ("不在游戏模式，无法读取" if force is None else
           "夜间模式开着，强制合成%s" % ("已生效" if force[:1] == [1] else "未生效") if night_on else "夜间模式关着，不干预")
    say("OK" if files and en and act and not (night_on and force is not None and force[:1] != [1]) else "FAIL",
        "nighttint: 文件%s，开机自启%s，运行%s；%s" % ("在" if files else "缺失或被改动", "是" if en else "否", "是" if act else "否", now))
    files, en, act, wakes, thr, cleared = wakefix_state()
    say("OK" if files and en and act else "FAIL", "wakefix: 文件%s，开机自启%s，运行%s；已记录 %d 次唤醒，其中 %d 次出现降速，%d 次被提前解除（试验性）" % (
        "在" if files else "缺失或版本不同", "是" if en else "否", "是" if act else "否", wakes, thr, cleared))
    st = pins_state()
    if st is None:
        say("??", "pins: 读不到 ClawDeck 的版本文件")
    else:
        d, opti_ok, xess_ok = st
        tag, dbg = xess_installed()
        say("OK" if opti_ok and xess_ok else "FAIL", "pins: ClawDeck 固定 OptiScaler %s%s，XeSS 驱动 %s%s；现在装着的驱动: %s" % (
            d["optiscaler"]["version"], "" if opti_ok else "（低于 %s）" % OPTI_PIN["version"],
            d["xess_xmx_linux"]["tag"], "" if xess_ok else "（过旧或会选中调试包）",
            "%s %s" % (tag, "调试版" if dbg else "普通版") if tag else "未安装"))
    tool, same, unit, en = selfheal_state()
    say("OK" if tool and same and unit and en else "FAIL", "selfheal: 工具副本%s，开机自检服务%s" % (
        ("在且为最新" if same else "在但版本不同") if tool else "不在", "已启用" if unit and en else "未启用"))
    act, en, there = diag_state()
    if act or en or there:
        say("临时", "diag: 唤醒记录%s%s（临时诊断，查清问题后运行 remove diag 删除）" % ("已启用" if en else "未启用", "；旧的按键记录还在运行" if act else ""))


def install(names):
    need_root()
    if not is_claw() and "--force" not in sys.argv:
        sys.exit("这不是 Claw 8 EX AI+ (MS-1T91)，已停止。")
    if "gyro" in names:
        g = gyromod()
        if g:
            _plugin, cg, _b = g.load_clawdeck()
            if cg is not None and cg.installed():
                print("  gyro: 已安装，跳过")
            else:
                kit = g.opt("--kit") or (os.path.join(HERE, "kit.zip") if os.path.isfile(os.path.join(HERE, "kit.zip")) else None)
                if not g.opt("--uhb") and os.path.isfile(os.path.join(HERE, "uhb")):
                    sys.argv += ["--uhb", os.path.join(HERE, "uhb")]
                g.install(kit, "--force" in sys.argv)
            if cg is not None and cg.installed():
                ipconf_install(_b)
    if "sensorhub" in names:
        sensorhub_install()
    if "volkeys" in names:
        volkeys_install()
    if "mcugyro" in names:
        try:
            mcugyro_set(False)
        except Exception as e:  # noqa: BLE001 - never let the controller query break a boot-time run
            print("  mcugyro: 出错，未改动: %s" % e)
    if "debugport" in names:
        debugport_install()
    if "pins" in names:
        pins_install()
    if "nighttint" in names:
        nighttint_install()
    if "wakefix" in names:
        wakefix_install()
    if "diag" in names:
        diag_install()
    if "selfheal" in names:
        selfheal_install()
    if "--auto" in sys.argv:
        return
    print("\n完成。当前状态：")
    check()


def remove(names):
    need_root()
    if "volkeys" in names:
        volkeys_remove()
    if "gyro" in names:
        g = gyromod()
        if g:
            g.remove()
        try: os.remove(IPCONF_KEEP)
        except OSError: pass
    if "sensorhub" in names:
        if "gyro" not in names:
            _r, _n, _t = sensorhub_state()
            print("  注意: 陀螺仪还装着时去掉 sensorhub，休眠唤醒后游戏里手柄会失灵")
        sensorhub_remove()
    if "mcugyro" in names:
        print("  mcugyro: 保持关闭不动。想重新打开手柄固件自带的陀螺仪，用 restore-msi-gyro")
    if "debugport" in names:
        debugport_remove()
    if "pins" in names:
        pins_remove()
    if "nighttint" in names:
        nighttint_remove()
    if "wakefix" in names:
        wakefix_remove()
    if "diag" in names:
        diag_remove()
    if "selfheal" in names:
        selfheal_remove()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts_with_value = {"--kit", "--uhb"}
    raw = sys.argv[1:]
    args = [a for i, a in enumerate(raw) if not a.startswith("--") and not (i > 0 and raw[i - 1] in opts_with_value)]
    mode = args[0] if args else "check"
    names = [n for n in args[1:] if n in ALL + OPTIONAL] or list(ALL + OPTIONAL if mode == "remove" else ALL)
    bad = [n for n in args[1:] if n not in ALL + OPTIONAL]
    if bad:
        sys.exit("不认识的项目: %s（可用: %s）" % (" ".join(bad), " ".join(ALL + OPTIONAL)))
    if mode == "check":
        check()
    elif mode == "install":
        install(names)
    elif mode == "remove":
        remove(names)
    elif mode == "restore-msi-gyro":
        need_root(); mcugyro_set(True)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
