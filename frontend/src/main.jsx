import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { flushSync } from 'react-dom';
import { accountRequest, useSession } from './session';  // First: adds the sign-in token to API requests.
import { useHubTools } from './assistant/useHubTools';
import { getApps } from './api';
import { AppCard } from './AppCard';
import { CategoryRow, handleTvNavigation } from './CategoryRow';
import { CatalogTools, CatalogState } from './CatalogTools';
import { HubNav } from './HubNav';
import { Icon } from './Icon';
import { AddApp } from './AddApp';
import { AdminSettings } from './AdminSettings';
import { AccountPanel } from './AccountPanel';
import { InviteAccept } from './InviteAccept';
import { RemoveApp } from './RemoveApp';
import { Director } from './Director';
import { ReorderApps } from './ReorderApps';
import { HubChat } from './HubChat';
import { Spotlight } from './Spotlight';
import { Tour } from './tour/Tour';
import { finishTour, tourDone } from './tour/tourStorage';
import { useAppearance } from './themes/useAppearance';
import { loadIds, saveIds, rememberRecent, toggleFavorite } from './navigation';
import { appFrame, transition } from './transition';
import './styles.css';

function App() {
  const appearance = useAppearance();
  const [apps,setApps] = useState([]);
  // An invitation link: /?einladung=<token>
  // An invitation link: /einladung/<token> (older links: /?einladung=<token>)
  const [inviteToken,setInviteToken] = useState(()=>location.pathname.match(/^\/einladung\/([A-Za-z0-9_-]+)\/?$/)?.[1] || new URLSearchParams(location.search).get('einladung'));
  function closeInvite() {
    history.replaceState(history.state, '', '/');
    setInviteToken(null);
  }
  const [status,setStatus] = useState('loading');
  const [attempt,setAttempt] = useState(0);
  const [openIds,setOpenIds] = useState([]);
  const [focusId,setFocusId] = useState(null);
  const [choosing,setChoosing] = useState(false);
  const [panel,setPanel] = useState(null);
  const [tv,setTV] = useState(false);
  const [chat,setChat] = useState(false);
  const [tour,setTour] = useState(false);
  const [query,setQuery] = useState('');
  const [category,setCategory] = useState('');
  const [scope,setScope] = useState('all');
  const [favorites,setFavorites] = useState(()=>loadIds('dkhub-favorites'));
  const userId = useSession().user?.id;
  // Signed in: favorites belong to the person (all devices). Signed out: to this browser.
  useEffect(()=>{
    if(!userId){setFavorites(loadIds('dkhub-favorites'));return;}
    let current=true;
    accountRequest('/api/accounts/favorites',undefined,'GET').then(async data=>{
      let ids=data.ids;
      // First sign-in on this account: take over what this browser had starred.
      if(!data.stored){ids=loadIds('dkhub-favorites');if(ids.length)await accountRequest('/api/accounts/favorites',{ids},'PUT');}
      if(current)setFavorites(ids);
    }).catch(()=>{});
    return ()=>{current=false;};
  },[userId]);
  // Saved on change only, never by an effect: signing out must not copy a person's list into this browser.
  function storeFavorites(ids) {
    setFavorites(ids);
    if(userId) accountRequest('/api/accounts/favorites',{ids},'PUT').catch(()=>{});
    else saveIds('dkhub-favorites',ids);
  }
  const [recent,setRecent] = useState(()=>loadIds('dkhub-recent'));
  // Library layout: all apps as a grid (default) or one scrolling row per category. Belongs to this browser.
  const [layout,setLayoutState] = useState(()=>{try{return localStorage.getItem('dkhub-layout')==='rows'?'rows':'grid';}catch{return 'grid';}});
  const setLayout = next => {setLayoutState(next);try{localStorage.setItem('dkhub-layout',next);}catch{/* Storage may be disabled. */}};
  const routed = useRef(false);
  const cards = useRef(null);
  const catalogHeading = useRef(null);
  const lastLaunch = useRef(null);
  const lastChatTrigger = useRef(null);
  const section = panel?.name;
  const selected = apps.find(a=>a.id===focusId && openIds.includes(a.id));
  const viewer = Boolean(selected && !choosing && !section);
  const inLibrary = !section && !viewer;
  const categories = [...new Set(apps.map(a=>a.category))].sort((a,b)=>a.localeCompare(b,'de'));
  const currentCategory = categories.includes(category)?category:'';
  const needle = query.trim().toLocaleLowerCase('de');
  const matches = a=>(scope!=='favorites'||favorites.includes(a.id)) && (!currentCategory||a.category===currentCategory) &&
    (!needle || [a.name,a.description,a.manifest,a.category].join(' ').toLocaleLowerCase('de').includes(needle));
  const byCategory = new Map(categories.map(c=>[c,[]]));
  const visibleIds = new Set();
  for (const a of apps) {
    byCategory.get(a.category).push(a);
    if (viewer ? openIds.includes(a.id) : matches(a)) visibleIds.add(a.id);
  }
  useEffect(()=>saveIds('dkhub-recent',recent),[recent]);
  useEffect(()=>{
    const abort = new AbortController();
    setStatus('loading');
    getApps(abort.signal).then(list=>{setApps(list);setStatus('ready');}).catch(e=>{if(e.name!=='AbortError')setStatus('error');});
    return ()=>abort.abort();
  },[attempt]);
  useEffect(()=>{
    if(status!=='ready')return;
    function sync() {
      const slug = location.pathname.replace(/^\/|\/$/g,'');
      const app = apps.find(a=>a.route===slug);
      setPanel(null); setChoosing(false); setOpenIds(app?[app.id]:[]); setFocusId(app?.id||null);
    }
    if(!routed.current) {routed.current=true;sync();}
    window.addEventListener('popstate',sync);
    return ()=>window.removeEventListener('popstate',sync);
  },[status,apps]);
  // New visitors get the tour once, on the start page only, never over a deep-linked app.
  useEffect(()=>{
    if(status==='ready' && location.pathname==='/' && !tourDone())setTour(true);
  },[status]);
  function startTour() {home(false);resetFilter();setChat(false);setTV(false);setTour(true);}
  function closeTour() {finishTour();setTour(false);}
  useEffect(()=>{
    if(category && !apps.some(a=>a.category===category))setCategory('');
  },[apps,category]);

  function navigate(url,replace=false) {
    if(location.pathname!==url) history[replace?'replaceState':'pushState']({},'',url);
  }
  function resetFilter() {setQuery('');setCategory('');setScope('all');}
  function focusVisibleTile(id) {
    const tiles = [...(cards.current?.querySelectorAll('.category-row:not([hidden]) .card:not([hidden]) [data-tv-card]') || [])];
    const target = tiles.find(tile => tile.dataset.appId === id) || tiles[0] || catalogHeading.current;
    target?.focus({preventScroll:true});
    target?.scrollIntoView({block:'nearest', inline:'nearest'});
  }
  function focusTile(id) { requestAnimationFrame(() => focusVisibleTile(id)); }
  // Choose the initial TV target before paint. A later animation frame could
  // otherwise take focus back just after the first press on a remote.
  useLayoutEffect(() => { if (tv) focusVisibleTile(); }, [tv]);
  function home(restore=true) {
    setPanel(null);setOpenIds([]);setFocusId(null);setChoosing(false);navigate('/');
    if (restore && (selected || tv)) focusTile(lastLaunch.current||focusId);
  }
  function openApp(app,fromAssistant=false) {
    if (app.mode!=='embed' && !fromAssistant) {setRecent(ids=>rememberRecent(ids,app.id));return;}
    const next = choosing && !fromAssistant?[...new Set([...openIds,app.id])]:[app.id];
    if(next.length>4)return;
    lastLaunch.current=app.id;
    if (app.mode==='embed') setRecent(ids=>rememberRecent(ids,app.id));
    setPanel(null);setChoosing(false);setOpenIds(next);setFocusId(app.id);
    if(app.route)navigate('/'+app.route);
    if(tv && !fromAssistant)requestAnimationFrame(()=>document.querySelector('.back-to-library')?.focus());
  }
  function closeApp(id,restoreFocus=true) {
    const next = openIds.filter(x=>x!==id);
    const focus = id===focusId?next.at(-1):focusId;
    setOpenIds(next);setFocusId(focus||null);
    const app = apps.find(a=>a.id===focus);
    navigate(app?.route?'/'+app.route:'/',true);
    if(!focus && restoreFocus)focusTile(id);
  }
  function manage(name,app=null,keepAssistant=false,back=null) {
    setPanel({name,app,back});setChoosing(false);if(!keepAssistant)setChat(false);
    if(name!=='edit' && name!=='remove') {setOpenIds([]);setFocusId(null);navigate('/');}
    window.scrollTo(0,0);
  }
  // Return to the panel that opened a form, such as the service list.
  function leavePanel() { setPanel(panel?.back?{name:panel.back}:null); }
  function onSave(app) {
    if(section==='edit') {
      setApps(list=>list.map(a=>a.id===app.id?app:a));
      if(focusId===app.id && app.route)navigate('/'+app.route,true);
    } else {
      setApps(list=>[...list,app]);setStatus('ready');resetFilter();
    }
    leavePanel();
  }
  function onRemove(id) {
    setApps(list=>list.filter(a=>a.id!==id));storeFavorites(favorites.filter(i=>i!==id));setRecent(ids=>ids.filter(i=>i!==id));
    if(openIds.includes(id))closeApp(id);
    setPanel(null);
  }
  function toggleTV() {
    if(!tv){ home(false);setTV(true); }
    else {
      setTV(false);
      requestAnimationFrame(()=>{
        const rail = document.querySelector('.sidebar [aria-label="TV-Modus"]');
        const target = rail?.getClientRects().length ? rail : document.querySelector('.mobile-bar [aria-label="Navigation öffnen"]');
        target?.focus();
      });
    }
  }
  function favorite(id) {storeFavorites(toggleFavorite(favorites,id));}
  function openChat() {
    if(chat) {closeChat();return;}
    lastChatTrigger.current=document.activeElement;setChat(true);
  }
  function closeChat(restore=true) {
    setChat(false);
    requestAnimationFrame(()=>{
      const trigger=lastChatTrigger.current;
      const target=restore ? (trigger?.isConnected && trigger.getClientRects().length ? trigger :
        [...document.querySelectorAll('[data-assistant-toggle]')].find(el=>el.getClientRects().length)) :
        (document.querySelector('.back-to-library') || document.getElementById('content'));
      target?.focus({preventScroll:true});
    });
  }
  // Clicks change the view softly. An embedded app grows out of the picture that was clicked.
  function launch(app,from=appFrame(app.id)) {
    if(app.mode!=='embed'){openApp(app);return;}
    transition(()=>openApp(app),{from,to:()=>appFrame(app.id)});
  }
  // Leaving an app lets it shrink back to its card.
  function shrink(id,update) {
    transition(update,{from:id?appFrame(id):null,to:()=>{
      const card=appFrame(id);
      card?.scrollIntoView({block:'nearest',inline:'nearest'});
      return card;
    }});
  }
  const goHome=()=>shrink(viewer?selected.id:null,()=>home());
  const show=(name,app=null,back=null)=>transition(()=>manage(name,app,false,back));
  const closePanel=()=>transition(()=>setPanel(null));
  const soft=setter=>value=>transition(()=>setter(value));
  const activeId=viewer?selected.id:null;
  const tools=useHubTools({apps,favorites,recent,status,panel:section,activeId,
    close:id=>flushSync(()=>closeApp(id,false)),
    open:app=>flushSync(()=>openApp(app,true)),
    home:()=>flushSync(()=>{home(false);resetFilter();}),
    add:()=>flushSync(()=>manage('add',null,true)),
  });
  const viewerActions = selected && <>
    <button className="button quiet back-to-library" onClick={goHome}><Icon name="back" size={17}/><span>Übersicht</span></button>
    <strong className="viewer-title">{selected.name}</strong>
    <button className="button secondary compact-button" onClick={()=>transition(()=>{setChoosing(true);resetFilter();if(tv)focusTile();})} disabled={openIds.length>=4} aria-label={'+ Fenster ('+openIds.length+'/4)'}><Icon name="plus" size={15}/>Fenster <small>{openIds.length}/4</small></button>
    <button className="icon-button" aria-pressed={favorites.includes(focusId)} aria-label={favorites.includes(focusId)?'Aus Favoriten entfernen':'Zu Favoriten hinzufügen'} onClick={()=>favorite(focusId)}><Icon name="star" size={17} filled={favorites.includes(focusId)}/></button>
  </>;
  // Carry on with the last opened app, otherwise the first favorite. Only on the unfiltered start page.
  const recentApp = recent.map(id=>apps.find(a=>a.id===id)).find(Boolean);
  const spotlightApp = recentApp || favorites.map(id=>apps.find(a=>a.id===id)).find(Boolean);
  const showSpotlight = spotlightApp && !viewer && !tv && !choosing && scope==='all' && !needle && !currentCategory;
  return <div className={'shell'+(chat?' with-assistant':'')+(tv?' tv-mode':'')+(viewer?' viewer':'')}>
    <a className="skip-link" href="#content">Zum Inhalt</a>
    <HubNav apps={apps} favorites={favorites} recent={recent} selected={selected} panel={section} onPanel={show} onHome={goHome} tvMode={tv} onTv={toggleTV} onOpen={app=>launch(app)} onChat={()=>transition(openChat)} chatOpen={chat} theme={appearance.visible} inLibrary={inLibrary}/>
    <main id="content" tabIndex={-1} className={viewer?'main viewer-main':'main'}>
      {inviteToken && <InviteAccept token={inviteToken} onDone={closeInvite}/>}
      {section==='account' && !inviteToken && <AccountPanel onClose={closePanel}/>}
      {section==='admin' && <AdminSettings onClose={closePanel} appearance={appearance} onStartTour={startTour}/>}
      {section==='sort' && <ReorderApps apps={apps} onCancel={closePanel} onSaved={ordered=>transition(()=>{setApps(ordered);setPanel(null);resetFilter();})}/>}
      {section==='director' && <Director apps={apps} favorites={favorites} onFavorite={favorite} onConfigure={app=>show('edit',app,'director')} onOpen={app=>launch(app,document.activeElement?.closest('.service-card'))} onClose={closePanel} onCatalogChanged={async()=>setApps(await getApps())}/>}
      {(section==='edit'||section==='add') && <AddApp key={panel.app?.id||'new'} app={panel.app} categories={categories} onCancel={()=>transition(leavePanel)} onAdded={app=>transition(()=>onSave(app))}/>}
      {section==='remove' && <RemoveApp app={panel.app} onCancel={closePanel} onRemoved={id=>transition(()=>onRemove(id))}/>}
      {viewer && (openIds.length>1 || selected.mode==='external') && <div className="viewer-toolbar">{viewerActions}</div>}
      {viewer && selected.mode==='external' && <div className="catalog-state"><Icon name="external"/><h2>{selected.name}</h2><p>Diese Anwendung öffnet in einem eigenen Tab.</p><a className="button primary" href={selected.url} onClick={()=>openApp(selected)} target="_blank" rel="noopener noreferrer">Im neuen Tab öffnen</a></div>}
      <div className={'catalog'+(viewer?' in-app':'')+(layout==='grid' && !tv && !viewer?' layout-grid':'')} hidden={!!section || Boolean(inviteToken) || (viewer && selected.mode==='external')}>
        {!viewer && <div ref={catalogHeading} tabIndex={-1}>
          {tv && <div className="tv-tools"><span><Icon name="tv" size={18}/> TV-Modus</span><button className="button quiet tv-exit" onKeyDown={e=>{if(e.key==='ArrowDown'){e.preventDefault();focusTile();}}} onClick={toggleTV}>TV-Modus beenden</button></div>}
          <CatalogTools count={apps.length} categories={categories} category={currentCategory} setCategory={soft(setCategory)} query={query} setQuery={setQuery} choosing={choosing} onBack={()=>transition(()=>setChoosing(false))} onAdd={()=>show('add')} layout={layout} setLayout={setLayout} scope={scope} setScope={soft(setScope)} favoriteCount={apps.filter(a=>favorites.includes(a.id)).length} status={status}/>
          {showSpotlight && <Spotlight key={spotlightApp.id} app={spotlightApp} reason={recentApp?'Weitermachen':'Dein Favorit'} theme={appearance.visible} favorite={favorites.includes(spotlightApp.id)} onOpen={e=>launch(spotlightApp,e.currentTarget.closest('.spotlight'))} onFavorite={()=>favorite(spotlightApp.id)}/>}
        </div>}
        <div ref={cards} className="cards" data-windows={openIds.length} onKeyDown={tv && !viewer?e=>handleTvNavigation(e,toggleTV):undefined}>
          {categories.map(group=>{
            const list=byCategory.get(group), n=list.filter(a=>visibleIds.has(a.id)).length;
            return <CategoryRow key={group} name={group} visibleCount={n} hidden={!n} viewing={viewer}>
              {list.map(app=><AppCard key={app.id} app={app} theme={appearance.visible} active={viewer && openIds.includes(app.id)} hidden={!visibleIds.has(app.id)}
                soloControls={viewer && openIds.length===1?viewerActions:null} favorite={favorites.includes(app.id)} onOpen={()=>launch(app)} onFavorite={()=>favorite(app.id)}
                onRemove={()=>show('remove',app)} onEdit={()=>show('edit',app)} onClose={()=>shrink(app.id,()=>closeApp(app.id))} onFocus={()=>{setFocusId(app.id);if(app.route)navigate('/'+app.route,true);}}/>)}
            </CategoryRow>;
          })}
        </div>
        {!viewer && <CatalogState status={status} total={apps.length} visible={visibleIds.size} favoritesOnly={scope==='favorites'} retry={()=>setAttempt(n=>n+1)} reset={()=>transition(resetFilter)} add={()=>show('add')}/>}
      </div>
    </main>
    <HubChat activeId={activeId} visible={chat} onClose={restore=>transition(()=>closeChat(restore))} apps={apps} tools={tools} onExternal={openApp} context={section?'Verwaltung':selected?.name || 'App-Bibliothek'}/>
    {tour && <Tour onClose={closeTour}/>}
  </div>;
}

createRoot(document.getElementById('root')).render(<App/>);

// Installable app (PWA). Browsers allow service workers only over HTTPS or on localhost; over plain
// http the iPhone still offers "Zum Home-Bildschirm" through the apple-* tags in index.html.
if ('serviceWorker' in navigator && window.isSecureContext) {
  window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => {}));
}
