import React from 'react';

import { ChevronDown, History } from 'lucide-react';

function selectedOptions(step) {
  return step.decision.selected.map(index =>
    step.decision.edits.find(item => item.index === index) ?? step.options[index]);
}

function Decision({ step }) {
  const { text } = step.decision;
  return <div className="decision">
    {selectedOptions(step).map((option, index) => {
      return <div key={index}><strong>{option.title}</strong><p>{option.description}</p></div>;
    })}
    {text && <p>{text}</p>}
  </div>;
}

export function Decisions({ work }) {
  const decisions = work.history.filter(step => step.decision);
  return <section className="decisions" aria-label="Früherer Verlauf">
    <h2><History size={21} />Frühere Entscheidungen<span className="count">{decisions.length}</span></h2>
    {!work.history.length && <p>Keine früheren Entscheidungen.</p>}
    {decisions.slice().reverse().map(step => (
      <details key={step.id}>
        <summary>
          <span>
            <small>{step.prompt}</small>
            <strong>{[...selectedOptions(step).map(option => option.title), step.decision.text]
              .filter(Boolean).join(' · ')}</strong>
          </span>
          <ChevronDown size={17} />
        </summary>
        <Decision step={step} />
      </details>
    ))}
    {work.history.length > decisions.length && <details>
      <summary>Übersprungene Schritte<ChevronDown size={17} /></summary>
      {work.history.filter(step => !step.decision).map(step => <p key={step.id}>{step.prompt}</p>)}
    </details>}
    {work.concept && <details><summary>Frühere KI-Zusammenfassung<ChevronDown size={17} /></summary>
      <p>{work.concept.summary}</p>{work.concept.aspects.map(item => <p key={item.title}>{item.title} · {item.description}</p>)}
    </details>}
    {work.current && <details><summary>Letzter offener KI-Schritt<ChevronDown size={17} /></summary>
      <p>{work.current.prompt}</p>{work.current.options.map(item => <p key={item.title}>{item.title} · {item.description}</p>)}
    </details>}
  </section>;
}
