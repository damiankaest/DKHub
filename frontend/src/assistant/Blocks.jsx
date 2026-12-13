import React, { useState } from 'react';
import { LineChart } from './LineChart';

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const DATETIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$/;
const moment = new Intl.DateTimeFormat('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
const number = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 2 });
const day = new Intl.DateTimeFormat('de-DE', { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric' });

// One cell value for a person: dates as dates, yes/no as a mark, numbers in German format, empty as a dash.
function Cell({ value }) {
  if (value === null || value === '') return <span className="cell-empty" aria-label="leer">–</span>;
  if (value === true) return <span className="cell-yes" role="img" aria-label="ja">✓</span>;
  if (value === false) return <span className="cell-no" role="img" aria-label="nein">✗</span>;
  if (typeof value === 'number') return <>{number.format(value)}</>;
  if (typeof value === 'string' && DATETIME.test(value) && !Number.isNaN(Date.parse(value))) return <time dateTime={value}>{moment.format(new Date(value))}</time>;
  if (DATE.test(value)) return <time dateTime={value}>{day.format(new Date(value + 'T12:00:00'))}</time>;
  return <>{value}</>;
}

function Grid({ columns, rows, className }) {
  return <div className="grid-scroll"><table className={className}>
    <thead><tr>{columns.map((label, i) => <th key={i} scope="col">{label}</th>)}</tr></thead>
    <tbody>{rows.map((row, r) => <tr key={r}>{row.map((value, c) => <td key={c} data-label={columns[c]}><Cell value={value}/></td>)}</tr>)}</tbody>
  </table></div>;
}

function Table({ block }) {
  const nested = block.rows.some(row => row.details?.length);
  return <figure className="table-block">
    {block.title && <figcaption>{block.title}</figcaption>}
    <div className="grid-scroll"><table>
      <thead><tr>{block.columns.map((label, i) => <th key={i} scope="col">{label}</th>)}</tr></thead>
      <tbody>{block.rows.map((row, r) => <React.Fragment key={r}>
        <tr>{row.cells.map((value, c) => <td key={c} data-label={block.columns[c]}><Cell value={value}/></td>)}</tr>
        {nested && row.details?.length > 0 && <tr className="detail-row"><td colSpan={block.columns.length}>
          {row.details.map((detail, d) => <details key={d}><summary>{detail.title}</summary>
            <Grid columns={detail.columns} rows={detail.rows} className="detail-table"/></details>)}
        </td></tr>}
      </React.Fragment>)}</tbody>
    </table></div>
  </figure>;
}

function Fields({ block }) {
  return <section className="fields-block" aria-label={block.title || 'Details'}>
    {block.title && <h4>{block.title}</h4>}
    <dl>{block.items.map((item, i) => <div key={i}><dt>{item.label}</dt><dd><Cell value={item.value}/></dd></div>)}</dl>
  </section>;
}

// Renders answer blocks (see backend/blocks.py). Everything is shown as text or SVG, never as HTML.
// A choice only reports which option the person picked; what that option means stays on the server.
function Choice({ block, onChoose, disabled }) {
  return <div className="choice-block" role="group" aria-label={block.prompt}>
    <p>{block.prompt}</p>
    <div className="choice-options">
      {block.options.map(option => <button key={option.id} type="button" className="choice-option"
        disabled={disabled || !onChoose} onClick={() => onChoose(option)}>
        <strong>{option.label}</strong>{option.hint && <small>{option.hint}</small>}
      </button>)}
    </div>
  </div>;
}

// The person pastes their own access for one app, here or into the chat input. It goes straight to the hub
// and never into the chat thread or to the model. The steps were researched by the model for this app.
function Connect({ block, connected, onConnect }) {
  const [token, setToken] = useState('');
  const [state, setState] = useState({ busy: false, message: '' });
  const link = block.open ? `${window.location.protocol}//${window.location.hostname}:${block.open.port}${block.open.path}` : null;
  async function submit(event) {
    event.preventDefault();
    if (!token.trim() || state.busy || !onConnect) return;
    setState({ busy: true, message: '' });
    try {
      await onConnect(block, token.trim());
      setToken('');
    } catch (err) {
      setState({ busy: false, message: err.message || 'Das hat nicht geklappt.' });
      return;
    }
    setState({ busy: false, message: '' });
  }
  if (connected) return <p className="connect-done" role="status">{block.name} ist verbunden.</p>;
  return <form className="connect-block" onSubmit={submit}>
    <p>{block.prompt}</p>
    {block.steps && <>
      <ol className="connect-steps">{block.steps.map((step, i) => <li key={i}>{step}</li>)}</ol>
      <small className="connect-source">{block.researched ? 'Vom Assistenten recherchiert – bitte prüfen.' : 'Allgemeine Anleitung.'}</small>
    </>}
    {link && <a className="choice-option" href={link} target="_blank" rel="noopener noreferrer"><strong>{block.name} öffnen</strong><small>Dort den Token anlegen</small></a>}
    <label className="sr-only" htmlFor={`connect-${block.service_id}`}>Zugang zu {block.name}</label>
    <input id={`connect-${block.service_id}`} type="password" autoComplete="off" spellCheck="false" value={token}
      placeholder="Token hier einfügen" onChange={e => setToken(e.target.value)}/>
    <button type="submit" className="choice-option" disabled={!token.trim() || state.busy}>
      <strong>{state.busy ? 'Verbinde …' : `${block.name} verbinden`}</strong></button>
    {state.message && <p className="connect-error" role="alert">{state.message}</p>}
  </form>;
}

export function Blocks({ blocks, onChoose, onConnect, connected, disabled }) {
  return <div className="answer-blocks">{blocks.map((block, index) => {
    if (block.type === 'line_chart') return <LineChart key={index} block={block}/>;
    if (block.type === 'choice') return <Choice key={index} block={block} onChoose={onChoose} disabled={disabled}/>;
    if (block.type === 'table') return <Table key={index} block={block}/>;
    if (block.type === 'fields') return <Fields key={index} block={block}/>;
    if (block.type === 'connect') return <Connect key={index} block={block} connected={connected?.has(block.service_id)} onConnect={onConnect}/>;
    if (block.type === 'text') return <p key={index}>{block.text}</p>;
    return null;
  })}</div>;
}
