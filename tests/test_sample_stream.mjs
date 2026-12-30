import assert from 'node:assert/strict';
import test from 'node:test';
import {
  annotateSampleGaps,
  detectSampleGap,
  parseSampleBatch
} from '../web/js/sample_stream.js';

test('parses sequenced samples, wraparound, and overflow flags', () => {
  const buffer = new ArrayBuffer(20);
  const view = new DataView(buffer);
  view.setUint16(0, 0xffff, true);
  view.setFloat32(2, 12.5, true);
  view.setFloat32(6, 250, true);
  view.setUint16(10, 0, true);
  view.setFloat32(12, 12.75, true);
  view.setFloat32(16, 275, true);

  const batch = parseSampleBatch(new DataView(buffer));
  assert.equal(batch.overflow, true);
  assert.deepEqual(batch.samples.map(sample => sample.sequence), [0x7fff, 0]);
  assert.equal(batch.samples[0].voltage, 12.5);
  assert.equal(batch.samples[1].current, 275);
});

test('detects missing samples across sequence wraparound', () => {
  assert.deepEqual(detectSampleGap(0x7ffe, 0), {
    missing: 1,
    overflow: false,
    gap: true
  });
  assert.deepEqual(detectSampleGap(0x7fff, 0), {
    missing: 0,
    overflow: false,
    gap: false
  });
  assert.equal(detectSampleGap(null, 12, true).gap, true);
});

test('parses sequence gaps within a batch', () => {
  const buffer = new ArrayBuffer(20);
  const view = new DataView(buffer);
  view.setUint16(0, 10, true);
  view.setUint16(10, 12, true);
  const batch = parseSampleBatch(view);

  assert.deepEqual(batch.samples.map(sample => sample.sequence), [10, 12]);
  assert.equal(detectSampleGap(10, batch.samples[1].sequence).missing, 1);
  const annotated = annotateSampleGaps(batch.samples, 9);
  assert.deepEqual(annotated.samples.map(sample => sample.gapBefore), [false, true]);
  assert.equal(annotated.missing, 1);
});

test('rejects invalid sample payload lengths and non-finite values', () => {
  const short = new Uint8Array(8);
  const nonFinite = new ArrayBuffer(10);
  const view = new DataView(nonFinite);
  view.setFloat32(2, Number.NaN, true);
  for (const bytes of [
    short,
    new Uint8Array(nonFinite)
  ]) {
    assert.throws(() => parseSampleBatch(new DataView(bytes.buffer)), /invalid length|non-finite/);
  }
});
