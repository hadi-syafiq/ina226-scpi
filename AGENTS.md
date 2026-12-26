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
