#!/usr/bin/env python3
"""Keep the screen on and show one web page on an Android TV / TV box over adb.

Commands: setup, status, restore. Standard library only, Python 3.9+.
Exit codes: 0 ok, 1 usage or connection error, 2 verification failed.
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

# The only settings this tool ever changes: (namespace, key, value).
SETTINGS = (
    ("system", "screen_off_timeout", "2147483647"),
    ("secure", "screensaver_enabled", "0"),
    ("secure", "screensaver_activate_on_sleep", "0"),
    ("global", "stay_on_while_plugged_in", "3"),
)

DEFAULT_PORT = 5555
TIMEOUT = 30
CONNECT_TIMEOUT = 20
INSTALL_TIMEOUT = 300
REMOTE_SHOT = "/sdcard/tv-kiosk-setup-screen.png"
COMPONENT = r"([A-Za-z0-9_.]+/[A-Za-z0-9_.$]+)"

INSTALL_HELP = (
    "adb not found. Install Android platform-tools:\n"
    "  macOS:          brew install --cask android-platform-tools\n"
    "  Debian/Ubuntu:  sudo apt install adb\n"
    "  Windows/other:  https://developer.android.com/tools/releases/platform-tools\n"
    "Then run again, or pass --adb /path/to/adb (or set the ADB variable)."
)


class KioskError(Exception):
    """Usage or connection error (exit code 1)."""


def parse_address(value):
    match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9.\-]*)(?::(\d{1,5}))?", value)
    port = int(match.group(2) or DEFAULT_PORT) if match else 0
    if not match or not 0 < port < 65536:
        raise KioskError("invalid device address %r; expected IP or IP:PORT" % value)
    return "%s:%d" % (match.group(1), port)


def validate_url(url):
    url = url.strip()
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        host = None
    if not host or parts.scheme.lower() not in ("http", "https") or not url.isprintable():
        raise KioskError("invalid URL %r; only http:// and https:// are accepted" % url)
    return url


def validate_package(name):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+", name):
        raise KioskError("invalid package name %r" % name)
    return name


def find_adb(explicit):
    wanted = explicit or os.environ.get("ADB") or "adb"
    found = shutil.which(wanted)
    if not found:
        raise KioskError(INSTALL_HELP)
    return found


def connection_problem(text, serial):
    """Turn adb's error text into a one-line message, or None."""
    low = text.lower()
    if "unauthorized" in low or "failed to authenticate" in low:
        return ("unauthorized: accept the 'Allow USB debugging?' prompt on the TV screen "
                "for %s, then run again" % serial)
    if "device offline" in low:
        return ("device offline: %s; switch debugging off and on again on the device, "
                "then run again" % serial)
    if "connection refused" in low:
        return ("connection refused: %s; network debugging is not enabled or the port "
                "is wrong" % serial)
    if re.search(r"timed out|no route to host|unreachable", low):
        return ("cannot reach %s: check the IP address and that both are on the same "
                "network" % serial)
    if re.search(r"(device .*not found|no devices|error: closed|failed to connect|"
                 r"unable to connect|cannot connect)", low):
        return "cannot connect to %s: %s" % (serial, " ".join(text.split()))
    return None


class Device:
    def __init__(self, adb, serial):
        self.adb = adb
        self.serial = serial

    def run(self, args, timeout=TIMEOUT):
        try:
            done = subprocess.run(
                [self.adb] + args, stdin=subprocess.DEVNULL, capture_output=True,
                timeout=timeout, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            raise KioskError("adb timed out after %ss (%s)" % (timeout, self.serial))
        except OSError as exc:
            raise KioskError("cannot run adb: %s" % exc)
        return done.returncode, done.stdout or "", done.stderr or ""

    def connect(self):
        message = ""
        for attempt in (1, 2):
            try:
                _, out, err = self.run(["connect", self.serial], CONNECT_TIMEOUT)
                text = out + err
                code, out, err = self.run(["-s", self.serial, "get-state"], CONNECT_TIMEOUT)
                if code == 0 and out.strip() == "device":
                    return
                text = err + out + text
                message = connection_problem(text, self.serial) or (
                    "cannot connect to %s: %s" % (self.serial, " ".join(text.split())))
            except KioskError as exc:
                message = str(exc)
            if attempt == 1:
                if message.startswith("device offline"):
                    self.run(["disconnect", self.serial], CONNECT_TIMEOUT)
                time.sleep(1)
        raise KioskError(message)

    def shell(self, *args, timeout=TIMEOUT):
        """Run one command on the device; every argument is quoted for its shell.

        Old Android versions do not report the remote exit status, so callers
        judge success from the output.
        """
        command = " ".join(shlex.quote(a) for a in args)
        code, out, err = self.run(["-s", self.serial, "shell", command], timeout)
        # adb's own failures start with "error:" or "adb:" on stderr.
        if code != 0 and re.match(r"(error|adb):", err.strip()):
            problem = connection_problem(err, self.serial)
            if problem:
                raise KioskError(problem)
        return code, (out + err).replace("\r", "")

    def get_setting(self, namespace, key):
        code, out = self.shell("settings", "get", namespace, key)
        lines = [line.strip() for line in out.splitlines() if line.strip()]
        value = lines[-1] if lines else ""
        if code != 0 or not re.fullmatch(r"null|-?\d+", value):
            raise KioskError("cannot read setting %s/%s: %s"
                             % (namespace, key, " ".join(out.split()) or "no output"))
        return value

    def read_settings(self):
        return {"%s/%s" % (ns, key): self.get_setting(ns, key) for ns, key, _ in SETTINGS}

    def write_setting(self, namespace, key, value):
        """Set (or, for "null", delete) a setting. Returns a problem or None."""
        if value == "null":
            code, out = self.shell("settings", "delete", namespace, key)
        else:
            code, out = self.shell("settings", "put", namespace, key, value)
        if code != 0 or re.search(r"exception|error|denial|invalid command|usage:", out, re.I):
            first = (out.strip().splitlines() or ["exit status %d" % code])[0]
            return "setting rejected: %s/%s (%s)" % (namespace, key, first)
        actual = self.get_setting(namespace, key)
        if actual != value:
            return "setting did not stick: %s/%s is %s, wanted %s" % (namespace, key, actual, value)
        return None

    def install(self, apk):
        code, out, err = self.run(["-s", self.serial, "install", "-r", apk], INSTALL_TIMEOUT)
        if code != 0 or "Success" not in out + err:
            return "APK install failed: %s" % " ".join((out + err).split())
        return None

    def handlers(self, url, package):
        """Components that can open the URL; [] if none, None if it cannot be asked."""
        intent = ["--brief", "-a", "android.intent.action.VIEW", "-d", url]
        if package:
            intent += ["-p", package]
        for command in (("cmd", "package", "query-activities"),
                        ("pm", "query-activities"),
                        ("cmd", "package", "resolve-activity")):
            _, out = self.shell(*command, *intent)
            found = [m.group(1) for m in
                     (re.fullmatch(r"\s*%s\s*" % COMPONENT, line) for line in out.splitlines())
                     if m]
            if found:
                return found
            if re.search(r"^\s*No activit(y|ies) found", out, re.M):
                return []
        return None

    def open_url(self, url, package):
        args = ["am", "start", "-a", "android.intent.action.VIEW", "-d", url]
        if package:
            args += ["-p", package]
        code, out = self.shell(*args)
        errors = [line.strip() for line in out.splitlines()
                  if re.match(r"\s*(Error|Exception|java\.lang\.)", line)]
        if errors or code != 0:
            return "could not open the URL: %s" % (errors[0] if errors else " ".join(out.split()))
        return None

    def foreground(self):
        """Best effort: the component in front, or None. dumpsys differs by version."""
        for command, markers in (
            (("dumpsys", "activity", "activities"),
             ("topResumedActivity", "mResumedActivity", "ResumedActivity")),
            (("dumpsys", "window"), ("mCurrentFocus", "mFocusedApp")),
        ):
            _, out = self.shell(*command)
            for marker in markers:
                match = re.search(r"\b%s\b\s*[=:][^\n]*?\s%s" % (marker, COMPONENT), out)
                if match:
                    return match.group(1)
        return None

    def screenshot(self, directory):
        """Capture on the device and pull. exec-out is corrupt on some TVs."""
        directory.mkdir(parents=True, exist_ok=True)
        name = "%s-%s.png" % (self.serial.replace(":", "_"), time.strftime("%Y%m%d-%H%M%S"))
        target = directory / name
        target.unlink(missing_ok=True)
        self.shell("screencap", "-p", REMOTE_SHOT)
        code, _, _ = self.run(["-s", self.serial, "pull", REMOTE_SHOT, str(target)])
        self.shell("rm", "-f", REMOTE_SHOT)
        if code == 0 and target.is_file():
            with target.open("rb") as handle:
                if handle.read(8) == b"\x89PNG\r\n\x1a\n":
                    return str(target)
        target.unlink(missing_ok=True)
        return None


def is_stub(component):
    """Android TV ships placeholder activities that only say 'no app can do this'."""
    return "frameworkpackagestubs" in component


def is_chooser(component):
    return component.endswith("ResolverActivity") or component.endswith("ChooserActivity")


def state_path(state_dir, serial):
    return state_dir / (serial.replace(":", "_") + ".json")


def load_state(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        values = data["settings"]
        for ns, key, _ in SETTINGS:
            if not re.fullmatch(r"null|-?\d+", values["%s/%s" % (ns, key)]):
                raise ValueError(key)
    except (OSError, ValueError, KeyError, TypeError):
        raise KioskError("saved values file is unreadable, not touching it: %s" % path)
    return data


def check_same_device(data, serialno, path):
    if data.get("serialno") and serialno and data["serialno"] != serialno:
        raise KioskError("%s belongs to a different device (serial number differs); "
                         "move it away first" % path)


def serial_number(device):
    return device.shell("getprop", "ro.serialno")[1].strip()


def setup(device, args, result):
    url = result["url"] = validate_url(args.url)
    package = validate_package(args.package) if args.package else None
    if args.apk and not os.path.isfile(args.apk):
        raise KioskError("APK file not found: %s" % args.apk)
    path = state_path(args.state_dir, device.serial)
    saved = load_state(path) if path.exists() else None
    device.connect()

    # Save the originals before the first change, and never overwrite them.
    serialno = serial_number(device)
    if saved:
        check_same_device(saved, serialno, path)
    else:
        data = {"device": device.serial, "serialno": serialno,
                "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "settings": device.read_settings()}
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, path)
    result["state_file"] = str(path)
    result["originals_saved_now"] = saved is None

    problems = result["problems"]
    for ns, key, value in SETTINGS:
        problem = device.write_setting(ns, key, value)
        if problem:
            problems.append(problem)

    if args.apk:
        problem = device.install(os.path.abspath(args.apk))
        if problem:
            problems.append(problem)

    handlers = device.handlers(url, package)
    if handlers is not None:
        handlers = [c for c in handlers if not is_stub(c)]
    result["handlers"] = handlers
    opened = False
    if handlers == []:
        problems.append(
            "nothing on the device can open this URL%s; install a browser or kiosk-browser "
            "app yourself (or pass --apk FILE)" % (" with package " + package if package else ""))
    else:
        if handlers is None:
            result["warnings"].append(
                "this Android version cannot list apps for a URL; trying to open it anyway")
        problem = device.open_url(url, package)
        if problem:
            problems.append(problem)
        else:
            opened = True
            time.sleep(args.wait)
    result["opened"] = opened

    observe(device, args, result)
    front = result["foreground"]
    if opened and front:
        app = front.split("/")[0]
        expected = {package} if package else {
            c.split("/")[0] for c in handlers or [] if not is_chooser(c)}
        if is_stub(front):
            problems.append("the device showed its 'no app can do this' placeholder")
        elif is_chooser(front):
            problems.append("the TV is asking which app to use; choose one with the remote "
                            "or pass --package")
        elif expected and app not in expected:
            problems.append("expected %s in front, found %s"
                            % (" or ".join(sorted(expected)), app))


def observe(device, args, result):
    """Read settings, foreground app and screenshot into the result."""
    result["settings"] = device.read_settings()
    result["foreground"] = device.foreground()
    if not result["foreground"]:
        result["warnings"].append("could not tell which app is in front; check the screenshot")
    result["screenshot"] = device.screenshot(args.state_dir / "screenshots")
    if not result["screenshot"]:
        result["problems"].append("screenshot failed; look at the TV to check")


def status(device, args, result):
    device.connect()
    observe(device, args, result)
    path = state_path(args.state_dir, device.serial)
    result["state_file"] = str(path) if path.exists() else None


def restore(device, args, result):
    path = state_path(args.state_dir, device.serial)
    if not path.exists():
        raise KioskError("no saved values for %s (looked for %s)" % (device.serial, path))
    data = load_state(path)
    device.connect()
    check_same_device(data, serial_number(device), path)
    for ns, key, _ in SETTINGS:
        problem = device.write_setting(ns, key, data["settings"]["%s/%s" % (ns, key)])
        if problem:
            result["problems"].append(problem)
    result["settings"] = device.read_settings()
    result["state_file"] = str(path)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, "error: %s\n" % message)


def build_parser():
    common = Parser(add_help=False)
    common.add_argument("device", metavar="IP[:PORT]")
    common.add_argument("--adb", help="path to adb (default: ADB variable, then PATH)")
    common.add_argument("--state-dir", type=Path, default=Path("~/.tv-kiosk-setup"),
                        help="saved values and screenshots (default: ~/.tv-kiosk-setup)")
    common.add_argument("--json", action="store_true", help="machine-readable output")

    parser = Parser(prog="tv_kiosk.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("setup", parents=[common], help="keep screen on and open a URL")
    cmd.add_argument("--url", required=True, help="http(s) page to show")
    cmd.add_argument("--package", help="package name of the browser to use")
    cmd.add_argument("--apk", help="install this APK you supply (adb install -r)")
    cmd.add_argument("--wait", type=float, default=5.0,
                     help="seconds to wait for the page before checking (default: 5)")
    sub.add_parser("status", parents=[common], help="show settings, app in front, screenshot")
    sub.add_parser("restore", parents=[common], help="put the saved settings back")
    return parser


def report(result):
    if "error" in result:
        print("error: %s" % result["error"], file=sys.stderr)
        return
    print("device:      %s" % result["device"])
    for name, value in result.get("settings", {}).items():
        print("setting:     %s = %s" % (name, value))
    if "foreground" in result:
        print("in front:    %s" % (result["foreground"] or "unknown"))
    if result.get("screenshot"):
        print("screenshot:  %s" % result["screenshot"])
    if result.get("state_file"):
        print("saved file:  %s" % result["state_file"])
    for warning in result["warnings"]:
        print("warning:     %s" % warning)
    for problem in result["problems"]:
        print("PROBLEM:     %s" % problem)
    if result["ok"]:
        print({"setup": "OK. Look at the screenshot to confirm the page is showing.",
               "status": "OK.",
               "restore": "OK. Original settings restored."}[result["command"]])
    else:
        print("FAILED: verification did not pass.")


def main(argv=None):
    args = build_parser().parse_args(argv)
    result = {"command": args.command, "device": args.device,
              "problems": [], "warnings": []}
    try:
        args.state_dir = args.state_dir.expanduser().resolve()
        result["device"] = parse_address(args.device)
        device = Device(find_adb(args.adb), result["device"])
        {"setup": setup, "status": status, "restore": restore}[args.command](device, args, result)
        code = 2 if result["problems"] else 0
    except (KioskError, OSError) as exc:
        result["error"] = str(exc)
        code = 1
    result["ok"] = code == 0
    result["exit_code"] = code
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        report(result)
    return code


if __name__ == "__main__":
    sys.exit(main())
