import { useCallback, useEffect, useRef, useState } from 'react';
import { localFallback, matchCommand, openByName, openInChat } from '../chatDecision';
import { sessionToken } from '../session';

// One input, one thread. Unambiguous commands ("Öffne Mealie") run in the browser and need no model.
// Anything else is a free question. A signed-in person gets the server's answer (/api/chat: model, own app data,
// blocks). Signed out, or with no model set up (503), the local catalog search answers, so the chat always works.
async function post(path,body,signal) {
  const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});
  const data=await response.json().catch(()=>({}));
  if (!response.ok) throw Object.assign(new Error(typeof data.detail==='string'?data.detail:'Das hat nicht geklappt.'),{status:response.status});
  return data;
}
const fromBlocks=data=>({blocks:data.blocks,text:''});
const spokenText=message=>message.text || message.blocks?.find(block=>block.type==='text')?.text || '';

// The server may ask the browser to open an app of the hub (a block of type open_app). The browser resolves the
// name against its own catalog, so opening works exactly like the command "Öffne …".
async function withOpening(response,call,signal) {
  const open=response.blocks?.find(block=>block.type==='open_app');
  if (!open) return response;
  const blocks=response.blocks.filter(block=>block.type!=='open_app');
  const opened=await openByName(open.name,call,signal);
  if (!opened) return {blocks};
  return {...opened,text:blocks.some(block=>block.type==='text')?'':opened.text,blocks};
}

async function answerFreeQuestion(prompt,call,signal,history) {
  if (!sessionToken()) return localFallback(prompt,call,signal);
  try {
    return await withOpening(fromBlocks(await post('/api/chat',{message:prompt,history},signal)),call,signal);
  } catch (err) {
    if (err.status===401 || err.status===503) return localFallback(prompt,call,signal);
    throw err;
  }
}

export function useAssistantChat({call,visible,onNavigate,activeId}) {
  const [thread,setThread]=useState([]);
  const [input,setInput]=useState('');
  const [busy,setBusy]=useState(false);
  const [connected,setConnected]=useState(()=>new Set());
  const seq=useRef(0);
  const lastQuestion=useRef('');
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

  // The newest connect block that is still open: the next pasted token belongs to it.
  const awaiting=[...thread].reverse().flatMap(m=>[...(m.blocks||[])].reverse()).find(b=>b.type==='connect' && !connected.has(b.service_id)) || null;
  const looksLikeToken=text=>/^[!-~]{8,500}$/.test(text);

  // Sends the token to the hub only. It is neither added to the thread nor sent to the model.
  async function connect(block,token) {
    const data=await post(`/api/access/${block.service_id}/connect`,{token}).catch(err=>{
      throw new Error(err instanceof TypeError?'Die Verbindung ist unterbrochen.':err.message);});
    setConnected(old=>new Set(old).add(block.service_id));
    append({role:'assistant',text:data.connected?`${block.name} ist verbunden. Ich frage noch einmal nach.`:'Verbunden.'});
    if (lastQuestion.current) void run(lastQuestion.current);
  }
  async function connectFromInput(text) {
    setInput('');
    append({role:'user',text:'•••••••• (Token)',secret:true});
    setBusy(true);
    try {await connect(awaiting,text);}
    catch (err) {append({role:'assistant',error:true,text:err.message});}
    finally {setBusy(false);}
  }
  function reset() {
    cancel(false); setThread([]); setInput('');
  }
  async function run(prompt,app,option) {
    if (!prompt || pending.current) return;
    const controller=new AbortController();
    const signal=controller.signal;
    pending.current={controller};setBusy(true);
    if (!app && !option) {setInput('');lastQuestion.current=prompt;}
    const history=thread.filter(m=>!m.error && !m.secret && spokenText(m)).slice(-6).map(m=>({role:m.role,text:spokenText(m).slice(0,500)}));
    append({role:'user',text:prompt});
    try {
      let response;
      if (option) response=fromBlocks(await post('/api/chat/choose',{id:option.id},signal));
      else if (app) response=await openInChat(app.id,call,signal);
      else response=(await matchCommand(prompt,call,signal,activeId)) ?? await answerFreeQuestion(prompt,call,signal,history);
      if (!signal.aborted) {
        append({role:'assistant',...response});
        if (response.navigated) onNavigate();
      }
    } catch (err) {
      if (!signal.aborted) append({role:'assistant',error:true,text:err instanceof TypeError?'Die Verbindung ist unterbrochen. Versuche es noch einmal.':(err.message || 'Das hat nicht geklappt.'),retry:app||option?null:prompt});
    } finally {
      if (pending.current?.controller===controller) {pending.current=null;setBusy(false);}
    }
  }
  return {thread,input,setInput,busy,reset,cancel,connected,awaiting,connect,
    send:text=>awaiting && looksLikeToken(text.trim()) ? connectFromInput(text.trim()) : run(text.trim().slice(0,500)),pick:app=>run('Öffne '+app.name,app),
    choose:option=>run(option.label.slice(0,500),null,option)};
}
