import { BLEClient } from './ble.js';
import { drawChart } from './chart.js';
import { setupCalibration } from './calibration.js';
import { setupCurrentSettings } from './current.js';

let paused = false;
let history = [];
let logRows = [["Timestamp","Voltage_V","Current_mA","Power_mW","V_display","I_display","P_display"]];
const CURRENT_SCALE = 3.1;
let stats = {
  vMin: Infinity, vMax: -Infinity, vSum: 0,
  iMin: Infinity, iMax: -Infinity, iSum: 0,
  pMin: Infinity, pMax: -Infinity, pSum: 0,
  n: 0
};

function resetStats() {
  stats = {
    vMin: Infinity, vMax: -Infinity, vSum: 0,
    iMin: Infinity, iMax: -Infinity, iSum: 0,
    pMin: Infinity, pMax: -Infinity, pSum: 0,
    n: 0
  };
  history = [];
  logRows = [["Timestamp","Voltage_V","Current_mA","Power_mW","V_display","I_display","P_display"]];
}

const INA226_CONVERSION_TIME_MS = 1.1;
const MIN_POLL_INTERVAL_MS = 50;
let pollIntervalMs = pollIntervalForAverage(64);

function setConnectionStatus(message, connected = false) {
  const status = document.getElementById('status');
  status.innerText = message;
  status.className = connected ? 'badge ok' : 'badge err';
}

async function setAvg(n) {
  try {
    await client.query('CONF:AVG ' + n);
    pollIntervalMs = pollIntervalForAverage(Number(n));
  } catch (error) {
    setConnectionStatus(error.message);
  }
}

const client = new BLEClient(
  (message, connected = false) => setConnectionStatus(message, connected),
  connected => {
    document.getElementById('btn-connect').innerText = connected ? 'Reconnect' : 'Connect device';
    document.getElementById('btn-connect-settings').innerText = connected ? 'Reconnect' : 'Connect device';
    if (connected) refreshSettings().catch(error => setConnectionStatus(error.message));
  }
);

const refreshCalibration = setupCalibration(client, setConnectionStatus);
const refreshCurrentSettings = setupCurrentSettings(client, setConnectionStatus, resetStats);

async function refreshSettings() {
  await Promise.all([refreshCalibration(), refreshCurrentSettings()]);
}

function setView(view) {
  const showSettings = view === 'settings';
  document.getElementById('monitor-view').hidden = showSettings;
  document.getElementById('settings-view').hidden = !showSettings;
  document.querySelector('main').classList.toggle('settings-shell', showSettings);
  document.querySelectorAll('.site-nav [data-view]').forEach(link => {
    const active = link.dataset.view === view;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  if (!showSettings) drawChart(history);
  if (showSettings && client.connected) {
    refreshSettings().catch(error => setConnectionStatus(error.message));
  }
}

document.querySelectorAll('[data-view]').forEach(link => {
  link.addEventListener('click', () => {
    const view = link.dataset.view;
    if (location.hash !== `#${view}`) location.hash = view;
    else setView(view);
  });
});
window.addEventListener('hashchange', () => setView(location.hash === '#settings' ? 'settings' : 'monitor'));
setView(location.hash === '#settings' ? 'settings' : 'monitor');

function pollIntervalForAverage(samples) {
  return Math.max(MIN_POLL_INTERVAL_MS, Math.ceil(2 * INA226_CONVERSION_TIME_MS * samples));
}

function downloadCSV() {
  const csv = logRows.map(r => r.join(',')).join('\r\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  a.download = 'ina226_log.csv';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

async function poll() {
  if (!client.connected || paused) {
    setTimeout(poll, pollIntervalMs);
    return;
  }

  try {
    const raw = await client.query('MEAS:ALL?');
    const fields = raw.split(',').map(value => Number(value.trim()));
    if (fields.length !== 3 || fields.some(value => !Number.isFinite(value))) {
      throw new Error(`Unexpected MEAS:ALL? response: ${raw}`);
    }

    let v = fields[0];
    let i = fields[1];
    if (Math.abs(v) < 0.001) v = 0;
    if (Math.abs(i) < 5) i = 0;
    const p = v * i;
    const vDisplay = fmtV(v);
    const iDisplay = fmtI(i);
    const pDisplay = fmtP(p);

    setConnectionStatus('BLE Connected', true);
    document.getElementById('v-val').innerText = vDisplay;
    document.getElementById('i-val').innerText = iDisplay;
    document.getElementById('p-val').innerText = pDisplay;

    stats.vMin = Math.min(stats.vMin, v); stats.vMax = Math.max(stats.vMax, v); stats.vSum += v;
    stats.iMin = Math.min(stats.iMin, i); stats.iMax = Math.max(stats.iMax, i); stats.iSum += i;
    stats.pMin = Math.min(stats.pMin, p); stats.pMax = Math.max(stats.pMax, p); stats.pSum += p;
    stats.n += 1;

    const vP2P = stats.vMax - stats.vMin;
    const iP2P = stats.iMax - stats.iMin;
    const pP2P = stats.pMax - stats.pMin;

    document.getElementById('v-stats').innerHTML =
      `Min: ${fmtV(stats.vMin)} | Max: ${fmtV(stats.vMax)}<br>` +
      `Avg: ${fmtV(stats.vSum / stats.n)} | P-P: ${fmtV(vP2P)}`;
    document.getElementById('i-stats').innerHTML =
      `Min: ${fmtI(stats.iMin)} | Max: ${fmtI(stats.iMax)}<br>` +
      `Avg: ${fmtI(stats.iSum / stats.n)} | P-P: ${fmtI(iP2P)}`;
    document.getElementById('p-stats').innerHTML =
      `Min: ${fmtP(stats.pMin)} | Max: ${fmtP(stats.pMax)}<br>` +
      `Avg: ${fmtP(stats.pSum / stats.n)} | P-P: ${fmtP(pP2P)}`;

    history.push({ t: Date.now(), v, i, p });
    if (history.length > 120) history.shift();
    logRows.push([
      new Date().toISOString(),
      v.toFixed(6), i.toFixed(6), p.toFixed(6),
      vDisplay, iDisplay, pDisplay
    ]);
    drawChart(history);
  } catch (error) {
    setConnectionStatus(error.message);
  }
  setTimeout(poll, pollIntervalMs);
}

const V_RANGES = [[9.9999e-3,"mV",1e3],[99.999e-3,"mV",1e3],[999.99e-3,"mV",1e3],
                  [9.9999,"V",1],[99.999,"V",1],[999.99,"V",1],[9999.9,"V",1]];
const I_RANGES = [[999.99e-3,"mA",1e3],
                  [9.9999,"A",1],[99.999,"A",1]];
const P_RANGES = [[9.9999e-3,"mW",1e3],[99.999e-3,"mW",1e3],[999.99e-3,"mW",1e3],
                  [9.9999,"W",1],[99.999,"W",1],[999.99,"W",1]];

const V_DEC = [2, 1, 0, 3, 2, 1, 0]
const I_DEC = [0, 2, 1]
const P_DEC = [2, 1, 0, 2, 1, 0]

function autoRange(valueBase, ranges, decs) {
  const sign = valueBase < 0 ? "-" : "";
  const a = Math.abs(valueBase);
  let idx = -1;
  for (let k = 0; k < ranges.length; k++) { if (a <= ranges[k][0]) { idx = k; break; } }
  if (idx < 0) idx = ranges.length - 1;
  const [, prefix, scale] = ranges[idx];
  return `${sign}${(a * scale).toFixed(decs[idx])} ${prefix}`;
}
const fmtV = (v) => autoRange(v, V_RANGES, V_DEC);
const fmtI = (i_mA) => autoRange(i_mA / 1000, I_RANGES, I_DEC);
const fmtP = (p_mW) => autoRange(p_mW / 1000, P_RANGES, P_DEC);

document.getElementById('btn-connect').addEventListener('click', () => client.connect());
document.getElementById('btn-connect-settings').addEventListener('click', () => client.connect());
document.getElementById('btn-pause').addEventListener('click', () => {
  paused = !paused;
  document.getElementById('btn-pause').innerText = paused ? 'Resume' : 'Pause';
});
document.getElementById('btn-reset').addEventListener('click', resetStats);
document.getElementById('btn-export').addEventListener('click', downloadCSV);
document.getElementById('avg-sel').addEventListener('change', event => setAvg(event.target.value));
window.addEventListener('resize', () => drawChart(history));
window.addEventListener('themechange', () => drawChart(history));
drawChart(history);
poll();
