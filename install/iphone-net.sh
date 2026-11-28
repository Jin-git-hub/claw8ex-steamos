#!/bin/bash
# Starts the iPhone pairing daemon (usbmuxd) on the freshly installed SteamOS 3.8.14,
# which ships the client tools but not the daemon. Nothing is installed into the
# system: the package is unpacked under /home/deck/usbmuxd-tmp and run from there.
# Put this file and usbmuxd.pkg.tar.zst (see docs/01-usb.md) into the installer stick's "efi" partition, then on
# the handheld:  sudo mount /dev/sda2 /mnt && sudo bash /mnt/iphone-net.sh && sudo umount /mnt
# The daemon is gone after a reboot: pair, get online and update in the same boot.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DST=/home/deck/usbmuxd-tmp
mkdir -p "$DST"
tar -xf "$SRC/usbmuxd.pkg.tar.zst" -C "$DST"
chmod +x "$DST/usr/bin/usbmuxd"
pkill -x usbmuxd 2>/dev/null || true
"$DST/usr/bin/usbmuxd"
sleep 1
if pgrep -x usbmuxd >/dev/null; then echo "OK: usbmuxd is running"; else echo "FAILED: usbmuxd did not start"; exit 1; fi
