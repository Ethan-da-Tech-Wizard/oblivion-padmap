#!/usr/bin/env python3
"""padmap — map a DualShock-4-style gamepad to keyboard + mouse, for games with no gamepad support (Oblivion 2006, vanilla).

  padmap.py --selftest        prove the mapping logic with synthetic events (no pad, no root, no game)
  padmap.py --dry-run         read the real pad and PRINT what would be sent (needs the pad connected; no root, sends nothing)
  padmap.py                   real run: creates a virtual keyboard+mouse through /dev/uinput (needs write access, see README)
  padmap.py --config FILE     TOML overrides (default ~/.config/padmap/oblivion.toml if it exists)

Two modes, toggled with the PS button: PLAY (left stick = WASD, right stick = mouse look) and MENU (both sticks move the cursor).
L1 is a modifier layer for the d-pad quick keys. Standard library only. Idle CPU is ~0: it blocks until the pad sends something.
The default key names are common PC defaults and are UNVERIFIED against the game's own Controls screen: edit them in the TOML file.
"""
import fcntl, math, os, re, select, signal, struct, sys, time

EV_SYN, EV_KEY, EV_REL, EV_ABS = 0, 1, 2, 3
REL_X, REL_Y, REL_WHEEL = 0, 1, 8
ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, HAT0X, HAT0Y = 0, 1, 2, 3, 4, 5, 16, 17
PAD_BTN = {304: "SOUTH", 305: "EAST", 307: "NORTH", 308: "WEST", 310: "TL", 311: "TR",
           314: "SELECT", 315: "START", 316: "MODE", 317: "THUMBL", 318: "THUMBR"}
OUT = {"KEY_ESC": 1, "KEY_1": 2, "KEY_2": 3, "KEY_3": 4, "KEY_4": 5, "KEY_5": 6, "KEY_6": 7, "KEY_7": 8, "KEY_8": 9,
       "KEY_TAB": 15, "KEY_Q": 16, "KEY_W": 17, "KEY_E": 18, "KEY_R": 19, "KEY_T": 20, "KEY_ENTER": 28,
       "KEY_LEFTCTRL": 29, "KEY_A": 30, "KEY_S": 31, "KEY_D": 32, "KEY_F": 33, "KEY_LEFTSHIFT": 42, "KEY_Z": 44, "KEY_C": 46,
       "KEY_SPACE": 57, "KEY_CAPSLOCK": 58, "KEY_F5": 63, "KEY_F9": 67,
       "KEY_UP": 103, "KEY_LEFT": 105, "KEY_RIGHT": 106, "KEY_DOWN": 108,
       "BTN_LEFT": 272, "BTN_RIGHT": 273, "BTN_MIDDLE": 274}
NAME = {v: k for k, v in OUT.items()}

DEFAULT = {
    "deadzone": 0.16,        # radial, 0..1
    "move_on": 0.25, "move_off": 0.15,        # left stick -> WASD thresholds (hysteresis)
    "run_on": 0.60,  "run_off": 0.45,         # left stick -> auto-hold Run (KEY_LEFTSHIFT) when pushed past 60%
    "run_key": "KEY_LEFTSHIFT",
    "trigger_on": 0.35, "trigger_off": 0.20,  # L2/R2 analog -> button thresholds (hysteresis)
    "look_speed": 2800.0,    # mouse counts per second at full right-stick deflection (play mode)
    "look_curve": 1.35,      # >1 = finer control near the centre
    "cursor_speed": 1000.0,  # counts per second at full deflection (menu mode)
    "modifier": "TL", "mode_toggle": "MODE",
    "buttons": {
        "play": {"SOUTH": "KEY_SPACE", "NORTH": "KEY_E", "WEST": "KEY_F", "EAST": "KEY_C",
                 "THUMBL": "KEY_LEFTCTRL", "THUMBR": "KEY_R", "TR": "KEY_CAPSLOCK",
                 "START": "KEY_TAB", "SELECT": "KEY_ESC"},
        "play_mod": {"EAST": "KEY_Z"},        # L1 + Circle = Grab (Z)
        "menu": {"SOUTH": "BTN_LEFT", "EAST": "KEY_ESC", "WEST": "BTN_RIGHT", "NORTH": "KEY_ENTER",
                 "START": "KEY_TAB", "SELECT": "KEY_ESC"}},
    "triggers": {"play": {"R2": "BTN_LEFT", "L2": "BTN_RIGHT"}, "menu": {"R2": "BTN_LEFT", "L2": "BTN_RIGHT"}},
    "dpad": {"play": {"UP": "KEY_UP", "RIGHT": "KEY_RIGHT", "DOWN": "KEY_DOWN", "LEFT": "KEY_LEFT"},
             "play_mod": {"UP": "KEY_1", "RIGHT": "KEY_2", "DOWN": "KEY_3", "LEFT": "KEY_4"},
             "menu": {"UP": "KEY_UP", "RIGHT": "KEY_RIGHT", "DOWN": "KEY_DOWN", "LEFT": "KEY_LEFT"}},
    "move_keys": {"UP": "KEY_W", "LEFT": "KEY_A", "DOWN": "KEY_S", "RIGHT": "KEY_D"},
    # What the d-pad does in MENU mode: "keys" = arrow keys (default), "hop" = jump the pointer a fixed distance per press
    # (for mouse-only screens such as the main menu), "both" = arrow key and a pointer hop together.
    "menu_dpad_style": "keys", "hop_px": 220,
    "start_mode": "play",       # "menu" = start in menu mode (the game opens on a menu); the PS button still toggles
}


def merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def norm(v):                      # DS4 stick byte 0..255 -> -1..1
    return max(-1.0, min(1.0, (v - 127.5) / 127.5))


def radial(x, y, dz):             # radial deadzone with per-axis jitter filter + rescale so output reaches 1.0
    if abs(x) < 0.04: x = 0.0
    if abs(y) < 0.04: y = 0.0
    m = math.hypot(x, y)
    if m < dz:
        return 0.0, 0.0
    s = min(1.0, (m - dz) / (1 - dz)) / m
    return x * s, y * s


class Mapper:
    def __init__(self, cfg, sink):
        self.c, self.sink = cfg, sink
        self.mode, self.mod = ("menu" if cfg.get("start_mode") == "menu" else "play"), False
        self.down = {}                                   # source id -> output code (so release matches the press)
        self.lx = self.ly = self.rx = self.ry = 0.0
        self.raw = {ABS_X: 127.5, ABS_Y: 127.5}
        self.hat = {"x": 0, "y": 0}
        self.rem = [0.0, 0.0]                            # sub-pixel remainders

    # ---- output helpers -------------------------------------------------------
    def press(self, src, out):
        if src not in self.down and out in OUT:
            self.down[src] = OUT[out]
            self.sink.emit(EV_KEY, OUT[out], 1)

    def release(self, src):
        code = self.down.pop(src, None)
        if code is not None:
            self.sink.emit(EV_KEY, code, 0)

    def release_all(self):
        for src in list(self.down):
            self.release(src)
        self.lx = self.ly = self.rx = self.ry = 0.0
        self.hat = {"x": 0, "y": 0}
        self.sink.syn()

    @property
    def active(self):                                    # needs periodic ticks (stick held off-centre)
        return bool(self.rx or self.ry or (self.mode == "menu" and (self.lx or self.ly)))

    # ---- input ----------------------------------------------------------------
    def handle(self, t, c, v):
        if t == EV_KEY:
            name = PAD_BTN.get(c)
            if not name or v == 2:
                return
            if name == self.c["mode_toggle"]:
                if v == 1:
                    self.mode = "menu" if self.mode == "play" else "play"
                    self.release_all()
                return
            if name == self.c["modifier"]:
                self.mod = bool(v)
                return
            layer = ("play_mod" if self.mod and "play_mod" in self.c["buttons"] else self.mode) if self.mode == "play" else "menu"
            out = self.c["buttons"].get(layer, {}).get(name) or self.c["buttons"][self.mode].get(name)
            if out:
                self.press(("b", name), out) if v else self.release(("b", name))
        elif t == EV_ABS:
            if c in (ABS_X, ABS_Y):
                self.raw[c] = v
                self.lx, self.ly = radial(norm(self.raw[ABS_X]), norm(self.raw[ABS_Y]), self.c["deadzone"])
                if self.mode == "play":
                    self.update_move()
            elif c in (ABS_RX, ABS_RY):
                self.raw[c] = v
                self.rx, self.ry = radial(norm(self.raw.get(ABS_RX, 127.5)), norm(self.raw.get(ABS_RY, 127.5)), self.c["deadzone"])
            elif c in (ABS_Z, ABS_RZ):
                name = "L2" if c == ABS_Z else "R2"
                val, src = v / 255.0, ("t", name)
                out = self.c["triggers"][self.mode].get(name)
                if out and val > self.c["trigger_on"]:
                    self.press(src, out)
                elif val < self.c["trigger_off"]:
                    self.release(src)
            elif c in (HAT0X, HAT0Y):
                axis = "x" if c == HAT0X else "y"
                for d in (("LEFT", "RIGHT") if axis == "x" else ("UP", "DOWN")):
                    self.release(("d", d))
                self.hat[axis] = v
                d = {("x", -1): "LEFT", ("x", 1): "RIGHT", ("y", -1): "UP", ("y", 1): "DOWN"}.get((axis, v))
                if d:
                    layer = "menu" if self.mode == "menu" else ("play_mod" if self.mod else "play")
                    style = self.c.get("menu_dpad_style", "keys") if layer == "menu" else "keys"
                    if style in ("keys", "both"):
                        self.press(("d", d), self.c["dpad"][layer][d])
                    if style in ("hop", "both"):
                        step = int(self.c.get("hop_px", 220))
                        dx, dy = {"LEFT": (-step, 0), "RIGHT": (step, 0), "UP": (0, -step), "DOWN": (0, step)}[d]
                        if dx: self.sink.emit(EV_REL, REL_X, dx)
                        if dy: self.sink.emit(EV_REL, REL_Y, dy)

    def update_move(self):
        on, off = self.c["move_on"], self.c["move_off"]
        want = {"UP": -self.ly, "DOWN": self.ly, "LEFT": -self.lx, "RIGHT": self.lx}
        for d, val in want.items():
            src = ("m", d)
            if val > on:
                self.press(src, self.c["move_keys"][d])
            elif val < off:
                self.release(src)
        run_key = self.c.get("run_key")
        if run_key:
            mag = math.hypot(self.lx, self.ly)
            if mag > self.c.get("run_on", 0.60):
                self.press(("m", "RUN"), run_key)
            elif mag < self.c.get("run_off", 0.45):
                self.release(("m", "RUN"))

    def tick(self, dt):                                  # continuous mouse motion from the sticks
        dt = min(dt, 0.05)                               # never let a long gap (e.g. idle) turn into a camera jump
        if self.mode == "play":
            gx, gy, speed = self.rx, self.ry, self.c["look_speed"]
            gx, gy = [math.copysign(abs(g) ** self.c["look_curve"], g) for g in (gx, gy)]
        else:
            gx, gy, speed = self.lx + self.rx, self.ly + self.ry, self.c["cursor_speed"]
        for i, g in enumerate((gx, gy)):
            self.rem[i] += g * speed * dt
            n = int(self.rem[i])
            self.rem[i] -= n
            if n:
                self.sink.emit(EV_REL, (REL_X, REL_Y)[i], n)
        self.sink.syn()


# ---- sinks ----------------------------------------------------------------------------
class ListSink:                                          # for the self-test
    def __init__(self): self.ev = []
    def emit(self, t, c, v): self.ev.append((t, c, v))
    def syn(self): pass
    def close(self): pass


class PrintSink(ListSink):                               # --dry-run
    def emit(self, t, c, v):
        label = NAME.get(c, c) if t == EV_KEY else ("REL_X" if c == REL_X else "REL_Y")
        print(f"  {label} {v}" if t == EV_REL else f"  {label} {'down' if v else 'up'}", flush=True)


class UinputSink:                                        # real virtual keyboard+mouse
    UI_DEV_CREATE, UI_DEV_DESTROY = 0x5501, 0x5502
    UI_DEV_SETUP = 0x405C5503
    UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_RELBIT = 0x40045564, 0x40045565, 0x40045566

    def __init__(self, name="padmap virtual keyboard+mouse"):
        self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        try:
            for ev in (EV_KEY, EV_REL, EV_SYN):
                fcntl.ioctl(self.fd, self.UI_SET_EVBIT, ev)
            for code in OUT.values():
                fcntl.ioctl(self.fd, self.UI_SET_KEYBIT, code)
            for rel in (REL_X, REL_Y, REL_WHEEL):
                fcntl.ioctl(self.fd, self.UI_SET_RELBIT, rel)
            setup = struct.pack("HHHH80sI", 0x03, 0x1209, 0x0001, 1, name.encode(), 0)   # BUS_USB, test vendor id
            fcntl.ioctl(self.fd, self.UI_DEV_SETUP, setup)
            fcntl.ioctl(self.fd, self.UI_DEV_CREATE)
        except OSError:
            os.close(self.fd)
            raise
        time.sleep(0.2)                                  # let userspace notice the new device

    def _w(self, t, c, v): os.write(self.fd, struct.pack("llHHi", 0, 0, t, c, v))
    def emit(self, t, c, v): self._w(t, c, v)
    def syn(self): self._w(EV_SYN, 0, 0)
    def close(self):
        try: fcntl.ioctl(self.fd, self.UI_DEV_DESTROY)
        finally: os.close(self.fd)


# ---- device discovery + main loop ---------------------------------------------------------
def find_pad():
    try:
        with open("/proc/bus/input/devices", "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
    except OSError:
        return None
    for blk in txt.split("\n\n"):
        n, h = re.search(r'Name="([^"]+)"', blk), re.search(r"Handlers=(.*)", blk)
        if n and h and re.search(r"\bjs\d+\b", h.group(1)):
            ev = re.search(r"\b(event\d+)\b", h.group(1))
            if ev:
                return "/dev/input/" + ev.group(1)
    return None


def mtimes(cfg_path):
    return (os.path.getmtime( os.path.realpath(__file__)),
            os.path.getmtime(cfg_path) if cfg_path and os.path.exists(cfg_path) else 0)


def run(sink, cfg, cfg_path=None):
    m = Mapper(cfg, sink)
    start_mt = mtimes(cfg_path)

    def bye(*_): raise SystemExit(0)
    signal.signal(signal.SIGTERM, bye)
    EVIOCGRAB = 0x40044590
    try:
        while True:
            if cfg_path is not None and mtimes(cfg_path) != start_mt:
                print("config/code changed: exiting for auto-restart", flush=True); break
            path = find_pad()
            if not path:
                time.sleep(2)                            # pad asleep/disconnected: cheap wait
                continue
            fd = None
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                fcntl.ioctl(fd, EVIOCGRAB, 1)            # keep the desktop from also reacting to the pad
            except OSError as e:
                if fd is not None:
                    os.close(fd)
                print(f"cannot open {path}: {e}", file=sys.stderr); time.sleep(2); continue
            print(f"pad connected: {path}", flush=True)
            last, was_active, last_mt_check = time.monotonic(), False, time.monotonic()
            try:
                while True:
                    r, _, _ = select.select([fd], [], [], 0.008 if m.active else 2.0)
                    if r:
                        data = os.read(fd, 24 * 64)
                        for i in range(0, len(data) - 23, 24):
                            _, _, t, c, v = struct.unpack("llHHi", data[i:i + 24])
                            m.handle(t, c, v)
                        sink.syn()
                    now = time.monotonic()
                    if m.active:
                        m.tick(min(now - last, 0.05) if was_active else 0.008)
                    if cfg_path is not None and now - last_mt_check >= 2.0:
                        last_mt_check = now
                        if mtimes(cfg_path) != start_mt:
                            print("config/code changed: exiting for auto-restart", flush=True); raise SystemExit(0)
                    was_active, last = m.active, now
            except OSError:
                print("pad disconnected", flush=True)  # ENODEV when the pad sleeps
            finally:
                m.release_all()
                os.close(fd)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        m.release_all()
        sink.close()


# ---- self-test ----------------------------------------------------------------------------
def selftest():
    fails = []
    def check(label, cond):
        print(("  ok   " if cond else "  FAIL ") + label); cond or fails.append(label)
    def fresh(): s = ListSink(); return Mapper(DEFAULT, s), s
    keys = lambda s: [(NAME[c], v) for t, c, v in s.ev if t == EV_KEY]

    m, s = fresh(); m.handle(EV_KEY, 304, 1); m.handle(EV_KEY, 304, 0)
    check("Cross -> Space (Activate) down then up", keys(s) == [("KEY_SPACE", 1), ("KEY_SPACE", 0)])

    m, s = fresh()
    for v in (0, 100, 200, 120, 60, 10, 0): m.handle(EV_ABS, ABS_RZ, v)
    check("R2 analog crossing threshold -> left click once, released once (hysteresis)", keys(s) == [("BTN_LEFT", 1), ("BTN_LEFT", 0)])

    m, s = fresh(); m.handle(EV_ABS, ABS_Y, 0); m.handle(EV_ABS, ABS_Y, 128)
    check("left stick full up -> W + Shift (Run) down, centre -> both up",
          keys(s) == [("KEY_W", 1), ("KEY_LEFTSHIFT", 1), ("KEY_W", 0), ("KEY_LEFTSHIFT", 0)])

    m, s = fresh(); m.handle(EV_ABS, ABS_Y, 75); m.handle(EV_ABS, ABS_Y, 128)
    check("left stick gentle tilt (~41%) -> W (walk) only, no Shift",
          keys(s) == [("KEY_W", 1), ("KEY_W", 0)])

    m, s = fresh(); m.handle(EV_ABS, ABS_X, 145); m.handle(EV_ABS, ABS_Y, 120)
    check("small stick noise inside the deadzone -> nothing", keys(s) == [])

    m, s = fresh(); m.handle(EV_ABS, ABS_X, 255); m.handle(EV_ABS, ABS_Y, 0)
    check("stick pushed up-right -> W, D and Shift together", sorted(k for k, v in keys(s)) == ["KEY_D", "KEY_LEFTSHIFT", "KEY_W"])

    m, s = fresh(); m.handle(EV_ABS, HAT0Y, -1); m.handle(EV_ABS, HAT0Y, 0)
    m.handle(EV_KEY, 310, 1); m.handle(EV_ABS, HAT0Y, -1); m.handle(EV_ABS, HAT0Y, 0); m.handle(EV_KEY, 310, 0)
    check("d-pad up -> Arrow Up (menu nav works in play mode); with L1 held -> 1 (quick key)",
          keys(s) == [("KEY_UP", 1), ("KEY_UP", 0), ("KEY_1", 1), ("KEY_1", 0)])

    c2 = merge(DEFAULT, {"menu_dpad_style": "hop", "hop_px": 200}); s = ListSink(); m = Mapper(c2, s); m.handle(EV_KEY, 316, 1)
    m.handle(EV_ABS, HAT0X, 1); m.handle(EV_ABS, HAT0X, 0)
    check("hop style: d-pad right -> pointer moves +200, no arrow key", (EV_REL, REL_X, 200) in s.ev and keys(s) == [])
    c3 = merge(DEFAULT, {"menu_dpad_style": "both"}); s = ListSink(); m = Mapper(c3, s); m.handle(EV_KEY, 316, 1)
    m.handle(EV_ABS, HAT0Y, -1); m.handle(EV_ABS, HAT0Y, 0)
    check("both style: d-pad up -> arrow up and pointer hop", ("KEY_UP", 1) in keys(s) and any(t == EV_REL and c == REL_Y and v < 0 for t, c, v in s.ev))
    m, s = fresh(); m.handle(EV_KEY, 316, 1); m.handle(EV_ABS, HAT0X, 1)
    check("default style stays keys (no pointer motion from the d-pad)", ("KEY_RIGHT", 1) in keys(s) and not any(t == EV_REL for t, c, v in s.ev))

    m, s = fresh(); m.handle(EV_ABS, ABS_RX, 255); m.handle(EV_ABS, ABS_RY, 128)
    for _ in range(125): m.tick(0.008)
    total = sum(v for t, c, v in s.ev if t == EV_REL and c == REL_X)
    check(f"right stick full right for 1 s -> ~2800 mouse counts (got {total})", 2750 <= total <= 2850)
    check("right stick centred vertically -> no vertical motion", not any(t == EV_REL and c == REL_Y for t, c, v in s.ev))

    m, s = fresh(); m.handle(EV_ABS, ABS_Y, 0); m.handle(EV_KEY, 316, 1)
    check("switching mode releases held keys (no stuck W)", ("KEY_W", 0) in keys(s) and m.mode == "menu")
    m.handle(EV_KEY, 304, 1); m.handle(EV_KEY, 304, 0)
    check("menu mode: Cross -> left click", keys(s)[-2:] == [("BTN_LEFT", 1), ("BTN_LEFT", 0)])
    m.handle(EV_ABS, ABS_X, 255)
    check("menu mode: stick makes the loop active and moves the cursor", m.active and (m.tick(0.1) or True)
          and any(t == EV_REL and c == REL_X and v > 0 for t, c, v in s.ev))

    m, s = fresh(); m.handle(EV_ABS, ABS_RX, 255); m.tick(30.0)      # 30 s idle gap, stick pushed fully
    jump = sum(v for t, c, v in s.ev if t == EV_REL and c == REL_X)
    check(f"first tick after a long idle gap does not jump the camera (got {jump}, limit 160)", 0 < jump <= 160)

    m, s = fresh(); m.handle(EV_KEY, 304, 1); m.release_all()
    check("release_all releases anything held", keys(s) == [("KEY_SPACE", 1), ("KEY_SPACE", 0)])

    print("\nSELFTEST", "PASSED" if not fails else f"FAILED ({len(fails)})")
    return 0 if not fails else 1


def load_cfg(path):
    cfg = DEFAULT
    path = path or os.path.expanduser("~/.config/padmap/oblivion.toml")
    if os.path.exists(path):
        import tomllib
        with open(path, "rb") as f:
            cfg = merge(DEFAULT, tomllib.load(f))
        print(f"config: {path}")
    return cfg, path


def main():
    a = sys.argv[1:]
    if "-h" in a or "--help" in a:
        print((__doc__ or "").strip())
        sys.exit(0)
    if "--selftest" in a:
        sys.exit(selftest())
    cfg_arg = None
    if "--config" in a:
        idx = a.index("--config")
        if idx + 1 >= len(a):
            sys.exit("error: --config requires a file path")
        cfg_arg = a[idx + 1]
    cfg, cfg_path = load_cfg(cfg_arg)
    if "--dry-run" in a:
        print("dry-run: printing what would be sent (Ctrl-C to stop). PS button toggles play/menu mode.")
        run(PrintSink(), cfg, cfg_path)
    else:
        try:
            sink = UinputSink()
        except OSError as e:
            sys.exit(f"cannot open /dev/uinput ({e}). It needs a one-time udev rule: see README.md")
        print("virtual keyboard+mouse created. PS button toggles play/menu mode. Ctrl-C to stop.", flush=True)
        run(sink, cfg, cfg_path)


if __name__ == "__main__":
    main()
