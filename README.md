# INA226 Wireless Power Monitor

An ESP32-C3 reads voltage and current from an INA226 over I²C and exposes
measurements over Bluetooth Low Energy (BLE). The included browser page shows
live readings, a chart, min/max/average statistics, and CSV export.

This project is a **monitor**, not a power supply controller: it does not set
or regulate the voltage of a bench supply.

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
2. Connect the board over USB and copy all firmware modules to its root:

   ```sh
   mpremote cp firmware/main.py :main.py
   mpremote cp firmware/ina226.py :ina226.py
   mpremote cp firmware/calibration.py :calibration.py
   mpremote cp firmware/current_settings.py :current_settings.py
   mpremote cp firmware/scpi.py :scpi.py
   mpremote cp firmware/sample_stream.py :sample_stream.py
   mpremote cp firmware/ble_scpi.py :ble_scpi.py
   ```
3. Reset the board. It scans for an INA226 at `0x40` and advertises as
   `INA226-SCPI`.
4. Run `python3 -m http.server 8000` from the repository root, then open
   `http://localhost:8000/web/` in Chrome or Edge. Web Bluetooth requires a
   secure context, so opening the HTML directly as a file will not work.
5. On the **Monitor** page, press **Connect device** and choose `INA226-SCPI`.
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
- `web/js/app.js` manages the shared views and monitoring; `ble.js`, `current.js`,
  `calibration.js`, `chart.js`, and `theme.js` handle BLE, device settings,
  calibration, charting, and the shared color theme.

The dashboard starts in 16× hardware averaging mode and receives sequenced
sample batches through BLE notifications. Sampling continues independently of
chart redraws; the chart keeps the latest 120 samples, while statistics and CSV
include all received samples since reset. If BLE or firmware buffering drops
samples, the dashboard marks the chart, statistics, and CSV data incomplete.
The current INA226 conversion setting takes about 2.116 ms per channel, or
67.712 ms per bus-and-shunt result at 16×, before software and BLE overhead.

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
| `CONF:AVG n` | Set INA226 averaging to a supported sample count: 1, 4, 16, 64, 128, 256, 512, or 1024 |
| `STREAM:START` | Start forwarding sample batches over the BLE sample notification characteristic |
| `STREAM:STOP` | Stop forwarding sample batches; background acquisition continues |
| `CONF:SHUNT?` | Query the configured shunt resistance in ohms |
| `CONF:SHUNT ohms` | Set the shunt resistance in ohms (0.000001 to 100) |
| `CAL:CURR?` | Query the current fine-tuning gain |
| `CAL:CURR reference_mA` | Adjust current gain using the current measurement and a trusted reference reading |
| `CAL:CURR:CLEAR` | Reset current fine-tuning gain to 1 |
| `CAL:POINTS?` | Semicolon-separated `measured_V,reference_V` point pairs |
| `CAL:ADD measured_V,reference_V` | Save a calibration point |
| `CAL:CLEAR` | Clear calibration and use raw voltage |

## Calibration

Set the input to a stable voltage and connect a trusted reference meter. In the
dashboard, press **Capture device voltage**, enter the reference meter's
reading, then press **Save point**. Repeat at other voltages for up to 10
points. Points may be added in any order; the ESP32 sorts them and applies
piecewise-linear interpolation, extrapolating the nearest segment outside the
calibrated range. With one point, it applies an offset. With no points, it
reports raw INA226 voltage. Use **Clear calibration** to remove all saved
points and return to raw readings. Calibration is stored in `calibration.json`
on the ESP32-C3 filesystem and survives resets.

Current is computed from the configured shunt resistance. In the dashboard,
set the value to match the shunt physically connected to the INA226. To fine
adjust it, keep a steady load, enter the simultaneous trusted meter reading in
mA, and choose **Fine-tune current**. This updates a single gain factor using
the device's current reading at that time; **Reset fine-tuning** restores the
shunt-based result. Shunt and fine-tuning settings are stored in
`current_settings.json` on the ESP32-C3 filesystem and survive resets. Voltage
readings use the existing voltage calibration, and power uses both calibrated
voltage and corrected current.

## License

This project is licensed under the MIT License. See `LICENSE` for details.
