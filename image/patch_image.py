#!/usr/bin/env python3
"""patch_image.py - make Valve's SteamOS recovery image boot to a text login on the MSI Claw 8 EX AI+.

The recovery image (steamdeck-oobe-repair-20260707.10-3.8.14) ships kernel 6.16, which has no working graphics
driver for the Claw 8 EX AI+ (Panther Lake / Arc B390). With four extra kernel parameters it boots to a text console
instead, from which SteamOS can be installed:

    nomodeset 3 pci=noaer modprobe.blacklist=rtsx_pci

This script puts them into the boot menu file (grub.cfg) inside the image, without mounting anything, so it works the
same on Windows, macOS and Linux. It changes the file in place and keeps its length: on each of the three boot lines
two AMD-only parameters, which do nothing on this Intel machine, are replaced by the four parameters above:

    amd_iommu=off amdgpu.lockup_timeout=5000,10000,10000,5000

Usage:
    python3 patch_image.py IMAGE.img            patch (safe to run twice)
    python3 patch_image.py IMAGE.img --check    only report
    python3 patch_image.py IMAGE.img --undo     put the original parameters back

IMAGE.img is the unpacked image (unpack the .bz2 first), or a USB stick's raw device that already holds the image.
Nothing is written unless every boot line found looks exactly as expected.
"""
import sys

MARK = b"steamenv_boot\tlinux /boot/vmlinuz-linux-neptune"
OLD = b"amd_iommu=off amdgpu.lockup_timeout=5000,10000,10000,5000"
NEW = b"nomodeset 3 pci=noaer modprobe.blacklist=rtsx_pci".ljust(len(OLD))
CHUNK = 64 * 1024 * 1024
LINE_MAX = 2048


def find_lines(f):
    """Offsets and bytes of every boot line in the image."""
    found = []
    pos = 0
    tail = b""
    while True:
        f.seek(pos)
        buf = f.read(CHUNK)
        if not buf:
            break
        data = tail + buf
        base = pos - len(tail)
        i = data.find(MARK)
        while i != -1:
            off = base + i
            if not found or found[-1][0] != off:
                f.seek(off)
                line = f.read(LINE_MAX)
                end = line.find(b"\n")
                found.append((off, line if end == -1 else line[:end]))
            i = data.find(MARK, i + 1)
        tail = data[-(len(MARK) - 1):]
        pos += len(buf)
        if len(buf) < CHUNK:
            break
    return found


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(__doc__)
    path = args[0]
    check, undo = "--check" in sys.argv, "--undo" in sys.argv
    src, dst = (NEW, OLD) if undo else (OLD, NEW)
    try:
        f = open(path, "rb" if check else "r+b")
    except OSError as e:
        sys.exit("cannot open %s: %s" % (path, e))
    with f:
        print("scanning %s (this reads the whole image, about a minute) ..." % path)
        lines = find_lines(f)
        if not lines:
            sys.exit("no SteamOS boot line found: is this the unpacked recovery image?")
        todo, done, bad = [], 0, []
        for off, line in lines:
            if line.count(dst) == 1 and src not in line:
                done += 1
            elif line.count(src) == 1 and dst not in line:
                todo.append((off + line.index(src), off))
            else:
                bad.append(off)
        print("boot lines found: %d | already %s: %d | to change: %d" % (
            len(lines), "original" if undo else "patched", done, len(todo)))
        if bad:
            sys.exit("%d boot line(s) do not look as expected (offsets %s). Nothing was changed.\n"
                     "This script was written for steamdeck-oobe-repair-20260707.10-3.8.14; for another image edit\n"
                     "EFI/steamos/grub.cfg by hand as the guide describes." % (len(bad), ", ".join(map(str, bad[:5]))))
        if check:
            print("state: " + ("patched" if not todo and not undo else "not patched" if not undo else "check with --undo given: nothing written"))
            return
        if not todo:
            print("nothing to do.")
            return
        for at, _line in todo:
            f.seek(at)
            f.write(dst)
        f.flush()
        # read back
        again = find_lines(f)
        ok = all(line.count(dst) == 1 and src not in line for _o, line in again)
        if not ok or len(again) != len(lines):
            sys.exit("read-back check failed; the image may be damaged, unpack it again.")
        print("done: %d line(s) changed, read back and verified." % len(todo))
        print("kernel parameters now: ..." + again[0][1].decode("ascii", "replace")[-250:])


if __name__ == "__main__":
    main()
