import assert from 'node:assert/strict';
import test from 'node:test';
import { selectVisibleHistory, trimHistoryToWindow } from '../web/js/chart.js';

test('selects samples within the requested window, including its cutoff', () => {
  const history = [
    { t: 0, v: 1 },
    { t: 5000, v: 2 },
    { t: 10000, v: 3 },
    { t: 15000, v: 4 }
  ];

  assert.deepEqual(selectVisibleHistory(history, 10), history.slice(1));
});

test('keeps all samples when the available history is shorter than the window', () => {
  const history = [{ t: 1000 }, { t: 2000 }];

  assert.deepEqual(selectVisibleHistory(history, 60), history);
});

test('retains the existing waiting state for fewer than two samples', () => {
  const history = [{ t: 1000 }];

  assert.equal(selectVisibleHistory(history, 5), history);
});

test('trims browser history to the retention window without dropping its cutoff sample', () => {
  const history = [
    { t: 0 },
    { t: 5000 },
    { t: 10000 }
  ];

  assert.deepEqual(trimHistoryToWindow(history, 5000), history.slice(1));
});
