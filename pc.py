import asyncio
import json
from urllib.parse import parse_qs, urlsplit

from bleak import BleakScanner, BleakClient

DEVICE_NAME = "INA226-SCPI"
TCP_HOST = "127.0.0.1"
SCPI_PORT = 5025
WEB_PORT = 8080

NUS_RX_UUID = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
NUS_TX_UUID = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"

ble_lock = asyncio.Lock()
active_ble_client = None

# =========================================================================
# === EDIT 1: CALIBRATION + DEADBAND ======================================
# =========================================================================
# Voltage: base unit is volts.  V_GAIN = ref_V / reported_V
V_GAIN   = 1.0000
V_OFFSET = 0.0420
V_ZERO_DEADBAND = 0.001      # V   — |v| < this snaps to exactly 0

# Current: base unit is milliamps.  I_GAIN = ref_mA / reported_mA
I_GAIN   = 3.1
I_OFFSET = 0             # mA  — subtract your zero-current reading
I_ZERO_DEADBAND = 5       # mA  — |i| < this snaps to exactly 0

# Power: usually derived from V*I after calibration.
P_GAIN   = 1.0000
P_OFFSET = 0.000
P_ZERO_DEADBAND = 0.005       # mW
CALCULATE_POWER_FROM_VI = True
# =========================================================================


def calibrate(v: float, i: float, p: float):
    v_cal = v * V_GAIN + V_OFFSET
    if abs(v_cal) < V_ZERO_DEADBAND:
        v_cal = 0.0
    i_cal = i * I_GAIN + I_OFFSET
    if abs(i_cal) < I_ZERO_DEADBAND:
        i_cal = 0.0
    if CALCULATE_POWER_FROM_VI:
        p_cal = v_cal * i_cal
    else:
        p_cal = p * P_GAIN + P_OFFSET
        if abs(p_cal) < P_ZERO_DEADBAND:
            p_cal = 0.0
    return v_cal, i_cal, p_cal


# =========================================================================
# === 4.5-DIGIT AUTO-RANGING FORMATTER ====================================
# =========================================================================
_V_RANGES = [
    (2.4999e-3, "mV", 1e3),
    (24.999e-3, "mV", 1e3),
    (249.99e-3, "mV", 1e3),
    (2.4999,    "V",  1.0),
    (24.999,    "V",  1.0),
    (249.99,    "V",  1.0),
    (2499.9,    "V",  1.0),
]
_I_RANGES = [
    (999.99e-3, "mA", 1e3),
    (9.9999,    "A",  1.0),
    (99.999,    "A",  1.0),
]
_P_RANGES = [
    (1.9999e-3, "mW", 1e3),
    (19.999e-3, "mW", 1e3),
    (199.99e-3, "mW", 1e3),
    (1.9999,    "W",  1.0),
    (19.999,    "W",  1.0),
    (199.99,    "W",  1.0),
]
_V_DECIMALS = [2, 1, 0, 4, 3, 2, 1]
_I_DECIMALS = [1, 3, 2]
_P_DECIMALS = [2, 1, 0, 4, 3, 2]


def _auto_range(value_base, ranges, decimals):
    sign = "-" if value_base < 0 else ""
    a = abs(value_base)
    chosen = None
    for idx, (fs, prefix, scale) in enumerate(ranges):
        if a <= fs:
            chosen = (idx, prefix, scale)
            break
    overrange = chosen is None
    if chosen is None:
        idx = len(ranges) - 1
        _, prefix, scale = ranges[idx]
    else:
        idx, prefix, scale = chosen
    shown = a * scale
    text = f"{sign}{shown:.{decimals[idx]}f} {prefix}"
    if overrange:
        text = "OL " + text
    return text, prefix, shown


def format_voltage(v_volts):
    return _auto_range(v_volts, _V_RANGES, _V_DECIMALS)

def format_current(i_mA):
    return _auto_range(i_mA / 1000.0, _I_RANGES, _I_DECIMALS)

def format_power(p_mW):
    return _auto_range(p_mW / 1000.0, _P_RANGES, _P_DECIMALS)


# =========================================================================

HTML_DASHBOARD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>INA226 Wireless Bench PSU</title>
<style>
  body { font-family: 'Segoe UI', system-ui, sans-serif; background: #121417; color: #e6edf3; margin: 0; padding: 20px; }
  .header { display: flex; justify-content: space-between; align-items: center; max-width: 960px; margin: 0 auto 20px; }
  .badge { padding: 5px 12px; border-radius: 20px; font-size: 13px; font-weight: 600; background: #21262d; }
  .ok { color: #3fb950; border: 1px solid #3fb950; }
  .err { color: #f85149; border: 1px solid #f85149; }
  .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; max-width: 960px; margin: 0 auto 20px; }
  .card { background: #161b22; border: 1px solid #30363d; border-radius: 10px; padding: 18px; }
  .label { font-size: 13px; color: #8b949e; text-transform: uppercase; letter-spacing: 1px; }
  .val { font-size: 44px; font-weight: 700; font-family: 'Consolas', monospace; margin: 8px 0; white-space: nowrap; }
  .v-color { color: #58a6ff; }
  .i-color { color: #f0883e; }
  .p-color { color: #3fb950; }
  .sub { font-size: 15px; color: #8b949e; font-family: 'Consolas', monospace; line-height: 1.5; }
  .chart-box { max-width: 960px; margin: 0 auto 20px; background: #161b22; border: 1px solid #30363d; border-radius: 10px; padding: 16px; }
  canvas { width: 100%; height: 260px; display: block; }
  .legend { display: flex; gap: 14px; font-size: 12px; color: #8b949e; margin-bottom: 8px; align-items: center; flex-wrap: wrap; }
  .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 5px; vertical-align: middle; }
  .controls { max-width: 960px; margin: 0 auto; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  button, select { background: #21262d; color: #e6edf3; border: 1px solid #30363d; padding: 8px 14px; border-radius: 6px; cursor: pointer; font-size: 14px; }
  button:hover { background: #30363d; }
</style>
</head>
<body>
  <div class="header">
    <div>
      <h2 style="margin:0;">INA226 Wireless Bench PSU</h2>
      <small id="idn" style="color:#8b949e;">SCPI over BLE (TCP :5025 | Web :8080)</small>
    </div>
    <span id="status" class="badge err">Disconnected</span>
  </div>

  <div class="grid">
    <div class="card">
      <div class="label">Bus Voltage</div>
      <div class="val v-color" id="v-val">0.0000 mV</div>
      <div class="sub" id="v-stats">Min: -- | Max: -- | Avg: -- | P-P: --</div>
    </div>
    <div class="card">
      <div class="label">Current</div>
      <div class="val i-color" id="i-val">0.0000 mA</div>
      <div class="sub" id="i-stats">Min: -- | Max: -- | Avg: -- | P-P: --</div>
    </div>
    <div class="card">
      <div class="label">Power</div>
      <div class="val p-color" id="p-val">0.0000 mW</div>
      <div class="sub" id="p-stats">Min: -- | Max: -- | Avg: -- | P-P: --</div>
    </div>
  </div>

  <div class="chart-box">
    <div class="legend">
      <span><span class="dot" style="background:#58a6ff;"></span><span id="v-legend">Voltage</span></span>
      <span><span class="dot" style="background:#f0883e;"></span><span id="i-legend">Current</span></span>
      <span style="margin-left:auto;">Y-axis: bottom = min (0 unless negative), top = auto</span>
    </div>
    <canvas id="chart" width="920" height="260"></canvas>
  </div>

  <div class="controls">
    <button onclick="togglePause()" id="btn-pause">Pause</button>
    <button onclick="resetStats()">Reset Min/Max</button>
    <button onclick="downloadCSV()">Export CSV</button>
    <label style="margin-left:auto; font-size:13px; color:#8b949e;">Hardware Avg:
      <select id="avg-sel" onchange="setAvg(this.value)">
        <option value="1">1x (Fastest)</option>
        <option value="16">16x</option>
        <option value="64" selected>64x (Default)</option>
        <option value="256">256x</option>
      </select>
    </label>
  </div>

<script>
const CHART_SCALE_MODE = "split";

const PAD_LEFT  = 56;
const PAD_RIGHT = 64;
const PAD_TOP   = 12;
const PAD_BOTTOM = 28;

let paused = false;
let history = [];
let logRows = [["Timestamp","Voltage_V","Current_mA","Power_mW","V_display","I_display","P_display"]];
let stats = {
  vMin: Infinity, vMax: -Infinity, vSum: 0,
  iMin: Infinity, iMax: -Infinity, iSum: 0,
  pMin: Infinity, pMax: -Infinity, pSum: 0,
  n: 0
};

function togglePause() {
  paused = !paused;
  document.getElementById('btn-pause').innerText = paused ? 'Resume' : 'Pause';
}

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

async function setAvg(n) {
  await fetch('/scpi?cmd=' + encodeURIComponent('CONF:AVG ' + n));
}

function downloadCSV() {
  const csv = logRows.map(r => r.join(',')).join('\\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  a.download = 'ina226_log.csv';
  a.click();
}

function niceStep(span, targetTicks) {
  if (span <= 0) return 1;
  const raw = span / targetTicks;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const norm = raw / mag;
  let nice;
  if (norm <= 1) nice = 1;
  else if (norm <= 2) nice = 2;
  else if (norm <= 5) nice = 5;
  else nice = 10;
  return nice * mag;
}

function yPixel(val, lo, hi, topPx, botPx) {
  const span = hi - lo;
  if (span <= 0) return botPx;
  return botPx - ((val - lo) / span) * (botPx - topPx);
}

function xPixel(idx, n, leftPx, rightPx) {
  if (n <= 1) return leftPx;
  return leftPx + (idx / (n - 1)) * (rightPx - leftPx);
}

function seriesRange(vals) {
  let dMin = 0, dMax = 0;
  for (const v of vals) {
    if (v < dMin) dMin = v;
    if (v > dMax) dMax = v;
  }
  if (dMax - dMin < 1e-9) { dMax = dMin + 1; }
  const hi = dMax + (dMax - dMin) * 0.08;
  const lo = dMin - (dMax - dMin) * 0.08;
  return { lo, hi, dataMin: dMin, dataMax: dMax };
}

function drawYAxisLeft(ctx, lo, hi, plotL, plotR, topPx, botPx, color, title) {
  const span = hi - lo;
  if (span <= 0) return;
  const step  = niceStep(span, 5);
  const first = Math.ceil(lo / step) * step;
  const dec   = Math.max(0, -Math.floor(Math.log10(step)));
  ctx.font = '12px Consolas, monospace';
  ctx.textBaseline = 'middle';
  ctx.textAlign    = 'right';
  for (let t = first; t <= hi + 1e-12; t += step) {
    const y = yPixel(t, lo, hi, topPx, botPx);
    ctx.strokeStyle = 'rgba(88,166,255,0.10)';
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(plotL, y); ctx.lineTo(plotR, y); ctx.stroke();
    ctx.fillStyle = color;
    ctx.fillText(t.toFixed(dec), plotL - 6, y);
  }
  ctx.save();
  ctx.translate(12, (topPx + botPx) / 2);
  ctx.rotate(-Math.PI / 2);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = color;
  ctx.fillText(title, 0, 0);
  ctx.restore();
}

function drawYAxisRight(ctx, lo, hi, plotL, plotR, topPx, botPx, color, title) {
  const span = hi - lo;
  if (span <= 0) return;
  const step  = niceStep(span, 5);
  const first = Math.ceil(lo / step) * step;
  const dec   = Math.max(0, -Math.floor(Math.log10(step)));
  ctx.font = '12px Consolas, monospace';
  ctx.textBaseline = 'middle';
  ctx.textAlign    = 'left';
  for (let t = first; t <= hi + 1e-12; t += step) {
    const y = yPixel(t, lo, hi, topPx, botPx);
    ctx.strokeStyle = 'rgba(240,136,62,0.10)';
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(plotL, y); ctx.lineTo(plotR, y); ctx.stroke();
    ctx.fillStyle = color;
    ctx.fillText(t.toFixed(dec), plotR + 6, y);
  }
  ctx.save();
  ctx.translate(plotR + PAD_RIGHT - 10, (topPx + botPx) / 2);
  ctx.rotate(Math.PI / 2);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = color;
  ctx.fillText(title, 0, 0);
  ctx.restore();
}

function drawXAxis(ctx, ts, plotL, plotR, topPx, botPx) {
  if (ts.length < 2) return;
  const span = (ts[ts.length - 1] - ts[0]) / 1000;
  if (span <= 0) return;
  const step  = niceStep(span, 6);
  ctx.font = '12px Consolas, monospace';
  ctx.fillStyle    = '#8b949e';
  ctx.textAlign    = 'center';
  ctx.textBaseline = 'top';
  for (let t = 0; t <= span + 1e-12; t += step) {
    const x = plotL + (t / span) * (plotR - plotL);
    ctx.strokeStyle = '#30363d';
    ctx.beginPath(); ctx.moveTo(x, botPx); ctx.lineTo(x, botPx + 4); ctx.stroke();
    const dec = step >= 1 ? 0 : Math.max(0, -Math.floor(Math.log10(step)));
    ctx.fillText(t.toFixed(dec) + 's', x, botPx + 6);
  }
  ctx.fillStyle = '#8b949e';
  ctx.textAlign = 'right';
  ctx.fillText('time (s, relative)', plotR, botPx + 18);
}

function drawSeriesLine(ctx, vals, lo, hi, plotL, plotR, topPx, botPx, color) {
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  const n = vals.length;
  for (let i = 0; i < n; i++) {
    const x = xPixel(i, n, plotL, plotR);
    const y = yPixel(vals[i], lo, hi, topPx, botPx);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();
}

function drawChart() {
  const canvas = document.getElementById('chart');
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  const plotL = PAD_LEFT;
  const plotR = W - PAD_RIGHT;
  const topPx = PAD_TOP;
  const botPx = H - PAD_BOTTOM;

  if (history.length < 2) {
    ctx.fillStyle = '#8b949e';
    ctx.font = '12px Consolas, monospace';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('waiting for samples...', W / 2, H / 2);
    return;
  }

  const ts    = history.map(d => d.t);
  const vVals = history.map(d => d.v);
  const iVals = history.map(d => d.i);
  const vRange = seriesRange(vVals);
  const iRange = seriesRange(iVals);

  document.getElementById('v-legend').textContent = `Voltage [${vRange.dataMin.toFixed(2)} … ${vRange.dataMax.toFixed(2)}] V`;
  document.getElementById('i-legend').textContent = `Current [${iRange.dataMin.toFixed(2)} … ${iRange.dataMax.toFixed(2)}] mA`;

  if (CHART_SCALE_MODE === "split") {
    drawYAxisLeft (ctx, vRange.lo, vRange.hi, plotL, plotR, topPx, botPx, '#58a6ff', 'Voltage (V)');
    drawYAxisRight(ctx, iRange.lo, iRange.hi, plotL, plotR, topPx, botPx, '#f0883e', 'Current (mA)');
    drawSeriesLine(ctx, vVals, vRange.lo, vRange.hi, plotL, plotR, topPx, botPx, '#58a6ff');
    drawSeriesLine(ctx, iVals, iRange.lo, iRange.hi, plotL, plotR, topPx, botPx, '#f0883e');
  } else {
    const lo = Math.min(vRange.lo, iRange.lo);
    const hi = Math.max(vRange.hi, iRange.hi);
    drawYAxisLeft(ctx, lo, hi, plotL, plotR, topPx, botPx, '#c9d1d9', 'V (V) / I (mA)');
    drawSeriesLine(ctx, vVals, lo, hi, plotL, plotR, topPx, botPx, '#58a6ff');
    drawSeriesLine(ctx, iVals, lo, hi, plotL, plotR, topPx, botPx, '#f0883e');
  }

  const zLo = CHART_SCALE_MODE === "split" ? vRange.lo : Math.min(vRange.lo, iRange.lo);
  const zHi = CHART_SCALE_MODE === "split" ? vRange.hi : Math.max(vRange.hi, iRange.hi);
  if (zLo <= 0 && zHi >= 0) {
    const y0 = yPixel(0, zLo, zHi, topPx, botPx);
    ctx.strokeStyle = '#484f58';
    ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(plotL, y0); ctx.lineTo(plotR, y0); ctx.stroke();
    ctx.setLineDash([]);
  }

  drawXAxis(ctx, ts, plotL, plotR, topPx, botPx);

  ctx.strokeStyle = '#30363d';
  ctx.lineWidth = 1;
  ctx.strokeRect(plotL, topPx, plotR - plotL, botPx - topPx);
}

async function poll() {
  if (!paused) {
    try {
      const res = await fetch('/api/data');
      const d = await res.json();
      const st = document.getElementById('status');
      if (d.connected) {
        st.innerText = 'BLE Connected';
        st.className = 'badge ok';

        document.getElementById('v-val').innerText = d.v_display;
        document.getElementById('i-val').innerText = d.i_display;
        document.getElementById('p-val').innerText = d.p_display;

        const v = d.v, i = d.i, p = d.p;

        stats.vMin = Math.min(stats.vMin, v); stats.vMax = Math.max(stats.vMax, v); stats.vSum += v;
        stats.iMin = Math.min(stats.iMin, i); stats.iMax = Math.max(stats.iMax, i); stats.iSum += i;
        stats.pMin = Math.min(stats.pMin, p); stats.pMax = Math.max(stats.pMax, p); stats.pSum += p;
        stats.n   += 1;

        const vP2P = stats.vMax - stats.vMin;
        const iP2P = stats.iMax - stats.iMin;
        const pP2P = stats.pMax - stats.pMin;

        const vAvg = stats.vSum / stats.n;
        const iAvg = stats.iSum / stats.n;
        const pAvg = stats.pSum / stats.n;

        document.getElementById('v-stats').innerHTML =
          `Min: ${fmtV(stats.vMin)} | Max: ${fmtV(stats.vMax)}<br>` +
          `Avg: ${fmtV(vAvg)} | P-P: ${fmtV(vP2P)}`;
        document.getElementById('i-stats').innerHTML =
          `Min: ${fmtI(stats.iMin)} | Max: ${fmtI(stats.iMax)}<br>` +
          `Avg: ${fmtI(iAvg)} | P-P: ${fmtI(iP2P)}`;
        document.getElementById('p-stats').innerHTML =
          `Min: ${fmtP(stats.pMin)} | Max: ${fmtP(stats.pMax)}<br>` +
          `Avg: ${fmtP(pAvg)} | P-P: ${fmtP(pP2P)}`;

        history.push({ t: Date.now(), v, i, p });
        if (history.length > 120) history.shift();
        logRows.push([
          new Date().toISOString(),
          v.toFixed(6), i.toFixed(6), p.toFixed(6),
          d.v_display, d.i_display, d.p_display
        ]);
        drawChart();
      } else {
        st.innerText = 'Scanning BLE...';
        st.className = 'badge err';
      }
    } catch (e) {
      document.getElementById('status').innerText = 'Bridge Offline';
      document.getElementById('status').className = 'badge err';
    }
  }
  setTimeout(poll, 250);
}

const V_RANGES = [[1.9999e-3,"mV",1e3],[19.999e-3,"mV",1e3],[199.99e-3,"mV",1e3],
                  [1.9999,"V",1],[19.999,"V",1],[199.99,"V",1],[1999.9,"V",1]];
const I_RANGES = [[199.99e-3,"mA",1e3],
                  [1.9999,"A",1],[19.999,"A",1]];
const P_RANGES = [[1.9999e-3,"mW",1e3],[19.999e-3,"mW",1e3],[199.99e-3,"mW",1e3],
                  [1.9999,"W",1],[19.999,"W",1],[199.99,"W",1]];

const V_DEC = [2, 1, 0, 4, 3, 2, 1]
const I_DEC = [1, 3, 2]
const P_DEC = [2, 1, 0, 3, 2, 1]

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

poll();
</script>
</body>
</html>
"""


async def query_ble(cmd: bytes) -> bytes:
    global active_ble_client
    client = active_ble_client
    if client is None or not client.is_connected:
        return b"ERR:BLE_DISCONNECTED\n"
    async with ble_lock:
        try:
            previous = await client.read_gatt_char(NUS_TX_UUID)
            previous_seq = previous[0] if previous else 0
            for offset in range(0, len(cmd), 20):
                await client.write_gatt_char(
                    NUS_RX_UUID, cmd[offset:offset + 20], response=False
                )
            for _ in range(150):
                await asyncio.sleep(0.01)
                raw = await client.read_gatt_char(NUS_TX_UUID)
                if raw and raw[0] != previous_seq:
                    return bytes(raw[1:])
            return b"ERR:TIMEOUT\n"
        except Exception as exc:
            return f"ERR:{exc}\n".encode("utf-8", "replace")


async def handle_scpi_client(reader, writer):
    address = writer.get_extra_info("peername")
    print(f"[SCPI] Client connected: {address}")
    try:
        while True:
            line = await reader.readline()
            if not line:
                break
            reply = await query_ble(line.strip() + b"\n")
            writer.write(reply)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        print(f"[SCPI] Client disconnected: {address}")


def http_response(body: bytes, content_type: str) -> bytes:
    header = (
        "HTTP/1.1 200 OK\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Cache-Control: no-store\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii")
    return header + body


async def handle_web_client(reader, writer):
    try:
        request_line = await reader.readline()
        if not request_line:
            return
        while True:
            header_line = await reader.readline()
            if not header_line or header_line == b"\r\n":
                break
        parts = request_line.decode("utf-8", "ignore").split()
        path = urlsplit(parts[1]).path if len(parts) > 1 else "/"
        query = parse_qs(urlsplit(parts[1]).query) if len(parts) > 1 else {}

        if path == "/api/data":
            raw = (await query_ble(b"MEAS:ALL?\n")).decode("utf-8", "replace").strip()
            fields = [f.strip() for f in raw.split(",")]
            if len(fields) == 3 and not raw.startswith("ERR"):
                try:
                    v_raw = float(fields[0]); i_raw = float(fields[1]); p_raw = float(fields[2])
                except ValueError:
                    v_raw = i_raw = p_raw = 0.0
                v, i, p = calibrate(v_raw, i_raw, p_raw)
                v_disp, _, _ = format_voltage(v)
                i_disp, _, _ = format_current(i)
                p_disp, _, _ = format_power(p)
                body = json.dumps({
                    "connected": True, "v": v, "i": i, "p": p,
                    "v_display": v_disp, "i_display": i_disp, "p_display": p_disp,
                }).encode("utf-8")
            else:
                body = json.dumps({"connected": False, "err": raw or "No response"}).encode("utf-8")
            response = http_response(body, "application/json; charset=utf-8")
        elif path == "/scpi":
            command = query.get("cmd", [""])[0].strip()
            reply = (b"ERR:EMPTY_COMMAND\n" if not command
                     else await query_ble((command + "\n").encode("utf-8")))
            response = http_response(reply, "text/plain; charset=utf-8")
        elif path in ("/", "/index.html"):
            response = http_response(HTML_DASHBOARD.encode("utf-8"), "text/html; charset=utf-8")
        else:
            response = b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        writer.write(response)
        await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    except Exception as exc:
        print(f"[WEB] Request error: {exc}")
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


async def ble_worker():
    """Continuously scan for and reconnect to the INA226 BLE device."""
    global active_ble_client

    while True:
        print(f"[BLE] Scanning for '{DEVICE_NAME}'...")
        try:
            device = await BleakScanner.find_device_by_name(
                DEVICE_NAME, timeout=10.0
            )
            if device is None:
                print("[BLE] Device not found; scanning again.")
                await asyncio.sleep(2)
                continue

            print(f"[BLE] Found {device.name} ({device.address}). Connecting...")
            async with BleakClient(device, pair=True) as client:
                print("[BLE] Connected and paired.")
                active_ble_client = client

                await client.start_notify(NUS_TX_UUID, lambda _sender, _data: None)

                while client.is_connected:
                    await asyncio.sleep(1)

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[BLE] Error: {exc}")

        finally:
            active_ble_client = None

        print("[BLE] Disconnected. Retrying in 2 seconds...")
        await asyncio.sleep(2)


async def main():
    scpi_server = await asyncio.start_server(
        handle_scpi_client, TCP_HOST, SCPI_PORT
    )
    web_server = await asyncio.start_server(
        handle_web_client, TCP_HOST, WEB_PORT
    )

    print(f"[SCPI] TCP server listening at {TCP_HOST}:{SCPI_PORT}")
    print(f"[WEB] Dashboard: http://{TCP_HOST}:{WEB_PORT}")

    async with scpi_server, web_server:
        await asyncio.gather(
            ble_worker(),
            scpi_server.serve_forever(),
            web_server.serve_forever(),
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")