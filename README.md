# INA226 Wireless Power Monitor

An ESP32-C3 reads voltage and current from an INA226 over I²C and exposes
measurements over Bluetooth Low Energy (BLE). The included browser page shows
live readings, a chart, min/max/average statistics, session logging, and CSV
export.

This project is a **monitor**, not a power supply controller: it does not set
or regulate the voltage of a bench supply.


## ⚠️ Electrical Safety Warning ⚠️
Building this INA226 project involves working with live electricity, which can cause electric shock, fire, or hardware damage. This guide is for educational purposes only. Build and use at your own risk—I am not responsible for any injuries or damages. Always disconnect power before wiring and never exceed the INA226's 36V limit.


## Hardware

The firmware currently uses these defaults:

| Signal | ESP32-C3 |
| --- | --- |
| INA226 SDA | GPIO 4 |
| INA226 SCL | GPIO 3 |
| I²C address | `0x40` |
| Shunt resistance | `0.1 Ω` |

Connect the INA226 according to its board documentation, including its power
and ground connections. The dashboard lets you configure the resistance of the
shunt actually connected to the INA226; its initial value is `0.1 Ω`.

Check the voltage and current limits of both your INA226 breakout board and
the circuit under test before connecting them. Do not exceed the limits in
their datasheets.

## Install and run

1. Install a MicroPython firmware build for your ESP32-C3 that includes BLE.
2. Connect the board over USB. In PowerShell, open the repository folder and
   install `mpremote`:

   ```powershell
   py -m pip install --upgrade mpremote
   ```

3. Copy every firmware module to the board root:

   ```powershell
   py -m mpremote cp firmware/main.py :main.py
   py -m mpremote cp firmware/acquisition_settings.py :acquisition_settings.py
   py -m mpremote cp firmware/ina226.py :ina226.py
   py -m mpremote cp firmware/calibration.py :calibration.py
   py -m mpremote cp firmware/current_settings.py :current_settings.py
   py -m mpremote cp firmware/scpi.py :scpi.py
   py -m mpremote cp firmware/sample_stream.py :sample_stream.py
   py -m mpremote cp firmware/ble_scpi.py :ble_scpi.py
   ```

4. Restart MicroPython on the board with:

   ```powershell
   py -m mpremote reset
   ```

   The board should scan for an INA226 at `0x40` and advertise as
   `INA226-SCPI`. If no INA226 is detected, the firmware will stop with a
   connection-check message. Verify the board root also contains every module
   in the upload list above.

5. Serve the dashboard in PowerShell from the repository root:

   ```powershell
   py -m http.server 8000
   ```

   Open `http://localhost:8000/web/` in Chrome or Edge. Web Bluetooth requires
   HTTPS or localhost, so opening `web/index.html` directly is not supported.
   The repository also includes a GitHub Pages workflow that deploys the
   `web/` folder.

6. On the **Monitor** page, press **Connect device** and choose `INA226-SCPI`.
   Use **Settings & calibration** to configure the shunt and voltage points;
   both views share the same page, so the BLE connection and sample stream
   continue while switching views.
   The theme button switches between light and dark modes and remembers your
   choice in the browser.
   The dashboard loads IBM Plex Sans from Google Fonts for measurement
   readouts; if that request is unavailable, it falls back to the system sans
   serif. Interface icons are inline SVGs, so they require no icon package.

## Repository layout

- `firmware/main.py` starts the device; sibling modules handle the sensor,
  calibration, SCPI, and BLE.
- `web/index.html` contains the monitoring dashboard and settings view;
  `web/settings.html` redirects to the settings view. Shared styles and browser
  code are separated under `web/css/` and `web/js/`.
- `web/js/app.js` manages the shared views, monitoring, and session logs;
  `ble.js`, `sample_stream.js`, `current.js`, `calibration.js`, `chart.js`,
  `settings.js`, and `theme.js` handle BLE, streamed samples, device settings,
  calibration, charting, view setup, and the shared color theme.

The dashboard offers eight INA226 conversion times from 140 µs to 8.244 ms per
channel. The selected time applies to both shunt and bus conversions and is
saved in `acquisition_settings.json` on the ESP32-C3. Hardware averaging is
saved in the same file. Both settings are restored after reconnect or reboot;
their defaults are 2.116 ms per channel and 16× averaging. Combined, they
determine the measurement sample period. The dashboard receives sequenced
sample batches through BLE notifications. Sampling continues independently of
chart redraws; the chart retains samples received during the selected time
window (up to 60 seconds), while statistics include all received samples since
reset. The dashboard marks the chart, statistics, and CSV data incomplete
when samples are missed; it distinguishes sampling gaps from BLE queue
overflow so the warning identifies the source. The firmware prints a compact
serial timing diagnostic when its sampling loop misses conversions. It reports
`GAP n=<count> late=<us>us tickmax=<us>us readymax=<us>us readmax=<us>us notifymax=<us>us`.
The max fields report the longest `server.tick()`, INA226 ready check, INA226
read, and BLE notification call since the previous sample.
At the default settings, INA226 conversion takes about 2.116 ms per channel, or
67.712 ms per bus-and-shunt result at 16×, before software and BLE overhead.

## Session logging

Open **Session logging** while the device is connected and streaming. Start a
log with an interval of every sample or 100 ms, 500 ms, 1 s, 5 s, or 10 s.
Use manual duration or a limit of 10 s, 1 min, 5 min, 30 min, 1 hr, or a
custom positive duration. The dashboard stores up to 100,000 rows in memory,
keeps the latest 500 rows visible in the table, and can export the complete
recorded set as `ina226_log.csv`. Pausing monitoring or losing the BLE
connection prevents a log from starting, and an active log will receive no
new rows until streaming resumes.

CSV rows include timestamp, voltage, current, power, display values, sample
sequence, and data quality. Rows are marked `incomplete` if the browser detects
a missing sample or overflow.

## SCPI commands

Commands are newline-terminated and sent over the BLE UART-style service.

| Command | Response |
| --- | --- |
| `*IDN?` | Device identification |
| `MEAS:VOLT?` or `MEAS:VOLT:DC?` | Calibrated bus voltage in volts |
| `MEAS:VOLT:RAW?` | Uncalibrated bus voltage in volts |
| `MEAS:CURR?` or `MEAS:CURR:DC?` | Current in milliamps |
| `MEAS:POW?` or `MEAS:POWER?` | Calibrated power in milliwatts |
| `MEAS:ALL?` | Comma-separated calibrated voltage (V), current (mA), and power (mW) |
| `CONF:AVG?` | Query the saved INA226 averaging sample count |
| `CONF:AVG n` | Set and save INA226 averaging to 1, 4, 16, 64, 128, 256, 512, or 1024 samples |
| `CONF:CONV?` | Query the saved INA226 conversion time in microseconds |
| `CONF:CONV us` | Set both INA226 conversion times to 140, 204, 332, 588, 1100, 2116, 4156, or 8244 microseconds; saves the choice on the device |
| `STREAM:START` | Start forwarding sample batches over the BLE sample notification characteristic |
| `STREAM:STOP` | Stop forwarding sample batches; background acquisition continues |
| `CONF:SHUNT?` | Query the configured shunt resistance in ohms |
| `CONF:SHUNT ohms` | Set the shunt resistance in ohms (0.000001 to 100) |
| `CAL:CURR?` | Query the current fine-tuning gain |
| `CAL:CURR reference_mA` | Adjust current gain using the current measurement and a trusted reference reading |
| `CAL:CURR:CLEAR` | Reset current fine-tuning gain to 1 |
| `CAL:POINTS?` | Semicolon-separated `measured_V,reference_V` point pairs |
| `CAL:ADD measured_V,reference_V` | Save a calibration point |
| `CAL:DELETE index` | Delete one calibration point by its 1-based position in the sorted point list |
| `CAL:CLEAR` | Clear calibration and use raw voltage |

The device returns `ERR:INVALID_*`, `ERR:CAL_FULL`, or `ERR:CAL_STORAGE`
responses for invalid commands or values; the dashboard reports these as
connection/query errors.

## Calibration

Set the input to a stable voltage and connect a trusted reference meter. In the
dashboard, press **Capture device voltage**, enter the reference meter's
reading, then press **Save point**. Repeat at other voltages for up to 10
points. Points may be added in any order; the ESP32 sorts them and applies
piecewise-linear interpolation, extrapolating the nearest segment outside the
calibrated range. With one point, it applies an offset. With no points, it
reports raw INA226 voltage. Use **Remove** next to a point to delete only that
entry after confirming its measured and reference voltages, or use **Clear
calibration** to remove all saved points and return to raw readings. Remaining
points stay sorted by measured voltage. Calibration is stored in `calibration.json`
on the ESP32-C3 filesystem and survives resets. Each measured and reference
value must be between 0 and 36 V, points must be at least 0.0001 V apart, and
the calibration holds at most 10 points.

Current is computed from the configured shunt resistance. In the dashboard,
set the value to match the shunt physically connected to the INA226. To fine
adjust it, keep a steady load, enter the simultaneous trusted meter reading in
mA, and choose **Fine-tune current**. This updates a single gain factor using
the device's current reading at that time; **Reset fine-tuning** restores the
shunt-based result. Shunt and fine-tuning settings are stored in
`current_settings.json` on the ESP32-C3 filesystem and survive resets. Voltage
readings use the existing voltage calibration, and power uses both calibrated
voltage and corrected current. Shunt resistance must be from `0.000001` to
`100 Ω`; fine-tuning gain is limited to `0.1` to `10`, and measured/reference
currents must be nonzero and have the same sign.

## License

This project is licensed under the MIT License. See `LICENSE` for details.
