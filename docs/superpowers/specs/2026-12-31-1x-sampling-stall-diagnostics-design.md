# 1× Sampling Stall Diagnostics

## Intent

Use the device's current 1× sampling rate (~236 samples/s) while diagnosing
occasional missing samples observed during hardware testing.

## Goals

- When the scheduler detects missed sample intervals, report the number missed,
  deadline lateness, and longest `server.tick()` duration since the previous
  successfully read sample.
- Avoid periodic logging and leave sampling cadence, BLE batching, packet
  format, and dashboard warnings unchanged.
- Keep diagnostics lightweight and limited to gap events.

## Non-goals

- Guarantee a loss-free stream or change the current sample rate.
- Increase the BLE sample buffer or alter notification batching.
- Change user-facing warning text or sample sequencing.

## Approaches

- **Gap-triggered timing report (chosen):** Track the longest `server.tick()`
  call between successful samples and include it with the existing gap count
  and lateness when a missed deadline is detected. This is low overhead and
  helps correlate gaps with BLE/server work, but cannot identify every
  interrupt or runtime pause.
- **Periodic timing telemetry:** Print counters on a fixed interval. Rejected
  because regular serial output adds work even when the stream is healthy.
- **Change acquisition or BLE behavior immediately:** Rejected because the
  current evidence shows only about one gap per minute and does not yet identify
  the cause; changes could reduce rate or mask the stall.

## Implementation calls

Track maximum `server.tick()` duration since the last successful sample with
MicroPython `ticks_us()` / `ticks_diff()`. On a detected scheduler gap, emit one
concise serial diagnostic containing missed intervals, deadline lateness, and
that maximum duration, then reset the interval maximum. Do not alter existing
sample gap markers.

## Validation and limitations

Add a focused scheduler test that verifies the diagnostic reports an induced
server-tick stall and a missed-sample count. Run the firmware unit tests. The
diagnostic can correlate stalls with `server.tick()` but cannot prove the cause
of pauses outside that call; hardware testing remains necessary.
