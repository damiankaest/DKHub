import { useCallback, useEffect, useRef, useState } from 'react';
import { localFallback, matchCommand, openInChat } from '../chatDecision';

// One input, one thread. Unambiguous commands ("Öffne Mealie") run in the browser and need no model.
// Anything else is a free question. A later step sends it to the server (/api/chat); until then the
// local catalog search answers it, so the chat also works with no model configured.
async function answerFreeQuestion(prompt,call,signal) {
  return localFallback(prompt,call,signal);
}

export function useAssistantChat({call,visible,onNavigate,activeId}) {
  const [thread,setThread]=useState([]);
  const [input,setInput]=useState('');
  const [busy,setBusy]=useState(false);
  const seq=useRef(0);
  const pending=useRef(null);
  const append=useCallback(message=>{
    const item={...message,id:++seq.current};
    setThread(old=>[...old,item].slice(-80));
  },[]);
  const cancel=useCallback((announce=true)=>{
    const operation=pending.current;
    if (!operation) return;
    pending.current=null; operation.controller.abort(); setBusy(false);
    if (announce) append({role:'assistant',text:'Anfrage abgebrochen.',cancelled:true});
  },[append]);
  useEffect(()=>{if(!visible) cancel();},[visible,cancel]);
  useEffect(()=>()=>pending.current?.controller.abort(),[]);

  function reset() {
    cancel(false); setThread([]); setInput('');
  }
  async function run(prompt,app) {
    if (!prompt || pending.current) return;
    const controller=new AbortController();
    const signal=controller.signal;
    pending.current={controller};setBusy(true);
    if (!app) setInput('');
    append({role:'user',text:prompt});
    try {
      let response;
      if (app) response=await openInChat(app.id,call,signal);
      else response=(await matchCommand(prompt,call,signal,activeId)) ?? await answerFreeQuestion(prompt,call,signal);
      if (!signal.aborted) {
        append({role:'assistant',...response});
        if (response.navigated) onNavigate();
      }
    } catch (err) {
      if (!signal.aborted) append({role:'assistant',error:true,text:err instanceof TypeError?'Die Verbindung ist unterbrochen. Versuche es noch einmal.':(err.message || 'Das hat nicht geklappt.'),retry:app?null:prompt});
    } finally {
      if (pending.current?.controller===controller) {pending.current=null;setBusy(false);}
    }
  }
  return {thread,input,setInput,busy,reset,cancel,
    send:text=>run(text.trim().slice(0,500)),pick:app=>run('Öffne '+app.name,app)};
}
