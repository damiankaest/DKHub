import React from 'react';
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

export function Blocks({ blocks, onChoose, disabled }) {
  return <div className="answer-blocks">{blocks.map((block, index) => {
    if (block.type === 'line_chart') return <LineChart key={index} block={block}/>;
    if (block.type === 'choice') return <Choice key={index} block={block} onChoose={onChoose} disabled={disabled}/>;
    if (block.type === 'text') return <p key={index}>{block.text}</p>;
    return null;
  })}</div>;
}
