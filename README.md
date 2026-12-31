# tv-kiosk-setup

**Keep an Android TV or TV box on one web page, with the screen on, over adb.**

[![Tests](https://github.com/yunustopalogullari-sudo/tv-kiosk-setup/actions/workflows/test.yml/badge.svg)](https://github.com/yunustopalogullari-sudo/tv-kiosk-setup/actions/workflows/test.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)

![Terminal output of setup and restore against a simulated device](docs/demo.svg)

Sample output from a simulated device, not a real one.

> "I plugged a cheap Android TV box into the TV to show our menu. After ten minutes the
> screensaver starts, or the screen just turns off."

This is a small agent skill (and a single Python script) that fixes that: it keeps the screen
on and opens your web page.

## Quick start

```sh
git clone https://github.com/yunustopalogullari-sudo/tv-kiosk-setup
cd tv-kiosk-setup
python3 skills/tv-kiosk-setup/scripts/tv_kiosk.py setup 192.168.1.50 --url "https://example.com/menu"
```

Enable debugging on the device first (see Requirements), and accept the prompt on the TV.

## Sample output

The card at the top is **sample output**: it comes from a test run against a simulated adb, not
from a real device. The home folder is shortened to `~`.

When nothing on the device can open a web page (exit code 2):

```text
PROBLEM:     nothing on the device can open this URL; install a browser or kiosk-browser app yourself (or pass --apk FILE)
FAILED: verification did not pass.
```

## What it does

1. Connects with `adb connect IP:5555`.
2. Saves the current values of four settings, then changes them so the screen stays on.
3. Opens your URL with a standard Android "view" request.
4. Reads the settings back, checks which app is in front and saves a screenshot.

## Requirements

- Python 3.9 or newer.
- `adb` (Android platform-tools) on your computer.
- The device on the same network as the computer.
- Debugging enabled on the device: press "Build number" in the About screen seven times,
  then turn on "USB debugging" and "Network debugging" (names vary) in Developer options.
- A browser or kiosk-browser app on the device. Many TV devices ship without one.

## Install

**Claude Code**

```text
/plugin marketplace add yunustopalogullari-sudo/tv-kiosk-setup
/plugin install tv-kiosk-setup@tv-kiosk-setup
```

**Any other agent, or by hand:** copy `skills/tv-kiosk-setup` into the agent's skills folder,
for example `~/.claude/skills/`.

**Plain command line:** just run the script. No agent needed.

## Usage

```text
tv_kiosk.py setup   IP[:PORT] --url URL [--package PKG] [--apk FILE] [--wait SECONDS]
tv_kiosk.py status  IP[:PORT]
tv_kiosk.py restore IP[:PORT]
```

All commands accept `--json`, `--adb PATH` (or the `ADB` variable) and `--state-dir DIR`
(default `~/.tv-kiosk-setup`). Put URLs in quotes. Exit codes: 0 ok, 2 verification failed,
1 usage or connection error.

## Symptoms this addresses

- Android TV box as menu board
- Show a web page on a TV full time
- TV turns off after 10 minutes
- Disable screensaver on Android TV with adb
- Keep screen on, Android TV
- Digital menu on a TV box
- Kiosk-style display on a TV

## What this does not do

After a reboot you run the command again; the device is not locked; it handles one device at
a time. For those needs you want a kiosk app, an MDM, or digital-signage software. Picture
settings (brightness, picture mode, motion smoothing) and a TV's own sleep or energy-saving
timer are set with the remote.

## Safety

The only settings it changes:

| Namespace | Setting | Value |
|---|---|---|
| system | `screen_off_timeout` | `2147483647` |
| secure | `screensaver_enabled` | `0` |
| secure | `screensaver_activate_on_sleep` | `0` |
| global | `stay_on_while_plugged_in` | `3` |

- **Undo:** `tv_kiosk.py restore IP`. The original values are saved on your computer before
  the first change and are not overwritten by later runs. They are filed by address, so if
  the device gets a new IP, rename the saved file to match.
- It never runs `adb root`, reboots, uninstalls or disables anything.
- It installs an app only when you pass `--apk` with a file you supply.
- Screenshots show whatever is on the TV. They stay on your computer.
- A static picture shown for a long time can leave burn-in on some panels.
- Network debugging gives control of the device to computers you have accepted. Use it on a
  network you trust and switch it off when you no longer need it.

## Tested on

The four settings were used by the author on an Amlogic X96Q2 box (Android 10) and on a Changhong Android 11 TV. The script itself is covered by tests against a simulated adb; reports from other devices are welcome via issues.

```sh
python3 -m unittest discover -s tests -v
```

## Contributing

Device reports are the most useful contribution. See [CONTRIBUTING.md](CONTRIBUTING.md),
[CHANGELOG.md](CHANGELOG.md) and [SECURITY.md](SECURITY.md).

## Licence

MIT, see [LICENSE](LICENSE).
