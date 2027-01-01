# Single Voltage Calibration Point Deletion

## Intent

Let users remove one incorrect voltage calibration point without deleting the
other saved points, so they do not have to recalibrate the whole system.

## Goals and non-goals

- Add a device command to delete one calibration point by its position in the
  sorted `CAL:POINTS?` result.
- Add a remove button to each displayed voltage calibration point.
- Keep the existing clear-all command and confirmation behavior.
- Do not change calibration interpolation, point limits, or current calibration.

## Approaches

- **Delete by list position (selected):** use a 1-based position in the sorted
  point list and expose a remove button for each row. This avoids ambiguity
  from comparing formatted floating-point voltages.
- **Delete by measured voltage:** identify the point by its measured reading.
  This would require a matching tolerance and risks ambiguity between readings.

The list position approach is selected because the UI already displays points
in the same sorted order returned by the device.

## Constraints and behavior

- The device validates the requested position and returns a command error for
  invalid input or an out-of-range position.
- Persist the updated point list before changing in-memory calibration state,
  following the existing add/clear behavior.
- The UI refreshes the list after successful deletion and reports command or
  storage errors through the existing status display.
- Before deleting, the UI asks for confirmation and identifies the measured
  and reference voltages that will be removed.
- After deletion, remaining points stay sorted by measured voltage.
- Firmware remains MicroPython-compatible and the browser remains dependency
  free.

## Builder decisions

- Use `CAL:DELETE <index>` with a 1-based index.
- Preserve remaining points in their existing sorted order.
- Confirm each single-point deletion with the point's measured and reference
  voltages; retain confirmation for the existing clear-all action.
