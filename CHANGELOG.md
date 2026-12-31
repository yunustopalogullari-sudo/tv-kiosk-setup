# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-31

First version.

### Added

- `setup`: connects over adb, saves and changes four screen-on settings, opens a URL, reads the settings back, checks
  the app in front and saves a screenshot.
- `status`: shows the four settings and the app in front, with a screenshot.
- `restore`: puts the four settings back to the saved values.
- `--apk` to install an app file you supply, `--package` to choose the app, `--json` output, exit codes 0, 1 and 2.
- Agent skill (`SKILL.md`) and Claude Code plugin manifest.
- Tests against a simulated adb, and CI on Linux and macOS.
