export function setupCurrentSettings(client, setStatus, resetStats) {
  const shuntInput = document.getElementById('current-shunt');
  const saveShuntButton = document.getElementById('current-shunt-save');
  const referenceInput = document.getElementById('current-reference');
  const calibrateButton = document.getElementById('current-calibrate');
  const clearButton = document.getElementById('current-clear');
  const gainValue = document.getElementById('current-gain');

  async function refresh() {
    const shunt = Number(await client.query('CONF:SHUNT?'));
    const gain = Number(await client.query('CAL:CURR?'));
    if (!Number.isFinite(shunt) || !Number.isFinite(gain)) {
      throw new Error('Device returned invalid current settings');
    }
    shuntInput.value = shunt.toString();
    gainValue.textContent = `${gain.toFixed(6)}×`;
  }

  saveShuntButton.addEventListener('click', async () => {
    const shunt = Number(shuntInput.value);
    if (!shuntInput.value || !Number.isFinite(shunt) || shunt < 0.000001 || shunt > 100) {
      setStatus('Enter a shunt resistance from 0.000001 to 100 ohms.');
      return;
    }
    try {
      await client.query(`CONF:SHUNT ${shunt}`);
      await refresh();
      resetStats();
      setStatus('Shunt resistance saved on the device.', true);
    } catch (error) {
      setStatus(error.message);
    }
  });

  calibrateButton.addEventListener('click', async () => {
    const reference = Number(referenceInput.value);
    if (!referenceInput.value || !Number.isFinite(reference) || reference === 0) {
      setStatus('Enter a nonzero reference current in milliamps.');
      return;
    }
    try {
      await client.query(`CAL:CURR ${reference}`);
      await refresh();
      resetStats();
      referenceInput.value = '';
      setStatus('Current fine-tuning saved using the device reading at this load.', true);
    } catch (error) {
      setStatus(error.message);
    }
  });

  clearButton.addEventListener('click', async () => {
    if (!window.confirm('Reset current fine-tuning to the shunt-based reading?')) return;
    try {
      await client.query('CAL:CURR:CLEAR');
      await refresh();
      resetStats();
      setStatus('Current fine-tuning reset.', true);
    } catch (error) {
      setStatus(error.message);
    }
  });

  return refresh;
}
