import React, { useEffect, useState } from 'react';
import { Button } from '@dkforge/ui';
import { Image, Plus } from 'lucide-react';
import { covers, createIdea } from './ideas';
import { Covers, Dialog, StageSelect } from './Controls';

export function Capture({ onCreated, dirty, ready }) {
  const [description, setDescription] = useState('');
  const [status, setStatus] = useState('spark');
  const [cover, setCover] = useState(null);
  const [choosing, setChoosing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const valid = !!description.trim();

  useEffect(() => { dirty.current = valid; }, [dirty, valid]);

  async function submit(event) {
    event.preventDefault();
    if (!ready || busy) return;
    if (!valid) {
      event.currentTarget.elements.description.focus();
      setError('Beschreibe deine Idee in ein paar Worten.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const idea = await createIdea({ description: description.trim(), status, cover });
      setDescription('');
      setCover(null);
      setStatus('spark');
      onCreated(idea);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return <section className="capture">
    <div className="container">
      <h1>Ideenwerkstatt<span aria-hidden="true">.</span></h1>
      <form className="composer" onSubmit={submit}>
        <textarea id="capture" name="description" rows={2} maxLength={2000}
          aria-label="Ideenbeschreibung" placeholder="Was möchtest du erschaffen?"
          value={description} disabled={busy}
          onChange={event => { setDescription(event.target.value); setError(''); }}
          onKeyDown={event => {
            if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
              event.preventDefault();
              event.currentTarget.form.requestSubmit();
            }
          }} />
        {description.length > 1800 && <small className="counter">{description.length} / 2000</small>}
        <div className="composer-tools">
          <button type="button" className="cover-trigger" onClick={() => setChoosing(true)}
            title="Titelbild wählen" aria-label="Titelbild wählen" disabled={busy}>
            {cover === null ? <Image size={18} /> : <img alt="" src={covers[cover].image} />}
            <span>{covers[cover]?.name ?? 'Titelbild'}</span>
          </button>
          <StageSelect value={status} onChange={setStatus} disabled={busy} />
          <Button type="submit" disabled={!ready || busy} title="Strg + Eingabe">
            <Plus size={19} />{busy ? 'Speichern …' : 'Idee festhalten'}
          </Button>
        </div>
        {error && <p role="alert">{error}</p>}
      </form>
    </div>
    {choosing && <Dialog title="Titelbild wählen" onClose={() => setChoosing(false)}>
      <Covers value={cover} onChange={value => { setCover(value); setChoosing(false); }} />
    </Dialog>}
  </section>;
}
