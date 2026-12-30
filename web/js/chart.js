const CHART_SCALE_MODE = "split";

const PAD_LEFT = 56;
const PAD_RIGHT = 64;
const PAD_TOP = 12;
const PAD_BOTTOM = 28;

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

function xPixel(t, startTime, endTime, leftPx, rightPx) {
  if (endTime <= startTime) return leftPx;
  return leftPx + ((t - startTime) / (endTime - startTime)) * (rightPx - leftPx);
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

function drawYAxisLeft(ctx, lo, hi, plotL, plotR, topPx, botPx, color, title, gridColor) {
  const span = hi - lo;
  if (span <= 0) return;
  const step  = niceStep(span, 5);
  const first = Math.ceil(lo / step) * step;
  const dec   = Math.max(0, -Math.floor(Math.log10(step)));
  ctx.font = '13px Consolas, monospace';
  ctx.textBaseline = 'middle';
  ctx.textAlign    = 'right';
  for (let t = first; t <= hi + 1e-12; t += step) {
    const y = yPixel(t, lo, hi, topPx, botPx);
    ctx.strokeStyle = gridColor;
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

function drawYAxisRight(ctx, lo, hi, plotL, plotR, topPx, botPx, color, title, gridColor) {
  const span = hi - lo;
  if (span <= 0) return;
  const step  = niceStep(span, 5);
  const first = Math.ceil(lo / step) * step;
  const dec   = Math.max(0, -Math.floor(Math.log10(step)));
  ctx.font = '13px Consolas, monospace';
  ctx.textBaseline = 'middle';
  ctx.textAlign    = 'left';
  for (let t = first; t <= hi + 1e-12; t += step) {
    const y = yPixel(t, lo, hi, topPx, botPx);
    ctx.strokeStyle = gridColor;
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

function drawXAxis(ctx, ts, plotL, plotR, topPx, botPx, axisColor, borderColor) {
  if (ts.length < 2) return;
  const span = (ts[ts.length - 1] - ts[0]) / 1000;
  if (span <= 0) return;
  const step  = niceStep(span, 6);
  ctx.font = '13px Consolas, monospace';
  ctx.fillStyle    = axisColor;
  ctx.textAlign    = 'center';
  ctx.textBaseline = 'top';
  for (let t = 0; t <= span + 1e-12; t += step) {
    const x = plotL + (t / span) * (plotR - plotL);
    ctx.strokeStyle = borderColor;
    ctx.beginPath(); ctx.moveTo(x, botPx); ctx.lineTo(x, botPx + 4); ctx.stroke();
    const dec = step >= 1 ? 0 : Math.max(0, -Math.floor(Math.log10(step)));
    ctx.fillText(t.toFixed(dec) + 's', x, botPx + 6);
  }
  ctx.fillStyle = axisColor;
  ctx.textAlign = 'right';
  ctx.fillText('time (s, relative)', plotR, botPx + 18);
}

function drawSeriesLine(ctx, records, key, lo, hi, startTime, endTime, plotL, plotR, topPx, botPx, color) {
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  const n = records.length;
  for (let i = 0; i < n; i++) {
    const x = xPixel(records[i].t, startTime, endTime, plotL, plotR);
    const y = yPixel(records[i][key], lo, hi, topPx, botPx);
    if (i === 0 || records[i].gapBefore) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();
}

function firstIndexAtOrAfter(history, cutoff) {
  let low = 0;
  let high = history.length;
  while (low < high) {
    const middle = Math.floor((low + high) / 2);
    if (history[middle].t < cutoff) low = middle + 1;
    else high = middle;
  }
  return low;
}

export function selectVisibleHistory(history, windowSeconds) {
  if (history.length < 2) return history;
  const cutoff = history[history.length - 1].t - windowSeconds * 1000;
  const firstVisible = firstIndexAtOrAfter(history, cutoff);
  return firstVisible ? history.slice(firstVisible) : history;
}

export function trimHistoryToWindow(history, windowMs) {
  if (history.length < 2) return history;
  const cutoff = history[history.length - 1].t - windowMs;
  const low = firstIndexAtOrAfter(history, cutoff);
  return low ? history.slice(low) : history;
}

export function drawChart(history, windowSeconds = 15) {
  const canvas = document.getElementById('chart');
  const bounds = canvas.getBoundingClientRect();
  const pixelRatio = window.devicePixelRatio || 1;
  const W = Math.max(1, bounds.width);
  const H = Math.max(1, bounds.height);
  const backingWidth = Math.round(W * pixelRatio);
  const backingHeight = Math.round(H * pixelRatio);
  if (canvas.width !== backingWidth || canvas.height !== backingHeight) {
    canvas.width = backingWidth;
    canvas.height = backingHeight;
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const chartStyle = getComputedStyle(document.documentElement);
  const gridColor = chartStyle.getPropertyValue('--chart-grid').trim();
  const axisColor = chartStyle.getPropertyValue('--chart-axis').trim();
  const borderColor = chartStyle.getPropertyValue('--chart-border').trim();
  const voltageColor = chartStyle.getPropertyValue('--chart-voltage').trim();
  const currentColor = chartStyle.getPropertyValue('--chart-current').trim();

  const plotL = PAD_LEFT;
  const plotR = W - PAD_RIGHT;
  const topPx = PAD_TOP;
  const botPx = H - PAD_BOTTOM;

  const visibleHistory = selectVisibleHistory(history, windowSeconds);
  if (visibleHistory.length < 2) {
    ctx.fillStyle = axisColor;
    ctx.font = '13px Consolas, monospace';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('waiting for samples...', W / 2, H / 2);
    return;
  }

  const ts    = visibleHistory.map(d => d.t);
  const vVals = visibleHistory.map(d => d.v);
  const iVals = visibleHistory.map(d => d.i);
  const vRange = seriesRange(vVals);
  const iRange = seriesRange(iVals);

  document.getElementById('v-legend').textContent = `Voltage [${vRange.dataMin.toFixed(2)} … ${vRange.dataMax.toFixed(2)}] V`;
  document.getElementById('i-legend').textContent = `Current [${iRange.dataMin.toFixed(2)} … ${iRange.dataMax.toFixed(2)}] mA`;

  if (CHART_SCALE_MODE === "split") {
    drawYAxisLeft (ctx, vRange.lo, vRange.hi, plotL, plotR, topPx, botPx, voltageColor, 'Voltage (V)', gridColor);
    drawYAxisRight(ctx, iRange.lo, iRange.hi, plotL, plotR, topPx, botPx, currentColor, 'Current (mA)', gridColor);
    drawSeriesLine(ctx, visibleHistory, 'v', vRange.lo, vRange.hi, ts[0], ts[ts.length - 1], plotL, plotR, topPx, botPx, voltageColor);
    drawSeriesLine(ctx, visibleHistory, 'i', iRange.lo, iRange.hi, ts[0], ts[ts.length - 1], plotL, plotR, topPx, botPx, currentColor);
  } else {
    const lo = Math.min(vRange.lo, iRange.lo);
    const hi = Math.max(vRange.hi, iRange.hi);
    drawYAxisLeft(ctx, lo, hi, plotL, plotR, topPx, botPx, axisColor, 'V (V) / I (mA)', gridColor);
    drawSeriesLine(ctx, visibleHistory, 'v', lo, hi, ts[0], ts[ts.length - 1], plotL, plotR, topPx, botPx, voltageColor);
    drawSeriesLine(ctx, visibleHistory, 'i', lo, hi, ts[0], ts[ts.length - 1], plotL, plotR, topPx, botPx, currentColor);
  }

  const zLo = CHART_SCALE_MODE === "split" ? vRange.lo : Math.min(vRange.lo, iRange.lo);
  const zHi = CHART_SCALE_MODE === "split" ? vRange.hi : Math.max(vRange.hi, iRange.hi);
  if (zLo <= 0 && zHi >= 0) {
    const y0 = yPixel(0, zLo, zHi, topPx, botPx);
    ctx.strokeStyle = axisColor;
    ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(plotL, y0); ctx.lineTo(plotR, y0); ctx.stroke();
    ctx.setLineDash([]);
  }

  drawXAxis(ctx, ts, plotL, plotR, topPx, botPx, axisColor, borderColor);

  ctx.strokeStyle = borderColor;
  ctx.lineWidth = 1;
  ctx.strokeRect(plotL, topPx, plotR - plotL, botPx - topPx);
}
