#!/bin/bash
# setup.sh - install the Claw 8 EX AI+ fixes on SteamOS.
#
# Run as the normal user (deck) in Desktop Mode's Konsole, from a copy of this repository:
#     bash fixes/setup.sh            install everything (asks for your sudo password once)
#     bash fixes/setup.sh check      only show what is missing; changes nothing
#
# What it does:
#   1. checks that this is an MS-1T91 on SteamOS with ClawDeck and its VRR fix in place
#   2. copies the tool to ~/claw-fixes (the place the desktop shortcuts and the boot self-check expect)
#   3. downloads udev-hid-bpf from Valve's own package source if the system has none (needed by the gyro)
#   4. runs:  sudo python3 ~/claw-fixes/claw-fixes.py install
# It downloads nothing else. MSI's sensor firmware is fetched and checksum-verified by ClawDeck's own code during
# the gyro step.
set -u
SRC="$(cd "$(dirname "$0")" && pwd)"
DST="$HOME/claw-fixes"
MODE="${1:-install}"
# udev-hid-bpf builds this script has been used with (sha256 of usr/bin/udev-hid-bpf)
KNOWN_UHB="682c8472d701ada7a8ffc836cb41f40fe56da03f74a6fe738175e5abd50421b2"

ok()   { printf '[ OK ] %s\n' "$*"; }
bad()  { printf '[FAIL] %s\n' "$*"; FAILED=1; }
note() { printf '       %s\n' "$*"; }
FAILED=0

echo "== 检查前置条件"
BOARD="$(cat /sys/class/dmi/id/board_name 2>/dev/null)"
if [ "$BOARD" = "MS-1T91" ]; then ok "主板 MS-1T91 (Claw 8 EX AI+)"; else bad "主板是 '${BOARD:-读不到}'，这些补丁只适用于 MS-1T91"; fi

if grep -q '^ID="\?steamos' /etc/os-release 2>/dev/null; then
  ok "SteamOS $(sed -n 's/^VERSION_ID="\?\([^"]*\)"\?/\1/p' /etc/os-release)，内核 $(uname -r)"
  note "补丁只在 SteamOS 3.10.1 (Preview) 上测试过"
else
  bad "这不是 SteamOS"
fi

if [ "$(id -u)" = 0 ]; then bad "请用普通用户运行（不要加 sudo），脚本会在需要时自己询问密码"; fi

PLUGIN="$HOME/homebrew/plugins/ClawDeck"
if [ -f "$PLUGIN/py_modules/clawdeck/gyro.py" ]; then
  ok "ClawDeck 已安装"
else
  bad "没有找到 ClawDeck 插件"
  note "先装 Decky Loader (https://decky.xyz)，再在 Decky 里从 URL 安装 ClawDeck："
  note "https://github.com/IHulkSmashI/ClawDeck/releases"
fi

if grep -q 'firmware_class.path=/etc/firmware' /proc/cmdline; then
  ok "ClawDeck 的 VRR fix 已生效（陀螺仪需要它设置的内核参数）"
else
  bad "内核参数里没有 firmware_class.path=/etc/firmware"
  note "在 ClawDeck 的 Setup / Fixes 页安装 VRR fix，然后重启掌机，再运行本脚本"
fi

for f in claw-fixes.py gyro.py wakefix.py; do
  [ -f "$SRC/$f" ] || bad "仓库里缺少 fixes/$f"
done

if [ "$FAILED" != 0 ]; then
  echo
  echo "有前置条件不满足，没有做任何改动。处理上面标 FAIL 的项目后重新运行。"
  exit 1
fi
if [ "$MODE" = "check" ]; then
  echo
  echo "前置条件都满足。运行  bash fixes/setup.sh  开始安装。"
  [ -f "$DST/claw-fixes.py" ] && { echo; echo "== 已安装的补丁状态"; sudo python3 "$DST/claw-fixes.py" check; }
  exit 0
fi

echo
echo "== 把工具放到 $DST"
mkdir -p "$DST/notes"
for f in claw-fixes.py gyro.py wakefix.py resume-probe.sh; do
  [ -f "$SRC/$f" ] && cp -f "$SRC/$f" "$DST/$f"
done
chmod 755 "$DST/claw-fixes.py" "$DST/resume-probe.sh" 2>/dev/null
ok "已复制"

echo
echo "== udev-hid-bpf（加载陀螺仪程序用的工具）"
if command -v udev-hid-bpf >/dev/null 2>&1; then
  ok "系统里已经有: $(command -v udev-hid-bpf)"
elif [ -x /etc/claw-gyro/bin/udev-hid-bpf ]; then
  ok "之前已安装: /etc/claw-gyro/bin/udev-hid-bpf"
elif [ -f "$DST/uhb" ]; then
  ok "已在 $DST/uhb"
else
  URL="$(pacman -Sp udev-hid-bpf 2>/dev/null | tail -1)"
  case "$URL" in
    https://steamdeck-packages.steamos.cloud/*) ;;
    *) URL="" ;;
  esac
  if [ -z "$URL" ]; then
    bad "无法从 SteamOS 的软件源查到 udev-hid-bpf 的下载地址（需要联网）"
    echo "陀螺仪这一项会被跳过，其余补丁照常安装。联网后重新运行本脚本即可补上。"
  else
    T="$(mktemp -d)"
    echo "       下载 $URL"
    if curl -sfL -m 180 -o "$T/pkg.tar.zst" "$URL" && tar --zstd -xf "$T/pkg.tar.zst" -C "$T" usr/bin/udev-hid-bpf 2>/dev/null; then
      cp "$T/usr/bin/udev-hid-bpf" "$DST/uhb" && chmod 755 "$DST/uhb"
      SUM="$(sha256sum "$DST/uhb" | cut -d' ' -f1)"
      if [ "$SUM" = "$KNOWN_UHB" ]; then
        ok "已下载，和测试时用的是同一个文件"
      else
        ok "已下载（版本和测试时不同，sha256 $SUM）"
        note "来自 Valve 的官方软件源；如果陀螺仪装不上，请在 issue 里带上这一行"
      fi
    else
      bad "下载或解包失败，陀螺仪这一项会被跳过。联网后重新运行本脚本即可补上。"
    fi
    rm -rf "$T"
  fi
fi

echo
echo "== 安装补丁（需要输入 sudo 密码）"
sudo python3 "$DST/claw-fixes.py" install
RC=$?

cat <<'EOF'

== 接下来
  1. 如果这次新装了陀螺仪：完全关机（Steam 菜单 > 电源 > 关机），等十秒再开机。必须是冷启动，重启不行。
     开机后在 Steam 设置 > 控制器 里校准陀螺仪。
  2. 桌面上多了两个图标："Claw 补丁：检查" 和 "Claw 补丁：修复"。SteamOS 系统更新之后点一下"检查"。
  3. 各补丁的说明和撤销方法见仓库的 docs/04-fixes.md。
EOF
exit $RC
