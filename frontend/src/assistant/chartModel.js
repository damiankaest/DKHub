// Geometry and number/date formatting for the line chart. Pure functions, no DOM, tested in tests/chartModel.test.js.
// The chart draws exactly the numbers it is given; nothing is smoothed, rounded or interpolated.

const DAY = 86400000;

export function xValue(kind, x, categories) {
  if (kind === 'date') return Date.parse(x + 'T00:00:00Z');
  if (kind === 'number') return x;
  return categories.indexOf(x);
}

// Round steps of 1, 2, 2.5, 5 times a power of ten, so the axis shows readable numbers.
export function niceTicks(min, max, wanted = 4) {
  if (min === max) { min -= 1; max += 1; }
  const raw = (max - min) / wanted;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(m => m * power).find(s => s >= raw);
  const first = Math.floor(min / step) * step, ticks = [];
  for (let i = 0; ; i++) {
    ticks.push(Math.round((first + i * step) / step * 1000) / 1000 * step);
    if (first + i * step >= max - step * 1e-9) break;
  }
  return ticks;
}

export function formatNumber(value) {
  return new Intl.NumberFormat('de-DE', { maximumFractionDigits: 2 }).format(value);
}

export function formatX(kind, x, withYear = false) {
  if (kind !== 'date') return String(x);
  const [year, month, day] = x.split('-');
  return withYear ? `${day}.${month}.${year}` : `${day}.${month}.`;
}

export function chartModel(block, { width = 320, height = 190, pad = { top: 10, right: 12, bottom: 28, left: 44 } } = {}) {
  const { kind } = block.x;
  const categories = kind === 'category' ? [...new Set(block.series.flatMap(s => s.points.map(p => p.x)))] : [];
  const all = block.series.flatMap(s => s.points.map(p => ({ x: xValue(kind, p.x, categories), y: p.y })));
  let xMin = Math.min(...all.map(p => p.x)), xMax = Math.max(...all.map(p => p.x));
  if (xMin === xMax) { const spread = kind === 'date' ? DAY : 1; xMin -= spread; xMax += spread; }
  const ys = all.map(p => p.y);
  const yTicks = niceTicks(Math.min(...ys), Math.max(...ys));
  const yMin = yTicks[0], yMax = yTicks[yTicks.length - 1];
  const innerW = width - pad.left - pad.right, innerH = height - pad.top - pad.bottom;
  const sx = v => pad.left + (v - xMin) / (xMax - xMin) * innerW;
  const sy = v => pad.top + innerH - (v - yMin) / (yMax - yMin) * innerH;
  const xs = [...new Set(all.map(p => p.x))].sort((a, b) => a - b);
  const labelled = xs.length <= 5 ? xs : [0, 1, 2, 3, 4].map(i => xs[Math.round(i * (xs.length - 1) / 4)]);
  const spanDays = kind === 'date' ? (xMax - xMin) / DAY : 0;
  const rawFor = value => kind === 'date' ? new Date(value).toISOString().slice(0, 10) : kind === 'category' ? categories[value] : value;
  return {
    width, height, pad,
    series: block.series.map(s => ({
      name: s.name,
      points: s.points.map(p => ({ ...p, cx: sx(xValue(kind, p.x, categories)), cy: sy(p.y) })),
    })),
    yTicks: yTicks.map(v => ({ value: v, y: sy(v), text: formatNumber(v) })),
    xTicks: [...new Set(labelled)].map(v => ({ x: sx(v), text: formatX(kind, rawFor(v), spanDays > 300) })),
  };
}

// The table behind the chart: one row per x value, one column per line. The same numbers, as text.
export function chartTable(block) {
  const kind = block.x.kind;
  const order = [...new Set(block.series.flatMap(s => s.points.map(p => p.x)))];
  if (kind !== 'category') order.sort((a, b) => kind === 'date' ? a.localeCompare(b) : a - b);
  return {
    head: [block.x.label, ...block.series.map(s => s.name)],
    rows: order.map(x => [formatX(kind, x, true), ...block.series.map(s => {
      const point = s.points.find(p => p.x === x);
      return point ? formatNumber(point.y) : '–';
    })]),
  };
}
