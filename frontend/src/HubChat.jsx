import React, { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Icon } from './Icon';
import { AssistantMessage, AssistantWelcome } from './assistant/AssistantMessages';
import { SignalMark } from './assistant/AssistantArt';
import { useAssistantChat } from './assistant/useAssistantChat';

const compactQuery='(max-width: 959px)';
const compact=()=>window.matchMedia(compactQuery).matches;
const subscribe=cb=>{const media=window.matchMedia(compactQuery);media.addEventListener('change',cb);return ()=>media.removeEventListener('change',cb);};

export function HubChat({apps,activeId,context,tools,visible,onClose,onExternal}) {
  const narrow=useSyncExternalStore(subscribe,compact,()=>false);
  const sheet=useRef(null);
  const field=useRef(null);
  const heading=useRef(null);
  const log=useRef(null);
  const follow=useRef(true);
  const chat=useAssistantChat({call:tools.call,activeId,visible,onNavigate:()=>{if(narrow) onClose(false);}});
  const {thread,input,busy}=chat;
  useLayoutEffect(()=>{
    if(!visible) return;
    const dialog=sheet.current;
    const body=document.body;
    const overflow=body.style.overflow;
    const viewport=window.visualViewport;
    // Some mobile keyboards shrink the visible viewport without resizing a fixed dialog.
    function fitKeyboard() {
      if (!dialog || !viewport) return;
      if (viewport.scale!==1) {
        dialog.style.removeProperty('--assistant-height');dialog.style.removeProperty('--assistant-top');
        return;
      }
      dialog.style.setProperty('--assistant-height',viewport.height+'px');
      dialog.style.setProperty('--assistant-top',viewport.offsetTop+'px');
    }
    if (narrow && dialog) {
      dialog.showModal();body.style.overflow='hidden';
      fitKeyboard();
      viewport?.addEventListener('resize',fitKeyboard);viewport?.addEventListener('scroll',fitKeyboard);
      heading.current?.focus({preventScroll:true});
    } else field.current?.focus({preventScroll:true});
    return ()=>{
      if (dialog?.open) dialog.close();
      if (narrow) {
        viewport?.removeEventListener('resize',fitKeyboard);viewport?.removeEventListener('scroll',fitKeyboard);
        body.style.overflow=overflow;
      }
    };
  },[visible,narrow]);
  useEffect(()=>{
    if (visible && follow.current && log.current) log.current.scrollTop=log.current.scrollHeight;
  },[visible,thread,busy]);
  function send(text) {
    if (!text.trim() || busy) return;
    follow.current=true;void chat.send(text);
  }
  function close() {chat.cancel();onClose();}
  if(!visible) return null;
  const panel=<>
    <header className="assistant-head"><span className="assistant-emblem"><SignalMark size={27}/></span>
      <div className="assistant-identity"><h2 ref={heading} tabIndex="-1" id="assistant-title">DK-Assistent</h2><p>{context}</p></div>
      <button type="button" className="icon-button assistant-reset" title="Neuer Chat" aria-label="Neuer Chat" disabled={!thread.length && !input} onClick={()=>{chat.reset();field.current?.focus();}}><Icon name="compose" size={18}/></button>
      <button type="button" className="icon-button" title="Chat schließen" aria-label="Chat schließen" onClick={close}><Icon name="close" size={20}/></button>
    </header>
    <div className="assistant-scroll" ref={log} onScroll={e=>{const el=e.currentTarget;follow.current=el.scrollHeight-el.scrollTop-el.clientHeight<44;}}>
      {!thread.length && <AssistantWelcome apps={apps} activeId={activeId} disabled={busy} onSend={send}/>}
      <div className="assistant-thread" role="log" aria-live="polite" aria-label="Chatverlauf" aria-relevant="additions">
        {thread.map(m=><AssistantMessage key={m.id} message={m} apps={apps} onPick={app=>{follow.current=true;void chat.pick(app);}} onExternal={onExternal} onRetry={send} onChoose={option=>{follow.current=true;void chat.choose(option);}} onConnect={chat.connect} connected={chat.connected} disabled={busy}/>)}
        {busy && <p className="assistant-thinking"><SignalMark size={17}/>Einen Moment …</p>}
      </div>
    </div>
    <footer className="assistant-foot">
      <form className="assistant-composer" onSubmit={e=>{e.preventDefault();send(input);}}>
        <label className="sr-only" htmlFor="assistant-input">Nachricht an DKHub</label>
        <textarea rows="2" ref={field} id="assistant-input" value={input} maxLength={500} onChange={e=>chat.setInput(e.target.value)}
          className={chat.awaiting?'is-secret':undefined} placeholder={chat.awaiting?'Token für '+chat.awaiting.name+' hier einfügen …':'Eine App suchen oder öffnen …'} onKeyDown={e=>{
            if(e.key==='Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.nativeEvent.keyCode!==229){e.preventDefault();send(input);}
          }}/>
        <div className="composer-actions"><span className="composer-caption">{input.length >= 400 ? input.length + ' / 500' : ''}</span>
          {busy?<button type="button" className="assistant-send" aria-label="Antwort abbrechen" title="Antwort abbrechen" onClick={()=>chat.cancel()}><Icon name="stop" size={16}/></button>:
            <button type="submit" className="assistant-send" aria-label="Nachricht senden" title="Nachricht senden" disabled={!input.trim()}><Icon name="send" size={17}/></button>}
        </div>
      </form>
      <div className="assistant-footnote"><span title={tools.transport==='webmcp'?'Dieser Browser führt die DKHub-Werkzeuge über WebMCP aus.':'DKHub führt die Werkzeuge direkt im Browser aus.'}><Icon name="link" size={13}/>{tools.transport==='webmcp'?'WebMCP':'Hub-Werkzeuge'}</span><span className="assistant-keyhint">Enter sendet · ⇧ Enter für neue Zeile</span></div>
    </footer>
  </>;
  return narrow?<dialog id="dk-assistant" ref={sheet} aria-labelledby="assistant-title" className="assistant-panel assistant-sheet"
    onCancel={e=>{e.preventDefault();close();}} onClick={e=>{if(e.target===e.currentTarget){const r=e.currentTarget.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close();}}}>{panel}</dialog>:
    <aside id="dk-assistant" aria-labelledby="assistant-title" className="assistant-panel assistant-dock" onKeyDown={e=>{if(e.key==='Escape'){e.preventDefault();close();}}}>{panel}</aside>;
}
