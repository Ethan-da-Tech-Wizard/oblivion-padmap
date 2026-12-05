# Security Policy

## Supported Versions

Only the latest release on the `main` branch is actively supported with security updates.

## Security Model

- `padmap.py` requires write access to `/dev/uinput` to emit virtual keyboard and mouse events. Any process running under a user account with `/dev/uinput` write permission can inject input events; grant access temporarily (`setfacl`) or review local udev rules carefully.
- `padmap-auto.py` reads `/proc` to detect when the configured game executable is running and launches `padmap.py` without invoking a shell (`shell=False`).
- `padprobe.py` is read-only and never modifies device state or injects input.
- All scripts use the Python standard library only (no third-party dependencies).

## Reporting a Vulnerability

If you discover a security vulnerability in `oblivion-padmap`, please report it privately using **GitHub Security Advisories** ("Report a vulnerability" under the repository's **Security** tab).

Please include:
- A clear description of the issue and its potential impact.
- Steps to reproduce or a minimal proof of concept.
- Affected file(s) and Python / OS version.

You can expect an initial acknowledgment within 7 days.
