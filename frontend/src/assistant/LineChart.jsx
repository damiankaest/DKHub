import React, { useId, useState } from 'react';
import { chartModel, chartTable, formatNumber } from './chartModel';

const W = 320, H = 190;

// An accessible line chart. The image has a text summary and the exact numbers are one button away as a table.
export function LineChart({ block }) {
  const [showTable, setShowTable] = useState(false);
  const tableId = useId();
  const model = chartModel(block, { width: W, height: H });
  const unit = block.y.unit ? ' ' + block.y.unit : '';
  const table = showTable ? chartTable(block) : null;
  const total = block.series.reduce((sum, s) => sum + s.points.length, 0);
  const first = block.series[0].points[0], last = block.series[0].points.at(-1);
  const summary = `${block.title}. ${total} Werte. ${block.series.length === 1
    ? `Von ${formatNumber(first.y)}${unit} auf ${formatNumber(last.y)}${unit}.` : `${block.series.length} Linien.`}`;
  return <figure className="chart-block">
    <figcaption>{block.title}</figcaption>
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary} className="chart-svg">
      {model.yTicks.map(t => <g key={t.value}>
        <line x1={model.pad.left} x2={W - model.pad.right} y1={t.y} y2={t.y} className="chart-grid"/>
        <text x={model.pad.left - 6} y={t.y + 3.5} textAnchor="end" className="chart-tick">{t.text}</text>
      </g>)}
      {model.xTicks.map(t => <text key={t.x} x={t.x} y={H - 10} textAnchor="middle" className="chart-tick">{t.text}</text>)}
      {model.series.map((line, index) => <g key={line.name} className={'chart-line chart-line-' + (index % 4)}>
        {line.points.length > 1 && <polyline points={line.points.map(p => `${p.cx},${p.cy}`).join(' ')} fill="none"/>}
        {line.points.map(p => <circle key={p.x} cx={p.cx} cy={p.cy} r="3.2"><title>{`${line.name}, ${p.x}: ${formatNumber(p.y)}${unit}`}</title></circle>)}
      </g>)}
    </svg>
    <div className="chart-axes"><span>{block.y.label}{block.y.unit ? ` (${block.y.unit})` : ''}</span><span>{block.x.label}</span></div>
    {block.series.length > 1 && <ul className="chart-legend">{block.series.map((s, i) => <li key={s.name} className={'chart-line-' + (i % 4)}>{s.name}</li>)}</ul>}
    {block.note && <small className="chart-note">{block.note}</small>}
    <button type="button" className="assistant-more" aria-expanded={showTable} aria-controls={tableId} onClick={() => setShowTable(v => !v)}>
      {showTable ? 'Werte ausblenden' : 'Werte als Tabelle zeigen'}
    </button>
    {table && <div id={tableId} className="chart-table-wrap"><table className="chart-table">
      <thead><tr>{table.head.map(h => <th key={h} scope="col">{h}</th>)}</tr></thead>
      <tbody>{table.rows.map(row => <tr key={row[0]}>{row.map((cell, i) => i === 0 ? <th key={i} scope="row">{cell}</th> : <td key={i}>{cell}</td>)}</tr>)}</tbody>
    </table></div>}
  </figure>;
}
