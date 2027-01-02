# BLE first-connection retry design

## Intent

Avoid requiring a second manual connect attempt when the device drops its GATT
connection just after the browser connects, especially on the first attempt
after power-on.

## Goals and boundaries

- Retry connection and UART service discovery once on the same selected device
  when the GATT server is disconnected.
- Preserve current picker, UI, and persistent-error reporting behavior.
- Do not retry unrelated errors or hide a repeated disconnect.
- No firmware, protocol, or dependency changes.

## Approaches

- **Bounded reconnect retry (chosen):** if a disconnect occurs while connecting
  or discovering the service, reconnect the already selected device and repeat
  discovery once. This addresses a transient drop without prompting for another
  picker selection; persistent failures remain visible.
- **Initial delay:** wait before connecting. This is simpler but guesses at the
  device's readiness and can add delay to every successful connection without
  ensuring the link remains up.

## Implementation notes

Keep the retry in `BLEClient.connect()`. Only retry when the GATT server is
actually disconnected; continue to report the failing stage and error if the
single retry fails. Keep disconnect cleanup and connection-state callbacks
consistent with existing behavior.

## Validation

Add focused browser-side coverage if the repository has a suitable BLE client
test harness; otherwise run the browser module syntax check and existing tests.
