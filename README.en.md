# Official SteamOS on the MSI Claw 8 EX AI+: steps, scripts and fixes

A record of installing Valve's SteamOS on an **MSI Claw 8 EX AI+ (CG3EM, board MS-1T91, Intel Panther Lake / Arc B390)**, plus a set of fixes for things that do not work out of the box afterwards. The full documentation is in Chinese: [README.md](README.md).

> - This is the record of **one install on one unit**. The device is not on Valve's supported list.
> - The install **erases the whole internal drive**, Windows and MSI's recovery partition included.
> - Every part says whether it was actually tested on that unit or not. Use at your own risk.

## What you get

On SteamOS 3.10.1 (Preview channel, kernel 7.3.1), November 2026:

| Works with | What |
|---|---|
| SteamOS itself | Game Mode, Desktop Mode, Wi-Fi, Bluetooth, audio, brightness, touch |
| [ClawDeck](https://github.com/IHulkSmashI/ClawDeck) | power limits, fan, charge limit, XeSS on XMX with frame generation, 30-120 Hz VRR, button map |
| this repository | gyro, volume keys, controller after suspend in Proton games, night mode tint, and a few more (below) |

## The fixes (`fixes/claw-fixes.py`)

| Item | Problem | Cause |
|---|---|---|
| `gyro` | no gyro | Needs MSI's ISH firmware. ClawDeck has the code but its installer uses Bazzite-only `rpm-ostree` steps; this calls ClawDeck's own code and skips those. |
| `sensorhub` | controller dead in Proton games after suspend (once the gyro is installed) | Wine's `winedevice.exe` opens the sensor hub's `hidraw` node and dies when it reconnects. A udev rule makes that node root-only. |
| `volkeys` | volume keys do nothing | `steamos-manager` does not know board MS-1T91, so InputPlumber gets no `keyboard` target. |
| `mcugyro` | gyro moves the camera in every game | The controller firmware's own gyro-to-right-stick mapping, saved from Windows. Clears bit 0 at profile address `0x0029`. |
| `debugport` | Steam's CEF debug port is open to the LAN on 8081 once Decky is installed | Masks `steam-web-debug-portforward.socket`. |
| `nighttint` | night mode tint differs between the Steam menu and everything else | gamescope tints only what it composites; forces compositing while night mode is on. |
| `wakefix` | slow for 15-90 s after a sleep of several hours | The CPU reports a package power limit (MSR 0x1B1 bit 10) and sits at 400 MHz while drawing a few watts. **Experimental**: tries four ways to clear it and logs which one works. |
| `pins` | ClawDeck beta.20 picks the `-debug` XeSS driver archive and ships OptiScaler 0.9.4 | Raises the pins in ClawDeck's `versions.json`, only if they are older. |
| `selfheal` | fixes lost after a system update | Boot-time self-check that re-applies whatever is missing. |

Details, verification status and how to undo each one: [docs/04-fixes.md](docs/04-fixes.md) (Chinese).

## Quick start

1. Prepare the USB stick: download Valve's recovery image `steamdeck-oobe-repair-20260707.10-3.8.14`, unpack it, run `python3 image/patch_image.py IMAGE.img`, write it to a stick. The script adds `nomodeset 3 pci=noaer modprobe.blacklist=rtsx_pci` to the boot entries so the installer reaches a text login. ([docs/01-usb.md](docs/01-usb.md))
2. Install from the text console with a USB keyboard, fix the boot entries of the installed system, get online over USB tethering, switch to the `preview` branch and update. ([docs/02-install.md](docs/02-install.md))
3. Install Decky Loader and ClawDeck (XeSS XMX driver + VRR fix, reboot), then in Desktop Mode:

```bash
git clone https://github.com/Jin-git-hub/claw8ex-steamos.git
cd claw8ex-steamos
bash fixes/setup.sh
```

The script refuses to run on anything but an MS-1T91 and stops without changing anything when a prerequisite is missing.

## What was and was not tested

| Part | Status |
|---|---|
| The four kernel parameters, text-console install, update to 3.10 | done once on the unit |
| `image/patch_image.py` | output checked at file level (3 boot lines changed in place, FAT intact, `--undo` restores the original image byte for byte); **not boot-tested**. The actual install used a hand-edited `grub.cfg`. |
| Writing the stick on Windows or Linux | not tested (macOS `dd` was used) |
| Getting online during install | iPhone USB tethering tested. Android tethering and USB Ethernet **not tested**; only checked that the installer's kernel package ships the drivers (`rndis_host`, `cdc_ether`, `cdc_ncm`, `r8152`, `ax88179_178a`) |
| Each fix | tested on the unit, see docs/04-fixes.md |
| `fixes/setup.sh` | run on the already set-up unit (every item recognised and skipped); the refusal without ClawDeck and the `udev-hid-bpf` download were exercised in a sandbox; **not run end to end on a fresh install** |
| Fixes surviving a SteamOS update | **not verified**; no update has arrived since the install |

## No binaries here

The repository contains scripts and documentation only. The SteamOS image comes from Valve, the sensor firmware is downloaded from MSI and checksum-verified by ClawDeck's code, and `udev-hid-bpf` is fetched from Valve's package mirror.

## Credits

[ClawDeck](https://github.com/IHulkSmashI/ClawDeck) (all gyro code used here is ClawDeck's), [xess-xmx-linux](https://github.com/HHHHanasak1/xess-xmx-linux), [onexplayer3-steamos-setup](https://github.com/HHHHanasak1/onexplayer3-steamos-setup) (the text-console install method), Kisenir (the Claw gyro HID-BPF method), [InputPlumber](https://github.com/ShadowBlip/InputPlumber), [OptiScaler](https://github.com/optiscaler/OptiScaler), [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader), [udev-hid-bpf](https://gitlab.freedesktop.org/libevdev/udev-hid-bpf), and Valve's SteamOS.

Not affiliated with MSI, Valve, Intel or any of the projects above.

## License

MIT, see [LICENSE](LICENSE).
