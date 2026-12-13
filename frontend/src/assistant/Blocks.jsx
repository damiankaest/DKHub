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

// The person pastes their own access for one app. It goes straight to the hub and never into the chat thread.
function Connect({ block }) {
  const [token, setToken] = useState('');
  const [state, setState] = useState({ phase: 'idle', message: '' });
  async function submit(event) {
    event.preventDefault();
    if (!token.trim() || state.phase === 'busy') return;
    setState({ phase: 'busy', message: '' });
    try {
      const response = await fetch(`/api/access/${block.service_id}/connect`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: token.trim() }) });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Das hat nicht geklappt.');
      setToken('');
      setState({ phase: 'done', message: `${block.name} ist verbunden. Frag mich noch einmal.` });
    } catch (err) {
      setState({ phase: 'idle', message: err instanceof TypeError ? 'Die Verbindung ist unterbrochen.' : err.message });
    }
  }
  if (state.phase === 'done') return <p className="connect-done" role="status">{state.message}</p>;
  return <form className="connect-block" onSubmit={submit}>
    <p>{block.prompt}</p>
    <label className="sr-only" htmlFor={`connect-${block.service_id}`}>Zugang zu {block.name}</label>
    <input id={`connect-${block.service_id}`} type="password" autoComplete="off" spellCheck="false" value={token}
      placeholder="Access-Token" onChange={e => setToken(e.target.value)}/>
    <button type="submit" className="choice-option" disabled={!token.trim() || state.phase === 'busy'}>
      <strong>{state.phase === 'busy' ? 'Verbinde …' : `${block.name} verbinden`}</strong></button>
    {state.message && <p className="connect-error" role="alert">{state.message}</p>}
  </form>;
}

export function Blocks({ blocks, onChoose, disabled }) {
  return <div className="answer-blocks">{blocks.map((block, index) => {
    if (block.type === 'line_chart') return <LineChart key={index} block={block}/>;
    if (block.type === 'choice') return <Choice key={index} block={block} onChoose={onChoose} disabled={disabled}/>;
    if (block.type === 'connect') return <Connect key={index} block={block}/>;
    if (block.type === 'text') return <p key={index}>{block.text}</p>;
    return null;
  })}</div>;
}
