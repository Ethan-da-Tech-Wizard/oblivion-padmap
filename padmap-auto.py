#!/usr/bin/env python3
"""padmap-auto: starts padmap when Oblivion is running and stops it when the game closes.

A Flatpak Steam cannot see a host program in ~/.local/bin, so this supervisor stays outside Steam.
It looks for the game process every few seconds (reads /proc, about 1 ms) and starts/stops padmap.
  padmap-auto.py             run (the user service does this)
  padmap-auto.py --selftest  check the detection logic on a fake /proc
Standard library only. It never touches Steam, the game or any root file.
"""
import os, signal, subprocess, sys, time

PROC = os.environ.get("PADMAP_AUTO_PROC", "/proc")
PADMAP = os.path.join(os.path.dirname(os.path.realpath(__file__)), "padmap.py")
# Process names to watch. Another game uses different names. See SWAP.md {{GAME_EXE}}.
GAME = ("oblivion.exe", "oblivionlauncher.exe")
POLL = 4.0
IDLE_NO_PAD_POLL = 10.0


def has_pad(proc=PROC):
    """Fast-path 1-file check: only scan 300+ /proc/<pid>/cmdline files if a joystick (js0+) is connected."""
    if proc != "/proc":
        return True  # hermetic selftest fake /proc
    try:
        with open("/proc/bus/input/devices", "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
        return "js0" in txt or "js1" in txt or "js2" in txt
    except OSError:
        return True


def cmdlines(proc=PROC):
    for d in os.listdir(proc):
        if d.isdigit():
            try:
                with open(os.path.join(proc, d, "cmdline"), "rb") as f:
                    raw = f.read()
                yield int(d), raw.replace(b"\0", b" ").decode("utf-8", "replace").lower()
            except OSError:
                pass


def game_running(proc=PROC):
    if not has_pad(proc):
        return False
    # match the exe name as a whole word at the end of a path or argument, so "oblivion.exe" in a file name elsewhere is not enough
    for _, c in cmdlines(proc):
        for tok in c.split():
            base = tok.replace("\\", "/").rsplit("/", 1)[-1]
            if base in GAME:
                return True
    return False


def padmap_pids(proc=PROC):
    return [p for p, c in cmdlines(proc) if "padmap.py" in c and "padmap-auto" not in c and p != os.getpid()]


def note(msg):
    print(msg, flush=True)


def notify(title, body):
    try:
        subprocess.run(["notify-send", "-a", "padmap", title, body], timeout=5, check=False)
    except Exception:
        pass


def mtimes(cfg=os.path.expanduser("~/.config/padmap/oblivion.toml")):
    return (os.path.getmtime(PADMAP) if os.path.exists(PADMAP) else 0,
            os.path.getmtime(cfg) if os.path.exists(cfg) else 0)


def main():
    child, warned, child_mt = None, False, None
    stop = {"v": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(v=True))
    while not stop["v"]:
        try:
            want = game_running()
            if want and child is not None and child.poll() is None and child_mt != mtimes():
                child.terminate()
                try:
                    child.wait(5)
                except subprocess.TimeoutExpired:
                    child.kill()
                note("config/padmap changed: restarting padmap")
                child = None
            if want and (child is None or child.poll() is not None) and not padmap_pids():
                if not os.access("/dev/uinput", os.W_OK):
                    if not warned:
                        notify("Controller mapper cannot start", "/dev/uinput is not writable. See SWAP.md ({{UINPUT}}) for the permission step on this computer.")
                        note("uinput not writable; cannot start padmap. See SWAP.md {{UINPUT}}.")
                        warned = True
                else:
                    warned = False
                    child_mt = mtimes()
                    child = subprocess.Popen([sys.executable, PADMAP], stdout=sys.stdout, stderr=sys.stderr)
                    note(f"game running: started padmap (pid {child.pid})")
            elif not want and child is not None:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                    note("game closed: stopped padmap")
                child = None
        except Exception as e:                                   # never die on a hiccup
            note(f"error: {e}")
        time.sleep(POLL if (child is not None or has_pad()) else IDLE_NO_PAD_POLL)
    if child is not None and child.poll() is None:
        child.terminate()


def selftest():
    import tempfile
    fails = []
    def check(label, cond): print(("  ok   " if cond else "  FAIL ") + label); cond or fails.append(label)
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as d2:
        def mk(root, pid, cmd):
            os.makedirs(os.path.join(root, str(pid)))
            with open(os.path.join(root, str(pid), "cmdline"), "wb") as f:
                f.write(cmd.replace(" ", "\0").encode())
        mk(d, 10, "/usr/bin/bash -c something")
        check("no game -> not running", not game_running(d))
        mk(d, 11, "Z:\\home\\x\\Oblivion\\Oblivion.exe")
        check("Windows-style path to Oblivion.exe -> running", game_running(d))
        os.makedirs(os.path.join(d2, "5"))
        with open(os.path.join(d2, "5", "cmdline"), "wb") as f:
            f.write(b"vim\0notes-about-oblivion.exe.txt")
        check("a file merely mentioning oblivion.exe in its name -> not running", not game_running(d2))
        mk(d, 12, "python3 /x/padmap.py"); mk(d, 13, "python3 /x/padmap-auto.py")
        check("padmap detected, padmap-auto not counted as padmap", padmap_pids(d) == [12])
    print("SELFTEST", "PASSED" if not fails else f"FAILED {fails}")
    return 1 if fails else 0


if __name__ == "__main__":
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        print((__doc__ or "").strip())
        sys.exit(0)
    sys.exit(selftest() if "--selftest" in sys.argv else main())
