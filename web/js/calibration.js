function parsePoints(response) {
  if (!response) return [];
  return response.split(';').map(pair => {
    const values = pair.split(',').map(Number);
    if (values.length !== 2 || values.some(value => !Number.isFinite(value))) {
      throw new Error(`Unexpected calibration response: ${response}`);
    }
    return values;
  });
}

export function setupCalibration(client, setStatus) {
  const measuredInput = document.getElementById('cal-measured');
  const referenceInput = document.getElementById('cal-reference');
  const captureButton = document.getElementById('cal-capture');
  const addButton = document.getElementById('cal-add');
  const clearButton = document.getElementById('cal-clear');
  const pointList = document.getElementById('cal-points');
  const pointCount = document.getElementById('cal-count');

  function renderPoints(points) {
    pointList.replaceChildren();
    for (const [index, [measured, reference]] of points.entries()) {
      const item = document.createElement('li');
      const row = document.createElement('div');
      row.className = 'calibration-point-row';
      const description = document.createElement('span');
      description.textContent = `${measured.toFixed(4)} V measured → ${reference.toFixed(4)} V reference`;
      const removeButton = document.createElement('button');
      removeButton.type = 'button';
      removeButton.className = 'button button-danger calibration-point-remove';
      removeButton.textContent = 'Remove';
      removeButton.setAttribute(
        'aria-label',
        `Remove calibration point ${measured.toFixed(6)} V measured, ${reference.toFixed(6)} V reference`
      );
      removeButton.addEventListener('click', async () => {
        const prompt = `Delete this calibration point?\n${measured.toFixed(6)} V measured → ${reference.toFixed(6)} V reference`;
        if (!window.confirm(prompt)) return;
        try {
          await client.query(`CAL:DELETE ${index + 1}`);
          await refresh();
          setStatus('Calibration point deleted.', true);
        } catch (error) {
          setStatus(error.message);
        }
      });
      row.append(description, removeButton);
      item.append(row);
      pointList.append(item);
    }
    pointCount.textContent = `${points.length}/10 calibration points`;
  }

  async function refresh() {
    const points = parsePoints(await client.query('CAL:POINTS?'));
    renderPoints(points);
  }

  captureButton.addEventListener('click', async () => {
    try {
      const measured = Number(await client.query('MEAS:VOLT:RAW?'));
      if (!Number.isFinite(measured)) throw new Error('Device returned an invalid raw voltage');
      measuredInput.value = measured.toFixed(4);
      setStatus(`Captured ${measured.toFixed(4)} V raw voltage. Enter the reference-meter reading.`, true);
    } catch (error) {
      setStatus(error.message);
    }
  });

  addButton.addEventListener('click', async () => {
    const measured = Number(measuredInput.value);
    const reference = Number(referenceInput.value);
    if (!measuredInput.value || !referenceInput.value ||
        !Number.isFinite(measured) || !Number.isFinite(reference)) {
      setStatus('Capture a voltage and enter a valid reference reading.');
      return;
    }
    try {
      await client.query(`CAL:ADD ${measured},${reference}`);
      await refresh();
      referenceInput.value = '';
      setStatus('Calibration point saved on the device.', true);
    } catch (error) {
      setStatus(error.message);
    }
  });

  clearButton.addEventListener('click', async () => {
    if (!window.confirm('Clear all voltage calibration points on this device?')) return;
    try {
      await client.query('CAL:CLEAR');
      await refresh();
      setStatus('Calibration cleared; voltage readings are raw.', true);
    } catch (error) {
      setStatus(error.message);
    }
  });

  return refresh;
}
