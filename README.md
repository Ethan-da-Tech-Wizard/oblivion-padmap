# oblivion-padmap

[![CI](https://github.com/Ethan-da-Tech-Wizard/oblivion-padmap/actions/workflows/ci.yml/badge.svg)](https://github.com/Ethan-da-Tech-Wizard/oblivion-padmap/actions/workflows/ci.yml)

Gamepad to keyboard and mouse for **The Elder Scrolls IV: Oblivion** (2006, vanilla). The original game has no real gamepad support, so this reads a DualShock-4-style pad and writes a virtual keyboard and mouse through `/dev/uinput`.

Python standard library only. No mods and no downloads. While the pad is still, the mapper waits on the device and uses about no CPU.

Copyright 2026 Ethan-da-Tech-Wizard. Licensed under GPL-3.0-or-later. See `LICENSE`.

Before you run this on another computer, read [SWAP.md](SWAP.md). It lists every value to change, with a placeholder name for each one.

## What it does

- **PLAY** (default): left stick is W A S D, and a hard push holds Shift to run. Right stick is mouse look. R2 / L2 are left and right click.
- **MENU**: press the PS button. Both sticks move the mouse cursor.
- D-pad is the arrow keys in both modes, so dialogue and inventory work without switching. Hold L1 and the d-pad sends quick keys 1–4.
- `padmap-auto.py` starts the mapper only while `Oblivion.exe` is running, and stops it when the game closes. It also skips the scan unless a joystick is connected.

Run `padmap.py --selftest` and `padmap-auto.py --selftest` on your machine before trusting the mapping. Key names follow common PC defaults (Activate = Space, Jump = E, Ready weapon = F, Run = Shift). If your game uses different keys, change them. The list is `{{KEYS}}` in [SWAP.md](SWAP.md).

![CLI verification and selftest output](assets/real-cli-proof.png)

## Install

```bash
git clone https://github.com/Ethan-da-Tech-Wizard/oblivion-padmap.git "$HOME/oblivion-padmap"
mkdir -p "$HOME/.config/padmap"
cp "$HOME/oblivion-padmap/oblivion.toml.example" "$HOME/.config/padmap/oblivion.toml"
```

Check the pad, then the mapping, before giving anything permission to type:

```bash
python3 "$HOME/oblivion-padmap/padprobe.py" --live 15
python3 "$HOME/oblivion-padmap/padmap.py" --dry-run
```

A real run needs write access to `/dev/uinput`. This lasts until reboot:

```bash
sudo setfacl -m u:"$USER":rw /dev/uinput
python3 "$HOME/oblivion-padmap/padmap.py"
```

While that permission is set, any program you run can inject keystrokes. That is why the example is temporary.

Optional: start and stop with the game.

```bash
cp "$HOME/oblivion-padmap/systemd/padmap-auto.service" "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now padmap-auto.service
```

In Steam, set the game's controller setting to Disabled so Steam Input does not also read the pad. If the game still sees the raw controller, set `bUse Joystick=0` in `Oblivion.ini`.

## Files

| File | Role |
|---|---|
| `padmap.py` | The mapper |
| `padprobe.py` | Read-only pad inspector |
| `padmap-auto.py` | Run the mapper only while Oblivion is open |
| `oblivion.toml.example` | The tuning used in play: stick curves, run threshold, menu keys |
| `systemd/padmap-auto.service` | User service. Edit `ExecStart` if you clone somewhere else |

## Controls

| Pad | PLAY | MENU |
|---|---|---|
| Left stick | W A S D; Shift when pushed past 60% | mouse cursor |
| Right stick | mouse look | mouse cursor |
| R2 / L2 | left click / right click | left click / Shift |
| Cross / Triangle / Square / Circle | Space / E / F / C (L1+Circle = Z) | Enter / T / Esc / Tab |
| D-pad | arrows; with L1: 1 2 3 4 | arrows |
| L3 / R3 / R1 | Ctrl (sneak) / R (camera) / Caps Lock (always run) | |
| Options / Share | Tab / Esc | Esc / Tab |
