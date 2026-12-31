---
name: tv-kiosk-setup
description: Show a web page on a TV full time with an Android TV box or Android TV, over adb. Use for "Android TV box as menu board", "digital menu on TV box", "TV turns off after 10 minutes", "disable screensaver Android TV adb", "keep screen on Android TV", or a simple "kiosk" display of a menu, dashboard or slideshow URL.
---

# TV kiosk setup

Keeps the screen of one Android TV or TV box on and opens one web page on it, over adb.
The script is `scripts/tv_kiosk.py` in the same folder as this file (Python 3.9+, no packages).

## When to use

The user has an Android TV or Android TV box and wants it to show a web page (menu,
dashboard, slideshow) all the time, or says the screen turns off or a screensaver starts
after about 10 minutes.

Not for: LG webOS, Samsung Tizen, or the needs listed under "Limits".

## Ask the user first

1. The IP address of the device (shown in its network settings).
2. The URL to show (`http://` or `https://`).
3. Is developer debugging enabled? If not, walk them through it:
   - Settings, then About (or Device Preferences, About). Press OK on "Build number"
     (on some devices "Android TV OS build") seven times.
   - Open Developer options and turn on "USB debugging" and, if it is listed,
     "Network debugging" (sometimes "ADB debugging" or "ADB over network").
   - Menu names differ between devices.
   - If there is only USB debugging and the device can be connected to the computer by
     cable, `adb tcpip 5555` run once over the cable opens the network port.
   - A device that offers only "Wireless debugging" with a pairing code is not covered.

The computer and the device must be on the same network. The TV should be on and awake.
`adb` must be installed (Android platform-tools); the script prints how if it is missing.

## Steps

1. Run setup. Keep the URL in quotes.

   ```sh
   python3 scripts/tv_kiosk.py setup 192.168.1.50 --url "https://example.com/menu" --json
   ```

2. The first connection usually shows "Allow USB debugging?" on the TV. If the result says
   `unauthorized`, ask the user to accept it with the remote (tick "Always allow"), then
   run the same command again.
3. If nothing on the device can open the URL, tell the user plainly. They need to install
   a browser or kiosk-browser app of their own choice. If they give you an APK file,
   add `--apk /path/to/file.apk`. Do not download an APK for them.
4. If the TV asks which app to use, or several browsers are installed, add
   `--package the.package.name` with the one the user names.
5. **Open the screenshot file from the output and look at it before you say it works.**
   Exit code 0 only means the settings stuck and a matching app is in front. It does not
   show that the page loaded: you might see an error page, a login, a first-run screen or
   a cookie banner. If you cannot view images, ask the user to look at the TV.

Exit codes: 0 ok, 2 verification failed (read `problems`), 1 usage or connection error
(read `error`).

The screenshot shows whatever is on the TV and stays on the computer in
`~/.tv-kiosk-setup/screenshots/`.

## Status and undo

```sh
python3 scripts/tv_kiosk.py status 192.168.1.50
python3 scripts/tv_kiosk.py restore 192.168.1.50
```

`restore` puts the four settings back to the values saved before the first `setup`. It does
not close the browser and does not remove an APK installed with `--apk`.

## Limits to tell the user

- After a reboot or power cut the page does not open by itself: run `setup` again.
  Debugging may need to be switched on again too.
- The device is not locked. Anyone with the remote can leave the page.
- One device at a time.
- For more than that, use a kiosk app, an MDM, or digital-signage software.
- Picture settings (brightness, picture mode, motion smoothing) cannot be changed over
  adb; set them with the remote. A TV's own sleep or energy-saving timer is also set in
  its menu.
- Debugging lets computers on the network control the device once accepted. Use it only on
  a network you trust, and turn it off when you no longer need it.
