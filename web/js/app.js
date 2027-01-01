import { BLEClient } from './ble.js';
import { drawChart, trimHistoryToWindow } from './chart.js';
import { setupCalibration } from './calibration.js';
import { setupCurrentSettings } from './current.js';
import { setupAcquisitionSettings } from './acquisition.js';

let paused = false;
let sessionState = 'active';
let connectionState = 'disconnected';
let lastSuccessfulSampleAt = 0;
let history = [];
const LOG_HEADER = ["Timestamp","Voltage_V","Current_mA","Power_mW","V_display","I_display","P_display","Sample_Sequence","Data_Quality"];
const LOG_ROW_LIMIT = 100_000;
const LOG_TABLE_ROW_LIMIT = 500;
let logRows = [LOG_HEADER.slice()];
let isLogging = false;
let logState = 'idle';
let loggingStartedAt = 0;
let loggingElapsedMs = 0;
let loggingDurationLimitMs = null;
let lastLoggedAt = null;
let loggingTimer = null;
let loggingCsvBytes = LOG_HEADER.join(',').length + 2;
let streamActive = false;
let dataIncomplete = false;
let missingSamples = 0;
let samplePeriodMs = 2 * 2.116;
const chartWindowSelect = document.getElementById('chart-window-select');
let chartWindowSeconds = Number(chartWindowSelect.value);
const logIntervalSelect = document.getElementById('log-interval');
const logDurationSelect = document.getElementById('log-duration');
const customDurationField = document.getElementById('custom-duration-field');
const customDurationInput = document.getElementById('log-custom-duration');
const loggingTableBody = document.getElementById('logging-table-body');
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
  updateLoggingUI();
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
    updateSamplePeriod();
    setConnectionStatus('Hardware averaging saved on the device.', true);
    return true;
  } catch (error) {
    setConnectionStatus(error.message);
    await refreshAcquisitionSettings()
      .catch(refreshError => setConnectionStatus(refreshError.message));
    return false;
  }
}

function updateSamplePeriod() {
  const conversionTimeMs = Number(document.getElementById('conversion-time-sel').value) / 1000;
  const averageSamples = Number(document.getElementById('avg-sel').value);
  samplePeriodMs = 2 * conversionTimeMs * averageSamples;
}

function markDataIncomplete(missing, reason) {
  dataIncomplete = true;
  missingSamples += missing;
  if (isLogging) {
    for (const row of logRows.slice(1)) {
      if (row[8] !== 'incomplete') {
        loggingCsvBytes += 'incomplete'.length - row[8].length;
        row[8] = 'incomplete';
      }
    }
    updateVisibleLogQuality();
  }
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
  return [
    new Date(t).toISOString(),
    v.toFixed(6), i.toFixed(6), p.toFixed(6),
    vDisplay, iDisplay, pDisplay,
    String(sample.sequence), dataIncomplete ? 'incomplete' : 'complete'
  ];
}

function handleSampleBatch(samples, info) {
  if (!streamActive || paused) return;
  if (info.gap) {
    markDataIncomplete(info.missing, info.overflow ? 'BLE sample overflow' : 'BLE sample gap');
  }

  const receivedAt = Date.now();
  checkLoggingDuration(receivedAt);
  const lastSequence = samples[samples.length - 1].sequence;
  let logChanged = false;
  for (const sample of samples) {
    const row = recordSample(sample, sample.gapBefore, receivedAt, lastSequence);
    if (isLogging && shouldLogSample(row)) {
      logRows.push(row);
      renderLogRow(row);
      logChanged = true;
    }
  }
  if (logChanged) updateLoggingUI();
  trimChartHistory();
  lastSuccessfulSampleAt = receivedAt;
  scheduleChartDraw();
}

async function startSampleStream() {
  if (!client.connected || paused || streamActive) return;
  streamActive = true;
  lastSuccessfulSampleAt = 0;
  updateLoggingUI();
  try {
    await client.startSampleStream();
    updateSessionStatus();
  } catch (error) {
    streamActive = false;
    setConnectionStatus(error.message);
    updateLoggingUI();
  }
}

async function stopSampleStream() {
  if (!client.connected || !streamActive) return;
  streamActive = false;
  updateLoggingUI();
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
    document.getElementById('btn-connect-logging').innerText = connected ? 'Reconnect' : 'Connect device';
    document.getElementById('btn-connect-settings').innerText = connected ? 'Reconnect' : 'Connect device';
    if (connected) {
      refreshSettings()
        .then(() => startSampleStream())
        .catch(error => setConnectionStatus(error.message));
    }
  },
  setConnectionState,
  handleSampleBatch
);

const refreshCalibration = setupCalibration(client, setConnectionStatus);
const refreshCurrentSettings = setupCurrentSettings(client, setConnectionStatus, resetStats);
const refreshAcquisitionSettings = setupAcquisitionSettings(
  client, setConnectionStatus, updateSamplePeriod
);

async function refreshSettings() {
  await Promise.all([
    refreshCalibration(),
    refreshCurrentSettings(),
    refreshAcquisitionSettings()
  ]);
}

function setView(view) {
  const views = ['monitor', 'logging', 'settings'];
  const activeView = views.includes(view) ? view : 'monitor';
  document.getElementById('monitor-view').hidden = activeView !== 'monitor';
  document.getElementById('logging-view').hidden = activeView !== 'logging';
  document.getElementById('settings-view').hidden = activeView !== 'settings';
  document.querySelector('main').classList.toggle('settings-shell', activeView !== 'monitor');
  document.querySelectorAll('.site-nav [data-view]').forEach(link => {
    const active = link.dataset.view === activeView;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  if (activeView === 'monitor') drawChart(history, chartWindowSeconds);
  if (activeView === 'settings' && client.connected) {
    refreshSettings().catch(error => setConnectionStatus(error.message));
  }
}

function getViewFromHash() {
  const view = location.hash.slice(1);
  return ['monitor', 'logging', 'settings'].includes(view) ? view : 'monitor';
}

document.querySelectorAll('[data-view]').forEach(link => {
  link.addEventListener('click', () => {
    const view = link.dataset.view;
    if (location.hash !== `#${view}`) location.hash = view;
    else setView(view);
  });
});
window.addEventListener('hashchange', () => setView(getViewFromHash()));
setView(getViewFromHash());

function downloadCSV() {
  const csv = logRows.map(r => r.join(',')).join('\r\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  a.download = 'ina226_log.csv';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function formatElapsed(milliseconds) {
  const totalSeconds = Math.floor(milliseconds / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

function formatByteSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function showLogMessage(message, state = 'info') {
  const element = document.getElementById('log-message');
  element.textContent = message;
  element.dataset.state = state;
  element.hidden = !message;
}

function showEmptyLogTable(message = 'No samples recorded yet.') {
  const row = document.createElement('tr');
  row.className = 'logging-empty';
  const cell = document.createElement('td');
  cell.colSpan = 5;
  cell.textContent = message;
  row.append(cell);
  loggingTableBody.replaceChildren(row);
}

function appendLoggingTableRow(row) {
  loggingTableBody.querySelector('.logging-empty')?.remove();
  const tableRow = document.createElement('tr');
  for (const value of [row[0], row[1], row[2], row[3], row[8]]) {
    const cell = document.createElement('td');
    cell.textContent = value;
    tableRow.append(cell);
  }
  loggingTableBody.prepend(tableRow);
  while (loggingTableBody.rows.length > LOG_TABLE_ROW_LIMIT) {
    loggingTableBody.deleteRow(loggingTableBody.rows.length - 1);
  }
}

function updateVisibleLogQuality() {
  Array.from(loggingTableBody.rows).forEach((row, index) => {
    if (!row.classList.contains('logging-empty')) {
      row.cells[4].textContent = logRows[logRows.length - 1 - index][8];
    }
  });
}

function updateLoggingUI(now = Date.now()) {
  if (isLogging) loggingElapsedMs = now - loggingStartedAt;
  const stateElement = document.getElementById('log-state');
  stateElement.textContent = logState === 'recording' ? 'Recording' : logState === 'stopped' ? 'Stopped' : 'Idle';
  stateElement.dataset.state = logState;
  document.getElementById('log-elapsed').textContent = formatElapsed(loggingElapsedMs);
  document.getElementById('log-row-count').textContent = String(logRows.length - 1);
  document.getElementById('log-csv-size').textContent = formatByteSize(loggingCsvBytes);
  document.getElementById('btn-log-start').disabled =
    isLogging || connectionState !== 'connected' || !streamActive || paused;
  document.getElementById('btn-log-stop').disabled = !isLogging;
  document.getElementById('btn-log-clear').disabled =
    isLogging || (logRows.length <= 1 && logState === 'idle');
  document.getElementById('btn-export').disabled = logRows.length <= 1;
  logIntervalSelect.disabled = isLogging;
  logDurationSelect.disabled = isLogging;
  customDurationInput.disabled = isLogging || logDurationSelect.value !== 'custom';
  customDurationField.hidden = logDurationSelect.value !== 'custom';
}

function selectedDurationLimitMs() {
  if (logDurationSelect.value === 'custom') {
    const seconds = Number(customDurationInput.value);
    if (!customDurationInput.value.trim() || !Number.isFinite(seconds) || seconds < 0.001) return NaN;
    return seconds * 1000;
  }
  const seconds = Number(logDurationSelect.value);
  return seconds > 0 ? seconds * 1000 : null;
}

function checkLoggingDuration(now = Date.now()) {
  if (isLogging && loggingDurationLimitMs !== null && now - loggingStartedAt >= loggingDurationLimitMs) {
    stopLogging('Duration limit reached.');
  } else if (isLogging) {
    updateLoggingUI(now);
  }
}

function shouldLogSample(row) {
  const sampleTime = Date.parse(row[0]);
  const intervalMs = Number(logIntervalSelect.value);
  if (lastLoggedAt === null || intervalMs === 0 || sampleTime - lastLoggedAt >= intervalMs) {
    lastLoggedAt = sampleTime;
    return true;
  }
  return false;
}

function renderLogRow(row) {
  loggingCsvBytes += row.join(',').length + 2;
  appendLoggingTableRow(row);
  if (logRows.length - 1 >= LOG_ROW_LIMIT) {
    stopLogging(`Maximum of ${LOG_ROW_LIMIT.toLocaleString()} rows reached.`);
  }
}

function startLogging() {
  if (isLogging) return;
  if (connectionState !== 'connected' || !streamActive || paused) {
    showLogMessage('Connect the device and resume monitoring before starting a log.', 'error');
    return;
  }
  const durationLimitMs = selectedDurationLimitMs();
  if (Number.isNaN(durationLimitMs)) {
    showLogMessage('Enter a custom duration of at least 0.001 seconds.', 'error');
    return;
  }

  logRows = [LOG_HEADER.slice()];
  loggingCsvBytes = LOG_HEADER.join(',').length + 2;
  showEmptyLogTable();
  loggingElapsedMs = 0;
  loggingStartedAt = Date.now();
  loggingDurationLimitMs = durationLimitMs;
  lastLoggedAt = null;
  logState = 'recording';
  isLogging = true;
  showLogMessage('');
  loggingTimer = setInterval(() => checkLoggingDuration(), 250);
  updateLoggingUI();
}

function stopLogging(message = '') {
  if (!isLogging) return;
  loggingElapsedMs = Date.now() - loggingStartedAt;
  isLogging = false;
  logState = 'stopped';
  lastLoggedAt = null;
  if (loggingTimer !== null) clearInterval(loggingTimer);
  loggingTimer = null;
  if (message) showLogMessage(message);
  updateLoggingUI();
}

function clearLogging() {
  if (isLogging) return;
  logRows = [LOG_HEADER.slice()];
  loggingCsvBytes = LOG_HEADER.join(',').length + 2;
  loggingElapsedMs = 0;
  loggingStartedAt = 0;
  loggingDurationLimitMs = null;
  lastLoggedAt = null;
  logState = 'idle';
  showEmptyLogTable();
  showLogMessage('');
  updateLoggingUI();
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
document.getElementById('btn-connect-logging').addEventListener('click', () => client.connect());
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
document.getElementById('btn-log-start').addEventListener('click', startLogging);
document.getElementById('btn-log-stop').addEventListener('click', () => stopLogging());
document.getElementById('btn-log-clear').addEventListener('click', clearLogging);
logIntervalSelect.addEventListener('change', updateLoggingUI);
logDurationSelect.addEventListener('change', updateLoggingUI);
document.getElementById('avg-sel').addEventListener('change', event => setAvg(event.target.value));
chartWindowSelect.addEventListener('change', () => {
  chartWindowSeconds = Number(chartWindowSelect.value);
  drawChart(history, chartWindowSeconds);
});
window.addEventListener('resize', () => drawChart(history, chartWindowSeconds));
window.addEventListener('themechange', () => drawChart(history, chartWindowSeconds));
showEmptyLogTable();
updateLoggingUI();
drawChart(history, chartWindowSeconds);
checkSampleFreshness();
