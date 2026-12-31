# Contributing

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The tests use a simulated adb; no device or network is needed. Add a test with every fix.

## A useful report

- Device model and Android version.
- The command you ran and its full output (`--json` helps).
- What worked and what did not, including what was actually on the TV.
- Remove addresses, serial numbers and anything private first.

## Good first contributions

- A device report: model, Android version, what worked, what did not.
- An adb output variant the parser does not recognise, with the raw text, ideally as a test case.

The tool is deliberately small. Open an issue before writing a new feature.
