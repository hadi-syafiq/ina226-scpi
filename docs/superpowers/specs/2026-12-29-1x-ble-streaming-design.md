# 1× BLE Streaming Design

## Intent

Support responsive charts and min/max capture by sampling the INA226 continuously
with hardware averaging set to 1×, then streaming batches of readings to the
dashboard over BLE. Keep BLE usable for SCPI commands and settings while the
stream is active.

## Goals

- Make 1× the dashboard's startup hardware averaging setting.
- Acquire readings independently of dashboard polling and send them as BLE
  notifications in batches.
- Record each received reading in chart history, statistics, and CSV output.
- Keep existing SCPI commands and selectable averaging settings working.
- If samples are missed or dropped, continue with received readings but clearly
  mark chart, statistics, and CSV data as incomplete.

## Non-goals

- Guarantee a particular end-to-end sampling rate across every browser,
  operating system, and BLE connection.
- Replace the existing SCPI interface or change INA226 calibration behavior.
- Use Wi-Fi or change the OpenOSC companion architecture.

## Current behavior and constraints

- The ESP32-C3 runs MicroPython. `main.py` calls the BLE service loop and sleeps
  for 50 ms; a BLE SCPI request calls the sensor synchronously.
- The dashboard requests `MEAS:ALL?` and enforces a 50 ms minimum poll interval.
- The INA226 configuration word in `firmware/ina226.py` sets both channel
  conversion times to about 2.116 ms. At 1×, a bus-plus-shunt result therefore
  takes about 4.232 ms before software and BLE overhead.
- The existing Nordic UART TX characteristic carries SCPI responses, while the
  browser polls its value. A continuous stream needs an unambiguous path that
  cannot be confused with command replies.
- BLE payload size and notification throughput vary by central and negotiated
  MTU. The implementation must batch readings, bound buffering, and detect
  sequence gaps/overruns.
- The browser's existing statistics are cumulative since reset, while the chart
  retains only the most recent 120 readings. Preserve those semantics.

## Approaches considered

1. **Stream batches of every 1× reading over BLE notifications (selected).**
   Best chart detail and lets the browser compute min/max from received
   readings. Requires a separate notification data path, batching, and explicit
   backpressure/loss handling.
2. **Send only device-computed min/max summaries per time window.**
   Lower BLE traffic and resilient peak reporting, but does not show the
   detailed waveform between peaks.
3. **Poll SCPI more frequently from the browser.**
   Smallest change, but BLE request/response and browser scheduling remain in the
   sampling path; it cannot reliably capture fast changes.

## Proposed behavior

- Run INA226 acquisition independently of browser query cadence, initially with
  averaging set to 1×. Preserve `CONF:AVG n`; if a user selects another setting,
  stream the resulting fresh readings at the sensor's slower cadence.
- Add a dedicated BLE notification characteristic for sample batches. Keep the
  current NUS RX/TX characteristics for SCPI commands and replies. Add
  `STREAM:START` and `STREAM:STOP` commands to control forwarding.
- Use compact binary records containing a 15-bit sample sequence plus voltage
  and current floats. Pack multiple 10-byte records in each notification;
  reserve the sequence word's high bit on the first record for a sticky
  overflow indicator. Use a bounded firmware-side buffer and surface
  overflow/gaps to the dashboard.
- Run the sampler as the sole owner of INA226 I2C access. SCPI measurement
  requests return the latest sampled snapshot, avoiding concurrent sensor reads.
- Start forwarding after the dashboard subscribes and requests `STREAM:START`.
  Pausing or disconnecting sends `STREAM:STOP`; background acquisition
  continues so legacy SCPI measurement requests still receive fresh snapshots.
- On the browser, consume notifications instead of polling `MEAS:ALL?` during
  streaming. Feed each sample into existing chart history, min/max/average
  statistics, and CSV logging. Keep rendering at a browser-friendly cadence;
  sampling and drawing do not need to run at the same rate.
- If the browser detects a sequence gap or overflow, keep using received
  samples, show a persistent incomplete-data warning, and include the gap
  indication in CSV export. Min/max remain best-effort after a gap.

## Validation

- Unit-test sample framing, batching, sequence/gap detection, buffer overflow,
  and stale-snapshot behavior during streaming.
- Verify legacy SCPI commands and averaging settings remain available.
- Run the firmware unit tests and JavaScript syntax checks.
- On ESP32-C3 hardware with a Web Bluetooth browser, verify BLE command
  responsiveness while streaming, observe the actual sample rate and packet
  loss, and confirm chart min/max reflects the streamed readings.

## Open implementation detail

At the default 20-byte notification payload, each notification carries two
10-byte sample records. Verify actual notification throughput and queue behavior
on ESP32-C3 hardware with the target browser; larger MTUs are not required.
