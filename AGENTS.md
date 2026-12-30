# Agent guide

## Project map

- `firmware/main.py` starts the MicroPython firmware; sibling modules handle INA226 access, calibration, SCPI, and BLE.
- `web/index.html` is the dashboard entry point. Its styles and browser code are in `web/css/` and `web/js/`.
- `README.md` documents hardware, firmware upload, browser use, and SCPI.

## Working conventions

- Keep the browser app static and dependency-free; it uses JavaScript modules and Web Bluetooth.
- Firmware modules must remain MicroPython-compatible. Include every added module in the device upload instructions; imports resolve from the board root.
- Store device calibration/settings on the ESP32 filesystem, and validate inputs in the device command layer.
- Keep features in focused modules rather than growing `main.py` or `web/js/app.js`.
- Run `python3 -m unittest discover -s tests` after firmware logic changes and `node --check` on browser modules after JavaScript changes.
- Update README.md if the behaviour or the installation changed

## Helping me run and debug this project

- I use Windows and PowerShell. Give commands that work in PowerShell, not Bash.
- On my Windows PC, use the Python launcher `py`; the `python` command is unavailable.
- Run Python tools as `py -m ...` (for example, `py -m mpremote` and `py -m pip`).
- When guiding me through setup or troubleshooting, give exact commands I can copy and paste.
- Explain where each command should be run (for example, in the project folder, the MicroPython REPL, or a browser).
- Give me a few steps at a time, then wait for my output before continuing when the next step depends on it.
- Explain what success should look like and what output I should share if something fails.
- Be especially clear about REPL keys such as Ctrl-C, Ctrl-D, and Ctrl-]. Explain what each does before asking me to press it.
- Don’t assume a command succeeded just because it was entered. Help me verify the result before moving on.
- When downloading firmware files, verify the downloaded file’s contents before telling me to upload it to the board.
- Keep the USB cable connected when serial output is needed, and avoid steps that interrupt or disable firmware unless necessary.
