# SWAP.md — what to change on another computer

This file is the checklist for a person or an AI adapting this repo. Each placeholder is a value that was true on the computer where the mapper was written and may be different elsewhere. The code ships with working defaults for vanilla Oblivion on Linux. Replace a value only when the note says the default does not match the new machine.

No home directory, username, hostname, or save file is in this repo. Do not put those back in.

## Placeholders

| Placeholder | Default in this repo | Where it lives | Change it when |
|---|---|---|---|
| `{{CLONE_DIR}}` | `$HOME/oblivion-padmap` | `systemd/padmap-auto.service` `ExecStart` uses `%h/oblivion-padmap` | The clone is not in the home directory under that folder name. `%h` means the home directory of the user who starts the service. |
| `{{PYTHON}}` | `/usr/bin/python3` | `ExecStart` in the service file | `python3` is somewhere else. `which python3` shows the path. Python 3.11 or newer is enough (`tomllib` is in the standard library). |
| `{{CONFIG}}` | `~/.config/padmap/oblivion.toml` | `padmap.py` (`--config`, otherwise this path) and `padmap-auto.py` (`mtimes`) | You want the tuning file somewhere else. Pass `--config {{CONFIG}}` or change both defaults together. |
| `{{GAME_EXE}}` | `oblivion.exe` and `oblivionlauncher.exe` | `GAME` in `padmap-auto.py` | The game process has another name. Match the file name only, not a folder. A document that merely mentions the name does not count. |
| `{{UINPUT}}` | `/dev/uinput` | `padmap.py` opens it; `padmap-auto.py` checks it is writable | This is the usual Linux node. What changes is permission, not the path. |
| `{{USER}}` | the account that will play | the `setfacl` command in `README.md` | Run the command as that account. Do not hard-code a username into the repo. |
| `{{PAD_CODES}}` | Linux evdev codes for a DualShock-4-style pad (`PAD_BTN` in `padmap.py`, names in `padprobe.py`) | `padmap.py`, `padprobe.py` | `padprobe.py --live 15` shows different numbers for the same buttons. Edit `PAD_BTN` to match. Sticks are `ABS_X`/`ABS_Y` (left) and `ABS_RX`/`ABS_RY` (right). |
| `{{JOYSTICK_HANDLERS}}` | `js0`, `js1`, `js2` in `/proc/bus/input/devices` | `has_pad()` in `padmap-auto.py` | The pad has a `js` handler (normal). If the kernel shows no `js` node, the auto helper will not start the mapper. `padprobe.py` finds the pad the same way. |
| `{{KEYS}}` | Oblivion PC defaults in `padmap.py` `DEFAULT` and `oblivion.toml.example` | those two files | The game's Controls screen uses other keys. The TOML file overrides the defaults. Missing keys stay at the default. |
| `{{STEAM_INPUT}}` | Disabled for this game | Steam, not a file in this repo | You launch the game through Steam. Properties → Controller → Disable Steam Input, or Steam and this mapper both read the pad. Skip this if you do not use Steam. |
| `{{STEAM_PACKAGING}}` | a host process, not a Steam launch option | `padmap-auto.py` docstring | Steam is installed as a Flatpak. A Flatpak cannot see a host program in `~/.local/bin`, so keep the mapper as a host process. A native Steam can use either. |
| `{{OBLIVION_INI}}` | not in this repo | the game's own `Oblivion.ini` inside its Proton or install prefix | The game still moves from the raw controller after the mapper works. Set `bUse Joystick=0` in that ini. The path depends on where that computer installed the game. |
| `{{UDEV_RULE}}` | none shipped | a file you create on the new computer, if you want a permanent permission | You want write access to `{{UINPUT}}` after reboot. Name the rule for that computer. Do not copy a rule name from another machine. |

## Permission step for `{{UINPUT}}`

Until reboot, for `{{USER}}`:

```bash
sudo setfacl -m u:"$USER":rw /dev/uinput
```

While that permission exists, any program that user runs can type and click. A permanent udev rule has the same effect. Decide that on the new computer. This repo does not install one.

## Order for an AI setting this up

1. Clone into `{{CLONE_DIR}}`.
2. Run `python3 padmap.py --selftest` and `python3 padmap-auto.py --selftest`. Both should print `SELFTEST PASSED`.
3. Connect the pad. Run `python3 padprobe.py`. If the button numbers differ from `{{PAD_CODES}}`, edit `PAD_BTN` and run the selftest again.
4. Copy `oblivion.toml.example` to `{{CONFIG}}` only after comparing `{{KEYS}}` with the game's Controls screen.
5. Run `python3 padmap.py --dry-run` and press the pad. Confirm the printed keys. Nothing is injected in dry-run.
6. Grant `{{UINPUT}}`, then run `python3 padmap.py`. Ctrl-C releases held keys.
7. If the game process name is not `{{GAME_EXE}}`, edit `GAME`, then install `systemd/padmap-auto.service` with `{{PYTHON}}` and `{{CLONE_DIR}}` corrected. `systemctl --user daemon-reload` then enable the service.
8. If Steam is involved, set `{{STEAM_INPUT}}`. If the game still sees the raw pad, set `bUse Joystick=0` in `{{OBLIVION_INI}}`.

## Do not copy across

- Save games (`.ess`). They are not in this repo.
- A home-directory path, a username, or a hostname.
- A udev rule or sudoers line from the original computer.
- Steam library indexes. App id 22330 is Oblivion's Steam id; the install path is still local to each computer.
