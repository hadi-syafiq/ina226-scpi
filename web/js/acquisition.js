export function setupAcquisitionSettings(client, setStatus, onChange) {
  const conversionTimeSelect = document.getElementById('conversion-time-sel');
  const averageSelect = document.getElementById('avg-sel');

  async function refresh() {
    const [conversionTime, averageSamples] = await Promise.all([
      client.query('CONF:CONV?'),
      client.query('CONF:AVG?')
    ]);
    const option = Array.from(conversionTimeSelect.options)
      .find(item => item.value === conversionTime);
    const averageOption = Array.from(averageSelect.options)
      .find(item => item.value === averageSamples);
    if (!option || !averageOption) {
      throw new Error('Device returned unsupported acquisition settings');
    }
    conversionTimeSelect.value = conversionTime;
    averageSelect.value = averageSamples;
    onChange();
  }

  conversionTimeSelect.addEventListener('change', async event => {
    try {
      await client.query(`CONF:CONV ${event.target.value}`);
      onChange();
      setStatus('Conversion time saved on the device.', true);
    } catch (error) {
      setStatus(error.message);
      await refresh().catch(refreshError => setStatus(refreshError.message));
    }
  });

  return refresh;
}
