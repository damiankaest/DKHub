import React, { useState } from 'react';
import { LineChart } from './LineChart';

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
    if (block.type === 'connect') return <Connect key={index} block={block} connected={connected?.has(block.service_id)} onConnect={onConnect}/>;
    if (block.type === 'text') return <p key={index}>{block.text}</p>;
    return null;
  })}</div>;
}
