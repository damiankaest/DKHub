import test from 'node:test';
import assert from 'node:assert/strict';
import { chartModel, chartTable, niceTicks, formatNumber, formatX } from '../src/assistant/chartModel.js';

const block = {
  x: { label: 'Datum', kind: 'date' }, y: { label: 'Gewicht', unit: null },
  series: [{ name: 'Höchstgewicht', points: [{ x: '2026-11-05', y: 50 }, { x: '2026-11-12', y: 55 }, { x: '2026-11-26', y: 57.5 }] }],
};

test('ticks are round numbers and cover the data', () => {
  const ticks = niceTicks(50, 57.5);
  assert.ok(ticks[0] <= 50 && ticks.at(-1) >= 57.5);
  assert.deepEqual(niceTicks(0, 100), [0, 25, 50, 75, 100]);
  assert.deepEqual(niceTicks(5, 5).length > 1, true);
});

test('points sit where their values say: later is right, heavier is higher, spacing follows the calendar', () => {
  const { series } = chartModel(block);
  const [a, b, c] = series[0].points;
  assert.ok(a.cx < b.cx && b.cx < c.cx);
  assert.ok(a.cy > b.cy && b.cy > c.cy);
  // 7 days then 14 days: the second gap is twice as wide
  assert.ok(Math.abs((c.cx - b.cx) / (b.cx - a.cx) - 2) < 1e-9);
});

test('a single value still draws, inside the plot area', () => {
  const one = { ...block, series: [{ name: 'x', points: [{ x: '2026-01-01', y: 80 }] }] };
  const { series, width } = chartModel(one);
  assert.ok(Number.isFinite(series[0].points[0].cx) && series[0].points[0].cx < width);
  assert.ok(Number.isFinite(series[0].points[0].cy));
});

test('category and number axes work too', () => {
  const cat = { x: { label: 'Tag', kind: 'category' }, y: { label: 'y', unit: 'kg' }, series: [{ name: 's', points: [{ x: 'Mo', y: 1 }, { x: 'Di', y: 3 }] }] };
  assert.ok(chartModel(cat).series[0].points[0].cx < chartModel(cat).series[0].points[1].cx);
  const num = { ...cat, x: { label: 'n', kind: 'number' }, series: [{ name: 's', points: [{ x: 1, y: 1 }, { x: 9, y: 3 }] }] };
  assert.ok(chartModel(num).series[0].points[1].cx > chartModel(num).series[0].points[0].cx);
});

test('the table repeats the exact values with German formatting', () => {
  const table = chartTable(block);
  assert.deepEqual(table.head, ['Datum', 'Höchstgewicht']);
  assert.deepEqual(table.rows, [['05.11.2026', '50'], ['12.11.2026', '55'], ['26.11.2026', '57,5']]);
});

test('lines with different days leave gaps instead of inventing values', () => {
  const two = { ...block, series: [block.series[0], { name: 'B', points: [{ x: '2026-11-12', y: 10 }] }] };
  assert.deepEqual(chartTable(two).rows.map(r => r[2]), ['–', '10', '–']);
});

test('formatting', () => {
  assert.equal(formatNumber(72.5), '72,5');
  assert.equal(formatX('date', '2026-11-05'), '05.11.');
  assert.equal(formatX('date', '2026-11-05', true), '05.11.2026');
});
