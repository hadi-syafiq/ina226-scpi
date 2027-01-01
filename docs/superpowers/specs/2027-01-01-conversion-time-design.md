# Conversion Time Design

## Intent

Let users configure INA226 conversion time and hardware averaging from the
dashboard, persist both choices on the device, and restore them after
reconnect or reboot.

## Goals and non-goals

- Add an ACQUISITION card above Hardware averaging with all eight supported
  conversion times: 140 µs, 204 µs, 332 µs, 588 µs, 1.1 ms, 2.116 ms, 4.156 ms,
  and 8.244 ms.
- Apply the selected time to both shunt and bus conversions; retain 2.116 ms
  per channel as the default.
- Persist hardware averaging in the same acquisition settings file, retaining
  16× as the default when no averaging value is saved.
- Validate the setting in firmware, persist it on the ESP32, and use it in
  acquisition/sample-period timing.
- Preserve existing averaging choices. Do not add independent bus and shunt
  conversion-time controls.

## Approaches

- UI-only list: rejected because selecting a time would not configure the
  sensor.
- Live SCPI setting like averaging: simple, but the choice would reset on
  reconnect.
- Persistent firmware-backed settings: selected to retain both acquisition
  choices across reconnects and reboots. Keep them together in one record
  rather than creating a second persistence module/file.

## Constraints and implementation calls

Keep the dashboard static and dependency-free and firmware MicroPython-compatible.
Expose query and setter commands through SCPI; reject unsupported values. Use a
focused acquisition-settings module and file rather than mixing these settings
into current calibration settings. The loader must accept the existing
conversion-time-only record, defaulting missing averaging to 16×. The browser
reads both saved values on connection and applies changes through SCPI. The
sampling loop must recalculate its period from conversion time and hardware
averaging. Document the query/set commands and behavior in the README.
