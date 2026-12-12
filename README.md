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

Connect the INA226 module according to its board documentation, including its
power and ground connections. If your wiring, I²C address, or shunt resistor
differs, update the constants near the top of `main.py`. The shunt value must
match the resistor physically fitted to your module for current readings to be
meaningful.

Check the voltage and current limits of both your INA226 breakout board and
the circuit under test before connecting them. Do not exceed the limits in
their datasheets.

## Install and run

1. Install a MicroPython firmware build for your ESP32-C3 that includes BLE.
2. Connect the board over USB and copy `main.py` to its root filesystem, for
   example with `mpremote cp main.py :main.py`.
3. Reset the board. It scans for an INA226 at `0x40` and advertises as
   `INA226-SCPI`.
4. Open `index.html` in a Web Bluetooth-capable browser such as Chrome or Edge.
   Web Bluetooth requires a secure context; serve the project from `localhost`
   or HTTPS rather than opening the file directly. For local testing, run
   `python3 -m http.server 8000` in the project directory and visit
   `http://localhost:8000`.
5. Press **Connect** and choose `INA226-SCPI`.

The page polls for measurements about four times per second. It keeps the
most recent 120 samples for the chart; the CSV export contains all samples
collected since the page was loaded or the statistics were reset.

## SCPI commands

Commands are newline-terminated and sent over the BLE UART-style service.

| Command | Response |
| --- | --- |
| `*IDN?` | Device identification |
| `MEAS:VOLT?` or `MEAS:VOLT:DC?` | Bus voltage in volts |
| `MEAS:CURR?` or `MEAS:CURR:DC?` | Current in milliamps |
| `MEAS:POW?` or `MEAS:POWER?` | Power in milliwatts |
| `MEAS:ALL?` | Comma-separated voltage (V), current (mA), and power (mW) |
| `CONF:AVG n` | Set INA226 averaging to a supported sample count: 1, 4, 16, 64, 128, 256, 512, or 1024 |

## Calibration

The browser applies a voltage offset of `0.042 V` and a current multiplier of
`3.1` to the raw firmware readings. These are the current project's
calibration adjustments, not universal INA226 values. Change
`VOLTAGE_OFFSET_V` and `CURRENT_SCALE` near the top of the script in
`index.html` to match your own reference measurements, or set both to `0` and
`1` respectively to disable those adjustments. Power is calculated from the
adjusted voltage and current.

## License

No license is included yet. The repository is publicly viewable, but that
does not by itself grant permission to reuse, modify, or redistribute the
code. Add a license if you want to grant those permissions.
