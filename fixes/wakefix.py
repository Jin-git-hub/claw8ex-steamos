#!/usr/bin/env python3
"""claw-wakefix: shorten the slow phase after a long sleep (MSI Claw 8 EX AI+, SteamOS).

What was measured (2026-11-26 .. 28, five wake-ups after sleeps of several hours): for 15 to 90 seconds after
waking, every core runs at its minimum (400 MHz) although only a few watts are drawn and the chip is cool. During
that time the processor reports "package power limitation" (MSR 0x1B1 bit 10, MSR 0x64F bit 10 = PL1); the bits go
away the moment the speed comes back. The configured limits do not change and differed each time (17, 25, 40 W).
Short sleeps never show it.

This service notices each wake-up (the gap between the boot clock and the monotonic clock grows by the time slept),
checks for that state and, if it is there, tries four ways to end it, mildest first, each for about 2.5 s:
  rewrite   write the current power limits back unchanged
  window    shorten the averaging window of the long-term limit to 1 s, then put the 56 s back
  raise     raise the limits to 45 / 55 W, then put the old ones back
  toggle    switch the limit off and on again
It stops at the first one that works and writes what happened to LOG, so that after a few long sleeps the log shows
which step helps (or that none does). Every value it changes is put back; a value somebody else (ClawDeck) changed in
the meantime is left alone. Without the throttled state it changes nothing. Run as root.
  wakefix.py              the service
  wakefix.py --check      print the current state once
  wakefix.py --selftest   run each step now (not throttled) and verify that every value is put back
"""
import glob
import os
import struct
import sys
import time

LOG = "/etc/claw-fixes/wakefix.log"
DOMAINS = ("/sys/class/powercap/intel-rapl-mmio:0", "/sys/class/powercap/intel-rapl:0")
MIN_MHZ_MARGIN = 50          # "at minimum" = within 50 MHz of the lowest frequency
STEP_SECONDS = 2.4
RAISE = (45_000_000, 55_000_000)
SHORT_WINDOW_US = 1_000_000


def now_s():
    return time.clock_gettime(time.CLOCK_MONOTONIC)


def slept_total():
    """Seconds this boot has spent suspended."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


def log(text):
    line = "%s %s" % (time.strftime("%m-%d %H:%M:%S"), text)
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass
    print(line, flush=True)


def trim_log(keep=600):
    try:
        lines = open(LOG).read().splitlines()
        if len(lines) > keep * 2:
            with open(LOG + ".tmp", "w") as f:
                f.write("\n".join(lines[-keep:]) + "\n")
            os.replace(LOG + ".tmp", LOG)
    except OSError:
        pass


def rd(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def wr(path, value):
    try:
        with open(path, "w") as f:
            f.write(str(value))
        return True
    except OSError:
        return False


def msr(reg):
    try:
        fd = os.open("/dev/cpu/0/msr", os.O_RDONLY)
        try:
            return struct.unpack("<Q", os.pread(fd, 8, reg))[0]
        finally:
            os.close(fd)
    except OSError:
        return None


MIN_MHZ = int(rd("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_min_freq") or 400000) // 1000


def state():
    """One measurement: a fixed piece of work, then what the cores ran at and what the processor says limits it."""
    t0 = time.perf_counter()
    s = 0
    for i in range(250000):
        s += i * i
    bench = (time.perf_counter() - t0) * 1000
    freqs = []
    for f in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq"):
        v = rd(f)
        if v:
            freqs.append(int(v) // 1000)
    fmax = max(freqs) if freqs else 0
    pkg, reasons = msr(0x1B1), msr(0x64F)
    limited = None if pkg is None else bool(pkg >> 10 & 1)
    at_min = fmax <= MIN_MHZ + MIN_MHZ_MARGIN
    # without the registers (msr module missing) fall back to the timing: about 35-80 ms normally, about 250 ms throttled
    throttled = at_min and (limited if limited is not None else bench > 160)
    return {"throttled": throttled, "bench": bench, "fmax": fmax, "limited": limited,
            "reasons": None if reasons is None else reasons & 0xFFFF}


def describe(st):
    return "work %.0f ms, fastest core %d MHz, power-limit flag %s, reasons %s" % (
        st["bench"], st["fmax"], {True: "on", False: "off", None: "?"}[st["limited"]],
        "?" if st["reasons"] is None else "%04x" % st["reasons"])


def limits():
    return " | ".join("%s %s/%s W window %s s on=%s" % (
        os.path.basename(d).replace("intel-rapl", "rapl"),
        int(rd(d + "/constraint_0_power_limit_uw") or 0) // 1000000, int(rd(d + "/constraint_1_power_limit_uw") or 0) // 1000000,
        int(rd(d + "/constraint_0_time_window_us") or 0) // 1000000, rd(d + "/enabled")) for d in DOMAINS if os.path.isdir(d))


class Change:
    """Values written for one step, and how to put the old ones back without undoing somebody else's change."""

    def __init__(self):
        self.done = []          # (path, old, written as read back)

    def set(self, path, value):
        old = rd(path)
        if old is None or not wr(path, value):
            return
        self.done.append((path, old, rd(path)))

    def restore(self):
        left = []
        for path, old, mine in reversed(self.done):
            cur = rd(path)
            if cur == mine and cur != old:
                wr(path, old)
            elif cur != old:
                left.append("%s is now %s (changed by something else, left alone)" % (path.split("/")[-2] + "/" + path.split("/")[-1], cur))
        self.done = []
        return left


def step_rewrite(c):
    for d in DOMAINS:
        for k in ("constraint_0_power_limit_uw", "constraint_1_power_limit_uw"):
            v = rd(d + "/" + k)
            if v is not None:
                wr(d + "/" + k, v)


def step_window(c):
    for d in DOMAINS:
        c.set(d + "/constraint_0_time_window_us", SHORT_WINDOW_US)


def step_raise(c):
    for d in DOMAINS:
        for k, v in (("constraint_1_power_limit_uw", RAISE[1]), ("constraint_0_power_limit_uw", RAISE[0])):
            cur = rd(d + "/" + k)
            if cur is not None and int(cur) < v:
                c.set(d + "/" + k, v)


def step_toggle(c):
    for d in DOMAINS:
        if rd(d + "/enabled") == "1":
            c.set(d + "/enabled", 0)


STEPS = (("rewrite", step_rewrite), ("window", step_window), ("raise", step_raise), ("toggle", step_toggle))


def watch(seconds, slept_at_start):
    """Poll until the throttled state has been gone for two measurements in a row. Returns (cleared, last state)."""
    end = now_s() + seconds
    clear = 0
    st = state()
    while True:
        clear = 0 if st["throttled"] else clear + 1
        if clear >= 2:
            return True, st
        if now_s() >= end or slept_total() - slept_at_start > 2:
            return False, st
        time.sleep(0.3)
        st = state()


def handle_wake(slept_for):
    t_wake = now_s()
    base = slept_total()
    first = None
    for delay in (0.0, 0.6, 0.9):                        # the state is there from the first second when it happens
        time.sleep(delay)
        st = state()
        first = first or st
        if st["throttled"]:
            break
    if not st["throttled"]:
        log("woke after %s: not throttled (%s)" % (fmt(slept_for), describe(first)))
        return
    log("woke after %s: THROTTLED (%s) | %s" % (fmt(slept_for), describe(st), limits()))
    for name, fn in STEPS:
        c = Change()
        try:
            fn(c)
            cleared, st = watch(STEP_SECONDS, base)
        finally:
            left = c.restore()
        for msg in left:
            log("   note: " + msg)
        if cleared:
            log("   step '%s': back to normal %.1f s after waking (%s)" % (name, now_s() - t_wake, describe(st)))
            stays, st = True, st
            end = now_s() + 12                            # does it come back once the old values are in place again?
            while now_s() < end and slept_total() - base < 2:
                time.sleep(1.0)
                st = state()
                if st["throttled"]:
                    stays = False
                    break
            if stays:
                log("   stayed normal for the next 12 s with the original limits back: %s" % limits())
                return
            log("   throttled again %.1f s after waking, once the old values were back (%s); trying the next step" % (now_s() - t_wake, describe(st)))
        else:
            log("   step '%s': no change after %.1f s (%s)" % (name, STEP_SECONDS, describe(st)))
        if slept_total() - base > 2:
            log("   the machine went back to sleep; stopping here")
            return
    cleared, st = watch(240, base)
    log("   no step helped; %s %.0f s after waking (%s)" % ("it ended by itself" if cleared else "still throttled", now_s() - t_wake, describe(st)))


def fmt(seconds):
    return "%.0f min" % (seconds / 60) if seconds < 5400 else "%.1f h" % (seconds / 3600)


def selftest():
    before = limits()
    print("state:", describe(state()))
    print("before:", before)
    ok = True
    for name, fn in STEPS:
        c = Change()
        fn(c)
        during = limits()
        time.sleep(1.0)
        left = c.restore()
        after = limits()
        print("step %-8s during: %s" % (name, during))
        print("              after:  %s %s" % (after, "(restored)" if after == before else "<-- NOT RESTORED"), *left)
        ok = ok and after == before
    print("selftest:", "OK - every value was put back" if ok else "FAILED")
    return 0 if ok else 1


def main():
    os.system("modprobe msr 2>/dev/null")
    if "--check" in sys.argv:
        print(describe(state()), "|", "throttled" if state()["throttled"] else "not throttled", "|", limits())
        return
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    log("service started (lowest frequency %d MHz, registers %s)" % (MIN_MHZ, "readable" if msr(0x1B1) is not None else "NOT readable: timing only"))
    last = slept_total()
    while True:
        time.sleep(0.5)
        cur = slept_total()
        if cur - last > 2:
            try:
                handle_wake(cur - last)
            except Exception as e:                       # noqa: BLE001 - never die with changed values; Change.restore ran in finally
                log("   error: %r" % (e,))
            trim_log()
            cur = slept_total()
        last = cur


if __name__ == "__main__":
    main()
