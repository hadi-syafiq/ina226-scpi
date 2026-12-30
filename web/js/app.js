import { BLEClient } from './ble.js';
import { drawChart, trimHistoryToWindow } from './chart.js';
import { setupCalibration } from './calibration.js';
import { setupCurrentSettings } from './current.js';

let paused = false;
let sessionState = 'active';
let connectionState = 'disconnected';
let lastSuccessfulSampleAt = 0;
let history = [];
let logRows = [["Timestamp","Voltage_V","Current_mA","Power_mW","V_display","I_display","P_display","Sample_Sequence","Data_Quality"]];
let streamActive = false;
let dataIncomplete = false;
let missingSamples = 0;
let samplePeriodMs = 2 * 2.116;
const chartWindowSelect = document.getElementById('chart-window-select');
let chartWindowSeconds = Number(chartWindowSelect.value);
let lastHistoryTrimAt = 0;
let chartDrawScheduled = false;
let latestSampleDisplay = null;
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
  lastHistoryTrimAt = 0;
  logRows = [["Timestamp","Voltage_V","Current_mA","Power_mW","V_display","I_display","P_display","Sample_Sequence","Data_Quality"]];
  dataIncomplete = false;
  missingSamples = 0;
  const warning = document.getElementById('sample-warning');
  warning.hidden = true;
  warning.textContent = '';
}

const STALE_SAMPLE_AFTER_MS = 2500;
const CHART_HISTORY_RETENTION_MS = 60_000;
const CHART_HISTORY_TRIM_INTERVAL_MS = 1000;

function setConnectionStatus(message, connected = false) {
  const status = document.getElementById('status');
  status.innerText = message;
  status.className = connected ? 'badge ok' : 'badge err';
}

function setConnectionState(state) {
  if (state === 'disconnected' && streamActive) {
    markDataIncomplete(0, 'Connection lost while streaming');
    streamActive = false;
  }
  connectionState = state;
  lastSuccessfulSampleAt = 0;
  if (state === 'connected') setConnectionStatus('BLE Connected', true);
  else if (state === 'connecting') setConnectionStatus('Connecting…');
  else setConnectionStatus('Disconnected');
  updateSessionStatus();
}

function updateSessionStatus() {
  const status = document.getElementById('session-status');
  let label = 'Session active';
  let state = 'active';
  if (sessionState === 'paused') {
    label = 'Session paused';
    state = 'paused';
  } else if (connectionState === 'disconnected') {
    label = 'Session inactive · Disconnected';
    state = 'inactive';
  } else if (connectionState === 'connecting') {
    label = 'Session active · Connecting';
    state = 'connecting';
  } else if (isSampleStale()) {
    label = 'Session active · Stale';
    state = 'stale';
  } else {
    label = 'Session active · Live';
  }
  status.textContent = label;
  status.dataset.state = state;
  document.querySelector('.metrics-grid')?.classList.toggle('is-stale', state === 'stale');
}

function isSampleStale() {
  return connectionState === 'connected'
    && sessionState === 'active'
    && streamActive
    && (!lastSuccessfulSampleAt || Date.now() - lastSuccessfulSampleAt > STALE_SAMPLE_AFTER_MS);
}

function checkSampleFreshness() {
  if (isSampleStale() && !dataIncomplete) markDataIncomplete(0, 'Sample stream stalled');
  updateSessionStatus();
  setTimeout(checkSampleFreshness, 500);
}

async function setAvg(n) {
  try {
    await client.query('CONF:AVG ' + n);
    samplePeriodMs = 2 * 2.116 * Number(n);
    return true;
  } catch (error) {
    setConnectionStatus(error.message);
    return false;
  }
}

function markDataIncomplete(missing, reason) {
  dataIncomplete = true;
  missingSamples += missing;
  for (const row of logRows.slice(1)) row[8] = 'incomplete';
  const detail = missingSamples
    ? `${missingSamples} sample(s) missing`
    : 'sample gap or overflow detected';
  const warning = document.getElementById('sample-warning');
  warning.textContent = `${reason}: ${detail}. Min/max may be incomplete.`;
  warning.hidden = false;
}

function scheduleChartDraw() {
  if (chartDrawScheduled) return;
  chartDrawScheduled = true;
  requestAnimationFrame(() => {
    chartDrawScheduled = false;
    renderMetrics();
    drawChart(history, chartWindowSeconds);
    updateSessionStatus();
  });
}

function trimChartHistory() {
  if (!history.length) return;
  const latestTime = history[history.length - 1].t;
  if (latestTime - lastHistoryTrimAt < CHART_HISTORY_TRIM_INTERVAL_MS) return;
  lastHistoryTrimAt = latestTime;

  history = trimHistoryToWindow(history, CHART_HISTORY_RETENTION_MS);
}

function renderMetrics() {
  if (!latestSampleDisplay || !stats.n) return;
  document.getElementById('v-val').innerText = latestSampleDisplay.v;
  document.getElementById('i-val').innerText = latestSampleDisplay.i;
  document.getElementById('p-val').innerText = latestSampleDisplay.p;
  document.getElementById('v-stats').innerHTML =
    `Min: ${fmtV(stats.vMin)} | Max: ${fmtV(stats.vMax)}<br>` +
    `Avg: ${fmtV(stats.vSum / stats.n)} | P-P: ${fmtV(stats.vMax - stats.vMin)}`;
  document.getElementById('i-stats').innerHTML =
    `Min: ${fmtI(stats.iMin)} | Max: ${fmtI(stats.iMax)}<br>` +
    `Avg: ${fmtI(stats.iSum / stats.n)} | P-P: ${fmtI(stats.iMax - stats.iMin)}`;
  document.getElementById('p-stats').innerHTML =
    `Min: ${fmtP(stats.pMin)} | Max: ${fmtP(stats.pMax)}<br>` +
    `Avg: ${fmtP(stats.pSum / stats.n)} | P-P: ${fmtP(stats.pMax - stats.pMin)}`;
}

function recordSample(sample, gapBefore, receivedAt, lastSequence) {
  let v = sample.voltage;
  let i = sample.current;
  if (Math.abs(v) < 0.001) v = 0;
  if (Math.abs(i) < 5) i = 0;
  const p = v * i;
  const vDisplay = fmtV(v);
  const iDisplay = fmtI(i);
  const pDisplay = fmtP(p);
  const samplesAfter = (lastSequence - sample.sequence + 0x8000) & 0x7fff;
  const t = receivedAt - samplesAfter * samplePeriodMs;

  stats.vMin = Math.min(stats.vMin, v); stats.vMax = Math.max(stats.vMax, v); stats.vSum += v;
  stats.iMin = Math.min(stats.iMin, i); stats.iMax = Math.max(stats.iMax, i); stats.iSum += i;
  stats.pMin = Math.min(stats.pMin, p); stats.pMax = Math.max(stats.pMax, p); stats.pSum += p;
  stats.n += 1;

  latestSampleDisplay = { v: vDisplay, i: iDisplay, p: pDisplay };

  history.push({ t, v, i, p, gapBefore });
  logRows.push([
    new Date(t).toISOString(),
    v.toFixed(6), i.toFixed(6), p.toFixed(6),
    vDisplay, iDisplay, pDisplay,
    String(sample.sequence), dataIncomplete ? 'incomplete' : 'complete'
  ]);
}

function handleSampleBatch(samples, info) {
  if (!streamActive || paused) return;
  if (info.gap) {
    markDataIncomplete(info.missing, info.overflow ? 'BLE sample overflow' : 'BLE sample gap');
  }

  const receivedAt = Date.now();
  const lastSequence = samples[samples.length - 1].sequence;
  for (const sample of samples) {
    recordSample(sample, sample.gapBefore, receivedAt, lastSequence);
  }
  trimChartHistory();
  lastSuccessfulSampleAt = receivedAt;
  scheduleChartDraw();
}

async function startSampleStream() {
  if (!client.connected || paused || streamActive || !document.getElementById('settings-view').hidden) return;
  streamActive = true;
  lastSuccessfulSampleAt = 0;
  try {
    await client.startSampleStream();
    updateSessionStatus();
  } catch (error) {
    streamActive = false;
    setConnectionStatus(error.message);
  }
}

async function stopSampleStream() {
  if (!client.connected || !streamActive) return;
  streamActive = false;
  try {
    await client.stopSampleStream();
  } catch (error) {
    setConnectionStatus(error.message);
  }
  updateSessionStatus();
}

const client = new BLEClient(
  (message, connected = false) => setConnectionStatus(message, connected),
  connected => {
    document.getElementById('btn-connect').innerText = connected ? 'Reconnect' : 'Connect device';
    document.getElementById('btn-connect-settings').innerText = connected ? 'Reconnect' : 'Connect device';
    if (connected) {
      refreshSettings()
        .then(() => setAvg(document.getElementById('avg-sel').value))
        .then(configured => configured && startSampleStream())
        .catch(error => setConnectionStatus(error.message));
    }
  },
  setConnectionState,
  handleSampleBatch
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
  if (!showSettings) drawChart(history, chartWindowSeconds);
  if (showSettings && client.connected) {
    stopSampleStream();
    refreshSettings().catch(error => setConnectionStatus(error.message));
  } else if (!showSettings && client.connected) {
    startSampleStream();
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

function downloadCSV() {
  const csv = logRows.map(r => r.join(',')).join('\r\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  a.download = 'ina226_log.csv';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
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
  sessionState = paused ? 'paused' : 'active';
  document.getElementById('btn-pause').innerText = paused ? 'Resume' : 'Pause';
  if (!paused) lastSuccessfulSampleAt = 0;
  if (paused) stopSampleStream();
  else startSampleStream();
  updateSessionStatus();
});
document.getElementById('btn-reset').addEventListener('click', resetStats);
document.getElementById('btn-export').addEventListener('click', downloadCSV);
document.getElementById('avg-sel').addEventListener('change', event => setAvg(event.target.value));
chartWindowSelect.addEventListener('change', () => {
  chartWindowSeconds = Number(chartWindowSelect.value);
  drawChart(history, chartWindowSeconds);
});
window.addEventListener('resize', () => drawChart(history, chartWindowSeconds));
window.addEventListener('themechange', () => drawChart(history, chartWindowSeconds));
drawChart(history, chartWindowSeconds);
checkSampleFreshness();
