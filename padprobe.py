#!/usr/bin/env python3
"""padprobe — read-only: find the game controller's evdev node and print its real buttons/axes (no extra packages).
  padprobe.py            capabilities (buttons, axes with min/max/flat, force feedback)
  padprobe.py --live N   also print events for N seconds so you can press buttons and see which code each one sends
"""
import fcntl, os, struct, sys, time, select, re

EV_KEY, EV_ABS, EV_FF = 1, 3, 0x15
KEYS = {304: "BTN_SOUTH(A/Cross)", 305: "BTN_EAST(B/Circle)", 307: "BTN_NORTH(Triangle, Xbox Y position)", 308: "BTN_WEST(Square, Xbox X position)",
        310: "BTN_TL(L1)", 311: "BTN_TR(R1)", 312: "BTN_TL2", 313: "BTN_TR2", 314: "BTN_SELECT(Share)", 315: "BTN_START(Options)",
        316: "BTN_MODE(PS)", 317: "BTN_THUMBL(L3)", 318: "BTN_THUMBR(R3)"}
ABS = {0: "ABS_X(Lstick X)", 1: "ABS_Y(Lstick Y)", 2: "ABS_Z(L2 or Rstick X)", 3: "ABS_RX(Rstick X)", 4: "ABS_RY(Rstick Y)",
       5: "ABS_RZ(R2 or Rstick Y)", 16: "ABS_HAT0X(dpad X)", 17: "ABS_HAT0Y(dpad Y)"}

def IOC(d, t, nr, size): return (d << 30) | (size << 16) | (ord(t) << 8) | nr
def EVIOCGBIT(ev, ln): return IOC(2, 'E', 0x20 + ev, ln)
def EVIOCGABS(a): return IOC(2, 'E', 0x40 + a, 24)
def EVIOCGNAME(ln): return IOC(2, 'E', 0x06, ln)

def find_pad():
    try:
        with open("/proc/bus/input/devices", "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
    except OSError:
        return None, None, ""
    for blk in txt.split("\n\n"):
        m = re.search(r'Name="([^"]+)"', blk); h = re.search(r"Handlers=(.*)", blk)
        if m and h and re.search(r"\bjs\d+\b", h.group(1)):
            ev = re.search(r"\b(event\d+)\b", h.group(1))
            if ev: return m.group(1), "/dev/input/" + ev.group(1), blk
    return None, None, ""

def bits(fd, ev, n=96):
    buf = bytearray(n); fcntl.ioctl(fd, EVIOCGBIT(ev, n), buf)
    return [i for i in range(n * 8) if buf[i // 8] >> (i % 8) & 1]

def main():
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        print((__doc__ or "").strip())
        sys.exit(0)
    live_secs = None
    if "--live" in sys.argv:
        idx = sys.argv.index("--live")
        if idx + 1 >= len(sys.argv):
            sys.exit("error: --live requires a duration in seconds")
        try:
            live_secs = float(sys.argv[idx + 1])
        except ValueError:
            sys.exit("error: --live duration must be a number")
        if live_secs <= 0:
            sys.exit("error: --live duration must be positive")
    name, path, blk = find_pad()
    if not path: sys.exit("no gamepad (an input node with a js handler) found. Is the controller connected?")
    vid = re.search(r"Vendor=(\w+) Product=(\w+)", blk)
    print(f"{name}  {path}  usb-id {vid.group(1)}:{vid.group(2)}" if vid else f"{name} {path}")
    try: fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except PermissionError: sys.exit(f"no permission to read {path}")
    try:
        print("\nbuttons:");  [print(f"  {c:>3}  {KEYS.get(c, '?')}") for c in bits(fd, EV_KEY) if c >= 0x100]
        print("\naxes (min..max, flat):")
        for a in bits(fd, EV_ABS, 8):
            b = bytearray(24); fcntl.ioctl(fd, EVIOCGABS(a), b); v, mn, mx, fz, fl, res = struct.unpack("6i", b)
            print(f"  {a:>3}  {ABS.get(a, '?'):<26} {mn}..{mx}  flat {fl}")
        ff = bits(fd, EV_FF, 8)
        print("\nforce feedback:", "yes (codes %s)" % ff if ff else "not advertised")
        if live_secs is not None:
            end = time.time() + live_secs
            print(f"\nlive for {live_secs:.0f}s: press buttons, move sticks/triggers (axis noise below ±N is filtered)"); last = {}
            while time.time() < end:
                r, _, _ = select.select([fd], [], [], 0.2)
                if not r: continue
                for i in range(0, len(d := os.read(fd, 24 * 64)), 24):
                    _, _, t, c, v = struct.unpack("llHHi", d[i:i + 24])
                    if t == EV_KEY: print(f"  {KEYS.get(c, c)} {'down' if v else 'up'}")
                    elif t == EV_ABS and abs(v - last.get(c, v - 99)) > 8: print(f"  {ABS.get(c, c)} = {v}"); last[c] = v
    finally:
        os.close(fd)

if __name__ == "__main__": main()
