"""Tests against a fake `adb` placed on PATH. No device and no network."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/tv-kiosk-setup/scripts/tv_kiosk.py"

FAKE_ADB = r'''
import json, os, shlex, sys
path = os.environ["FAKE_ADB_STATE"]
with open(path) as handle:
    s = json.load(handle)
argv = sys.argv[1:]
s["calls"].append(argv)

def done(out="", err="", code=0):
    with open(path, "w") as handle:
        json.dump(s, handle)
    sys.stdout.write(out)
    sys.stderr.write(err)
    sys.exit(code)

mode = s["mode"]
if argv[0] == "connect":
    if mode == "refused":
        done("failed to connect to '%s': Connection refused\n" % argv[1])
    if mode == "unauthorized":
        done("failed to authenticate to %s\n" % argv[1])
    done("connected to %s\n" % argv[1])
if argv[0] == "disconnect":
    done("disconnected\n")
rest = argv[2:]
if rest[0] == "get-state":
    if mode == "offline":
        done(err="error: device offline\n", code=1)
    if mode == "unauthorized":
        done(err="error: device unauthorized.\n", code=1)
    if mode == "refused":
        done(err="error: device '%s' not found\n" % argv[1], code=1)
    done("device\n")
if rest[0] == "install":
    s["handlers"] = ["org.example.browser/.Main"]
    done("Success\n")
if rest[0] == "pull":
    with open(rest[2], "wb") as handle:
        handle.write(b"\x89PNG\r\n\x1a\nfake")
    done("1 file pulled\n")

cmd = shlex.split(rest[1])
name = cmd[0]
if name == "settings":
    action, key = cmd[1], cmd[2] + "/" + cmd[3]
    if action == "get":
        done(s["settings"].get(key, "null") + "\n")
    if key == s.get("rejected"):
        done(err="java.lang.SecurityException: Permission denial\n", code=255)
    if key != s.get("sticky"):
        if action == "put":
            s["settings"][key] = cmd[4]
        else:
            s["settings"].pop(key, None)
    done("Deleted 1 rows\n" if action == "delete" else "")
if name == "getprop":
    done(s["serialno"] + "\n")
if name in ("cmd", "pm"):
    if s.get("old_android"):
        done("Error: unknown command\n")
    if not s["handlers"]:
        done("No activities found\n")
    done("%d activities found:\n  Activity #0:\n    priority=0 isDefault=true\n" % len(s["handlers"])
         + "".join("    %s\n" % h for h in s["handlers"]))
if name == "am":
    if not s["handlers"]:
        done("Starting: Intent { }\nError: Activity not started, unable to resolve Intent\n")
    s["front"] = s["handlers"][0]
    done("Starting: Intent { act=android.intent.action.VIEW }\n")
if name == "dumpsys":
    if cmd[1] == "activity":
        if s.get("window_only"):
            done("ACTIVITY MANAGER ACTIVITIES\n")
        done("  mResumedActivity: ActivityRecord{1a2b u0 %s t7}\n" % s["front"])
    done("  mCurrentFocus=Window{3c4d u0 %s}\n" % s["front"])
done()
'''

ORIGINAL = {
    "system/screen_off_timeout": "600000",
    "secure/screensaver_enabled": "1",
    "global/stay_on_while_plugged_in": "0",
    # secure/screensaver_activate_on_sleep is deliberately unset ("null").
}
APPLIED = {
    "system/screen_off_timeout": "2147483647",
    "secure/screensaver_enabled": "0",
    "secure/screensaver_activate_on_sleep": "0",
    "global/stay_on_while_plugged_in": "3",
}
URL = "http://menu.example/board?screen=1&lang=en"
DEVICE = "192.0.2.10"  # documentation address, never contacted


class KioskTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        adb = self.tmp / "adb"
        adb.write_text("#!%s\n%s" % (sys.executable, FAKE_ADB))
        adb.chmod(0o755)
        self.fake = self.tmp / "fake.json"
        self.state_dir = self.tmp / "state"
        self.write_fake(mode="ok", settings=dict(ORIGINAL), serialno="ABC123",
                        handlers=["org.example.browser/.Main"],
                        front="com.example.launcher/.Home", calls=[])
        self.env = dict(os.environ, FAKE_ADB_STATE=str(self.fake),
                        PATH=str(self.tmp) + os.pathsep + os.environ.get("PATH", ""))
        self.env.pop("ADB", None)

    def write_fake(self, **changes):
        data = json.loads(self.fake.read_text()) if self.fake.exists() else {}
        data.update(changes)
        self.fake.write_text(json.dumps(data))

    def read_fake(self):
        return json.loads(self.fake.read_text())

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args, "--state-dir", str(self.state_dir)],
            env=self.env, capture_output=True, text=True, timeout=60)

    def run_json(self, command, *args):
        done = self.cli(command, DEVICE, *args, "--json")
        data = json.loads(done.stdout)
        self.assertEqual(done.returncode, data["exit_code"])
        return data

    def setup_json(self, *args, url=URL):
        return self.run_json("setup", "--url", url, "--wait", "0", *args)

    def shell_commands(self):
        return [c[3] for c in self.read_fake()["calls"] if c[2:3] == ["shell"]]

    def state_file(self):
        return self.state_dir / (DEVICE + "_5555.json")

    def test_setup_json_shape(self):
        data = self.setup_json()
        self.assertEqual(data["exit_code"], 0, data)
        self.assertTrue(data["ok"])
        self.assertTrue(data["opened"])
        self.assertEqual(data["command"], "setup")
        self.assertEqual(data["device"], DEVICE + ":5555")
        self.assertEqual(data["url"], URL)
        self.assertEqual(data["settings"], APPLIED)
        self.assertEqual(data["foreground"], "org.example.browser/.Main")
        self.assertEqual(data["handlers"], ["org.example.browser/.Main"])
        self.assertTrue(Path(data["screenshot"]).is_file())
        self.assertTrue(Path(data["state_file"]).is_file())
        self.assertEqual(data["problems"], [])
        self.assertEqual(data["warnings"], [])

    def test_only_the_four_settings_and_no_dangerous_commands(self):
        self.setup_json()
        self.run_json("restore")
        written = set()
        for command in self.shell_commands():
            words = command.split()
            if words[0] == "settings" and words[1] != "get":
                written.add("%s/%s" % (words[2], words[3]))
            self.assertNotIn(words[0], ("reboot", "su", "dpm", "setprop"))
        self.assertEqual(written, set(APPLIED))
        for call in self.read_fake()["calls"]:
            self.assertFalse({"root", "reboot", "uninstall", "exec-out"} & set(call), call)

    def test_url_is_quoted_for_the_device_shell(self):
        for url in (URL, "https://x.example/a b?q=1&r=two words#top",
                    "http://x.example/?a=';reboot;'&b=$(id)`id`|x>y*\"\\"):
            self.write_fake(calls=[])
            self.assertEqual(self.setup_json(url=url)["exit_code"], 0, url)
            commands = [c for c in self.shell_commands() if c.startswith("am start")]
            self.assertEqual(len(commands), 1)
            # Let a real POSIX shell parse it, with `am` replaced by a printer.
            parsed = subprocess.run(
                ["/bin/sh", "-c", 'am() { printf "%s\\n" "$@"; }; ' + commands[0]],
                capture_output=True, text=True, check=True).stdout.splitlines()
            self.assertEqual(parsed, ["start", "-a", "android.intent.action.VIEW", "-d", url])

    def test_bad_input_is_rejected_before_adb_runs(self):
        for args in (["--url", "file:///sdcard/x"], ["--url", "intent://x"],
                     ["--url", "http://"], ["--url", "http://x.example/\nreboot"],
                     ["--url", URL, "--package", "a;reboot"],
                     ["--url", URL, "--apk", str(self.tmp / "missing.apk")]):
            done = self.cli("setup", DEVICE, *args)
            self.assertEqual(done.returncode, 1, args)
        self.assertEqual(self.cli("setup", "-x", "--url", URL).returncode, 1)
        self.assertEqual(self.cli("setup", DEVICE).returncode, 1)
        self.assertEqual(self.read_fake()["calls"], [])

    def assert_connection_error(self, mode, text):
        self.write_fake(mode=mode)
        done = self.cli("setup", DEVICE, "--url", URL)
        self.assertEqual(done.returncode, 1)
        self.assertIn(text, done.stderr)
        self.assertEqual(len(done.stderr.strip().splitlines()), 1)
        calls = self.read_fake()["calls"]
        self.assertEqual(sum(c[0] == "connect" for c in calls), 2, "one retry")
        self.assertEqual(self.shell_commands(), [])
        self.assertFalse(self.state_file().exists())

    def test_unauthorized(self):
        self.assert_connection_error("unauthorized", "unauthorized: accept the")

    def test_offline(self):
        self.assert_connection_error("offline", "device offline")

    def test_connection_refused(self):
        self.assert_connection_error("refused", "connection refused")

    def test_missing_adb_explains_how_to_install(self):
        done = self.cli("status", DEVICE, "--adb", str(self.tmp / "nope"))
        self.assertEqual(done.returncode, 1)
        self.assertIn("platform-tools", done.stderr)

    def test_no_handler(self):
        self.write_fake(handlers=[])
        data = self.setup_json()
        self.assertEqual(data["exit_code"], 2)
        self.assertFalse(data["opened"])
        self.assertIn("nothing on the device can open this URL", data["problems"][0])
        self.assertFalse(any(c.startswith("am ") for c in self.shell_commands()))

    def test_tv_placeholder_stub_is_not_a_handler(self):
        self.write_fake(handlers=["com.google.android.tv.frameworkpackagestubs/.Stubs$BrowserStub"])
        data = self.setup_json()
        self.assertEqual((data["exit_code"], data["handlers"]), (2, []))

    def test_old_android_falls_back_to_am_and_window_dump(self):
        self.write_fake(old_android=True, window_only=True)
        data = self.setup_json()
        self.assertEqual(data["exit_code"], 0, data)
        self.assertIsNone(data["handlers"])
        self.assertEqual(data["foreground"], "org.example.browser/.Main")
        self.assertIn("cannot list apps", data["warnings"][0])

    def test_old_android_with_no_browser(self):
        self.write_fake(old_android=True, handlers=[])
        data = self.setup_json()
        self.assertEqual(data["exit_code"], 2)
        self.assertIn("unable to resolve", data["problems"][0])

    def test_user_supplied_apk_is_installed(self):
        apk = self.tmp / "my browser.apk"
        apk.write_bytes(b"apk")
        self.write_fake(handlers=[])
        data = self.setup_json("--apk", str(apk))
        self.assertEqual(data["exit_code"], 0, data)
        install = [c for c in self.read_fake()["calls"] if c[2:3] == ["install"]]
        self.assertEqual(install[0][3:], ["-r", str(apk)])

    def test_setting_that_does_not_stick(self):
        self.write_fake(sticky="secure/screensaver_enabled")
        data = self.setup_json()
        self.assertEqual(data["exit_code"], 2)
        self.assertEqual(data["problems"], [
            "setting did not stick: secure/screensaver_enabled is 1, wanted 0"])

    def test_rejected_setting(self):
        self.write_fake(rejected="global/stay_on_while_plugged_in")
        data = self.setup_json()
        self.assertEqual(data["exit_code"], 2)
        self.assertIn("setting rejected: global/stay_on_while_plugged_in", data["problems"][0])

    def test_originals_are_saved_once(self):
        first = self.setup_json()
        saved = self.state_file().read_text()
        second = self.setup_json()
        self.assertTrue(first["originals_saved_now"])
        self.assertFalse(second["originals_saved_now"])
        self.assertEqual(second["exit_code"], 0)
        self.assertEqual(self.state_file().read_text(), saved)
        values = json.loads(saved)["settings"]
        self.assertEqual(values["system/screen_off_timeout"], "600000")
        self.assertEqual(values["secure/screensaver_activate_on_sleep"], "null")

    def test_restore(self):
        self.setup_json()
        self.setup_json()
        data = self.run_json("restore")
        self.assertEqual(data["exit_code"], 0, data)
        self.assertEqual(self.read_fake()["settings"], ORIGINAL)

    def test_restore_without_saved_values(self):
        data = self.run_json("restore")
        self.assertEqual(data["exit_code"], 1)
        self.assertIn("no saved values", data["error"])

    def test_saved_values_of_another_device_are_not_applied(self):
        self.setup_json()
        self.write_fake(serialno="OTHER", calls=[])
        data = self.run_json("restore")
        self.assertEqual(data["exit_code"], 1)
        self.assertIn("different device", data["error"])
        self.assertEqual(self.read_fake()["settings"], APPLIED)

    def test_damaged_saved_file_is_left_alone(self):
        self.state_dir.mkdir()
        self.state_file().write_text("{broken")
        data = self.setup_json()
        self.assertEqual(data["exit_code"], 1)
        self.assertEqual(self.state_file().read_text(), "{broken")
        self.assertEqual(self.read_fake()["settings"], ORIGINAL)

    def test_status_changes_nothing(self):
        data = self.run_json("status")
        self.assertEqual(data["exit_code"], 0, data)
        self.assertEqual(data["settings"]["system/screen_off_timeout"], "600000")
        self.assertEqual(data["foreground"], "com.example.launcher/.Home")
        self.assertTrue(Path(data["screenshot"]).is_file())
        self.assertIsNone(data["state_file"])
        self.assertEqual(self.read_fake()["settings"], ORIGINAL)


if __name__ == "__main__":
    unittest.main()
