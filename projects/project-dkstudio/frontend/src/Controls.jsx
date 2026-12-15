import React, { useEffect, useRef, useState } from 'react';
import { Button } from '@dkforge/ui';
import { Aperture, Check, ChevronDown, X } from 'lucide-react';
import { covers, stages, removeIdea } from './ideas';

export function Stage({ status }) {
  const { Icon, name } = stages[status];
  return <span className={`stage ${status}`}><Icon size={16} />{name}</span>;
}

export function StageOptions() {
  return Object.entries(stages).map(([value, stage]) =>
    <option value={value} key={value}>{stage.name}</option>);
}

export function StageSelect({ value, onChange, disabled }) {
  const { Icon } = stages[value];
  return <div className={`stage-select ${value}`}>
    <Icon size={18} />
    <select aria-label="Entwicklungsstand" value={value} disabled={disabled}
      onChange={event => onChange(event.target.value)}>
      <StageOptions />
    </select>
    <ChevronDown size={16} />
  </div>;
}

export function Cover({ idea, className = '' }) {
  const image = idea.cover_selected && covers[idea.cover]?.image;
  return image
    ? <img className={className} src={image} alt="" loading="lazy" />
    : <span className={`cover-placeholder ${className}`} aria-hidden="true"><Aperture /></span>;
}

export function Covers({ value, onChange, disabled }) {
  return <div className="covers" role="group" aria-label="Titelbild">
    {covers.map(({ image, name }, index) =>
      <button key={name} type="button" disabled={disabled} title={name} aria-label={name}
        aria-pressed={index === value} onClick={() => onChange(index)}>
        <img src={image} alt="" />
        {index === value && <Check size={18} />}
      </button>)}
    <button className="no-cover" type="button" disabled={disabled}
      aria-pressed={value === null} onClick={() => onChange(null)}>
      Ohne Titelbild
      {value === null && <Check size={18} />}
    </button>
  </div>;
}

export function Dialog({ title, children, onClose, busy = false }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} aria-label={title} onCancel={event => {
    event.preventDefault();
    if (!busy) onClose();
  }} onClick={event => {
    if (!busy && event.target === ref.current) onClose();
  }}>
    <div className="modal-body">
      <div className="modal-header">
        <h2>{title}</h2>
        <button type="button" className="icon-btn" aria-label="Schließen" onClick={onClose} disabled={busy}>
          <X size={21} />
        </button>
      </div>
      {children}
    </div>
  </dialog>;
}

export function DeleteDialog({ idea, onClose, onDeleted }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function confirm() {
    setBusy(true);
    try {
      await removeIdea(idea.id);
      onDeleted();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return <Dialog title="Idee löschen?" onClose={onClose} busy={busy}>
    <p>„{idea.title}“ wird endgültig gelöscht. Das lässt sich nicht rückgängig machen.</p>
    {error && <p role="alert">{error}</p>}
    <div className="actions">
      <Button className="secondary" disabled={busy} onClick={onClose}>Abbrechen</Button>
      <Button className="danger" disabled={busy} onClick={confirm}>Endgültig löschen</Button>
    </div>
  </Dialog>;
}

export function LoadState({ error, retry }) {
  return <div className="load-state">
    {error ? <>
      <p role="alert">{error}</p>
      <Button className="secondary" onClick={retry}>Erneut versuchen</Button>
    </> : <p role="status">Wird geladen …</p>}
  </div>;
}
