const SAMPLE_BYTES = 10;
const SEQUENCE_MASK = 0x7fff;
const OVERFLOW_FLAG = 0x8000;

export function parseSampleBatch(value) {
  const view = value instanceof DataView
    ? value
    : new DataView(value.buffer, value.byteOffset, value.byteLength);
  if (view.byteLength === 0 || view.byteLength % SAMPLE_BYTES) {
    throw new Error('Sample notification has an invalid length');
  }

  const samples = [];
  let overflow = false;
  for (let offset = 0; offset < view.byteLength; offset += SAMPLE_BYTES) {
    const sequenceWord = view.getUint16(offset, true);
    if (offset === 0) overflow = (sequenceWord & OVERFLOW_FLAG) !== 0;
    const voltage = view.getFloat32(offset + 2, true);
    const current = view.getFloat32(offset + 6, true);
    if (!Number.isFinite(voltage) || !Number.isFinite(current)) {
      throw new Error('Sample notification contains a non-finite reading');
    }
    samples.push({
      sequence: sequenceWord & SEQUENCE_MASK,
      voltage,
      current
    });
  }

  return { samples, overflow };
}

export function detectSampleGap(lastSequence, firstSequence, overflow = false) {
  let missing = 0;
  if (lastSequence !== null) {
    const expected = (lastSequence + 1) & SEQUENCE_MASK;
    const delta = (firstSequence - expected + 0x8000) & SEQUENCE_MASK;
    if (delta > 0 && delta < 0x4000) missing = delta;
  }
  return { missing, overflow, gap: missing > 0 || overflow };
}

export function annotateSampleGaps(samples, lastSequence, overflow = false) {
  let missing = 0;
  let previousSequence = lastSequence;
  const annotated = samples.map(sample => {
    const gap = detectSampleGap(previousSequence, sample.sequence);
    missing += gap.missing;
    previousSequence = sample.sequence;
    return { ...sample, gapBefore: gap.missing > 0 };
  });
  if (overflow && annotated.length) annotated[0].gapBefore = true;
  return {
    samples: annotated,
    lastSequence: previousSequence,
    missing,
    overflow,
    gap: missing > 0 || overflow
  };
}
