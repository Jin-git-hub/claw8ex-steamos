#!/usr/bin/env python3
"""hint.py - show a short text strip on top of the game picture (SteamOS Game Mode, gamescope).

  hint.py "text"            show the text at the top edge of the screen; it goes away by itself
  hint.py --secs 30 "text"  stay for 30 seconds (default: by length, 8 to 45 s)
  hint.py --size 14 "text"  font size in points (default 18)
  hint.py --bottom "text"   at the bottom edge instead of the top
  hint.py --clear           remove the strip that is showing

A new call replaces the strip that is showing. Nothing stays running afterwards.

How it gets on screen (read from gamescope 3.17's steamcompmgr.cpp):
  - gamescope draws an extra window only if it carries Steam's overlay mark (STEAM_OVERLAY on the top-level window);
  - a marked window narrower than the screen is the "notification" layer: drawn over the game, never given input;
    one as wide as the screen would be the interactive Steam overlay and take the controller away, so this one is
    2 px narrower;
  - the notification layer is scaled to fit the screen and centred, so a small window ends up enlarged in the
    middle of the picture. A window of (almost) the full screen size is drawn 1:1; it is transparent except for
    the strip, which needs a toolkit with per-pixel alpha (GTK 4; tkinter cannot do that).
Run as the desktop user.
"""
import os
import signal
import subprocess
import sys

PIDFILE = "/tmp/claw-hint.pid"


def clear():
    try:
        pid = int(open(PIDFILE).read().strip())
        if "hint.py" in open("/proc/%d/cmdline" % pid).read():
            os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError):
        pass
    try:
        os.remove(PIDFILE)
    except OSError:
        pass


def show(text, secs, size, bottom):
    os.environ.setdefault("DISPLAY", ":0")
    os.environ["GDK_BACKEND"] = "x11"
    import warnings
    warnings.simplefilter("ignore")
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, GLib, Gtk

    Gtk.init()
    disp = Gdk.Display.get_default()
    mon = disp.get_monitors().get_item(0).get_geometry()
    sw, sh = mon.width, mon.height
    css = Gtk.CssProvider()
    css.load_from_data(("""
        window.clawhint { background: transparent; }
        .strip { background-color: rgba(12, 16, 20, 0.90); color: #f4f4f4; padding: 3px 14px;
                 border-radius: %s; font-family: "Noto Sans CJK SC", sans-serif; font-size: %dpt; }
    """ % ("6px 6px 0 0" if bottom else "0 0 6px 6px", size)).encode())
    Gtk.StyleContext.add_provider_for_display(disp, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    title = "claw-hint-%d" % os.getpid()
    win = Gtk.Window(title=title)
    win.add_css_class("clawhint")
    win.set_decorated(False)
    win.set_default_size(sw - 2, sh)
    lab = Gtk.Label(label=text)
    lab.set_wrap(True)
    lab.set_xalign(0)
    lab.set_max_width_chars(int((sw - 240) / (size * 1.38)))        # a CJK glyph is about 1.38 x the point size wide here
    strip = Gtk.Box()
    strip.add_css_class("strip")
    strip.append(lab)
    strip.set_halign(Gtk.Align.CENTER)
    strip.set_valign(Gtk.Align.END if bottom else Gtk.Align.START)
    strip.set_vexpand(True)
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    outer.append(strip)
    win.set_child(outer)
    # The mark has to be there before the window is mapped: gamescope stretches an unmarked window to the full screen
    # width when it appears, and a full-width marked window counts as the interactive Steam overlay.
    gi.require_version("GdkX11", "4.0")
    from gi.repository import GdkX11
    win.realize()
    xid = GdkX11.X11Surface.get_xid(win.get_surface())
    subprocess.run(["xprop", "-id", str(xid), "-f", "STEAM_OVERLAY", "32c", "-set", "STEAM_OVERLAY", "1"], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    win.present()
    loop = GLib.MainLoop()

    def geometry():
        out = subprocess.run(["xwininfo", "-id", str(xid)], capture_output=True, text=True).stdout
        m = [int(x) for x in __import__("re").findall(r"(?:Width|Height): (\d+)", out)]
        return tuple(m[:2]) if len(m) >= 2 else (0, 0)

    def mark():
        try:                                           # clicks and touches fall through to whatever is underneath
            import cairo
            win.get_surface().set_input_region(cairo.Region())
        except Exception:                              # noqa: BLE001 - gamescope never routes input to this layer anyway
            pass
        return False

    def guard():
        """Never stay on screen as a full-width window: that one would take the controller away from the game."""
        w, _h = geometry()
        if w >= sw:
            try:
                import ctypes
                x11 = ctypes.CDLL("libX11.so.6")
                x11.XOpenDisplay.restype = ctypes.c_void_p
                d = x11.XOpenDisplay(None)
                x11.XResizeWindow(ctypes.c_void_p(d), ctypes.c_ulong(xid), sw - 2, sh)
                x11.XFlush(ctypes.c_void_p(d))
            except Exception:                          # noqa: BLE001
                pass
            GLib.timeout_add(300, lambda: (loop.quit() if geometry()[0] >= sw else None, False)[1])
        return False

    GLib.timeout_add(120, mark)
    GLib.timeout_add(250, guard)
    GLib.timeout_add(int(secs * 1000), lambda: (loop.quit(), False)[1])
    signal.signal(signal.SIGTERM, lambda *_: loop.quit())
    GLib.timeout_add(250, lambda: True)                # lets the signal handler run
    loop.run()


def main():
    args = sys.argv[1:]
    secs = size = None
    bottom = False
    text = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--clear":
            clear(); return
        if a == "--secs":
            secs = float(args[i + 1]); i += 1
        elif a == "--size":
            size = int(args[i + 1]); i += 1
        elif a == "--bottom":
            bottom = True
        else:
            text.append(a)
        i += 1
    text = " ".join(text).strip()
    if not text:
        print(__doc__); return
    size = size or 18
    secs = secs or min(45.0, max(8.0, len(text) / 5.0))
    clear()
    if os.fork():                                      # return to the caller at once; the strip lives in the child
        return
    os.setsid()
    devnull = os.open(os.devnull, os.O_RDWR)        # let go of the caller's terminal (an ssh call returns at once)
    for fd in (0, 1, 2):
        os.dup2(devnull, fd)
    with open(PIDFILE, "w") as f:
        f.write(str(os.getpid()))
    try:
        show(text, secs, size, bottom)
    finally:
        try:
            if open(PIDFILE).read().strip() == str(os.getpid()):
                os.remove(PIDFILE)
        except OSError:
            pass


if __name__ == "__main__":
    main()
