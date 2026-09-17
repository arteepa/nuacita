'use strict';
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let state = null, sessions = [], selected = null, filter = 'real', timezone = 'America/Hermosillo';
let detail = null, online = false, lastSuccess = 0, busy = false, detailSignature = '', lastActive = null;
let statusReceivedAt = 0, listSignature = '', openingTest = false, pushSubscription = null, lastConnectionProblem = null;
const noteDrafts=new Map(), reviewDrafts=new Map(), playbackContexts=new Set();
function reviewValues(form) {
  const f=new FormData(form);
  return {review:f.get('review'),corrected_label:f.get('corrected_label'),note:f.get('note'),author:f.get('author'),pinned:f.has('pinned')};
}
const names = {bark:'Posible ladrido',howl:'Posible aullido',whimper:'Posible quejido canino',sample:'Muestra de micrófono'};
const reviewNames = {pending:'Sin revisar',nua:'Confirmado: Nua',other:'Otro sonido',uncertain:'Identidad incierta'};
const kindNames = {quiet:'Sin detecciones',detected:'Con detecciones',unknown:'Sin información',paused:'Pausado'};
function duration(n) {
  n = Math.max(0, Math.round(n || 0));
  if (n < 60) return `${n} s`;
  if (n < 3600) return `${Math.floor(n/60)} min ${n%60 ? `${n%60} s` : ''}`.trim();
  return `${Math.floor(n/3600)} h ${Math.floor(n%3600/60)} min`;
}
function clock(n, full=false) {
  return new Intl.DateTimeFormat('es-MX', {timeZone:timezone, ...(full?{day:'numeric',month:'short'}:{}),hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(n*1000));
}
function message(text, error=false) {
  const box=$('#message'); box.textContent=text; box.classList.toggle('error',error); box.hidden=false;
  clearTimeout(message.timer); message.timer=setTimeout(()=>box.hidden=true,error?18000:9000);
}
async function api(path, options={}) {
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(),options.long?120000:12000);
  try {
    const headers = options.body && typeof options.body==='string' ? {'Content-Type':'application/json'} : {};
    const response = await fetch(path,{...options,headers:{...headers,...options.headers},signal:controller.signal});
    let data;
    try { data=await response.json(); } catch { throw Error('El servidor devolvió una respuesta que no pudimos leer.'); }
    if (!response.ok) {
      let reason=data.detail;
      if (Array.isArray(reason)) reason=reason.map(x=>x.msg).join(' · ');
      throw Error(reason || 'La operación no se completó.');
    }
    return data;
  } catch (e) {
    if (e.name==='AbortError' || e instanceof TypeError) throw Error('No hay respuesta de la Raspberry. Comprueba el túnel SSH o la conexión.');
    throw e;
  } finally { clearTimeout(timer); }
}
async function action(button, work) {
  if (button.disabled) return;
  button.disabled=true;
  try { await work(); } catch(e) { message(e.message,true); }
  finally { button.disabled=false; }
}
function routeState() {
  const [candidate,query='']=location.hash.slice(1).split('?');
  const name=['bitacora','historial','probar','ajustes'].includes(candidate)?candidate:'bitacora';
  return {name,params:new URLSearchParams(query)};
}
function currentView() {
  return routeState().name;
}
function announceConnection(stale) {
  const firstUpdate=lastConnectionProblem===null;
  if(!firstUpdate && lastConnectionProblem===stale) return;
  lastConnectionProblem=stale;
  if(stale || !firstUpdate) $('#connection-announcement').textContent=stale?'Sin conexión con la Raspberry.':'Conexión con la Raspberry restablecida.';
}
function homeSession() {
  return state?.active?.id || sessions.find(s=>s.source!=='wav' && s.mode!=='calibration')?.id || null;
}
function syncHome() {
  const sid=homeSession();
  $('#home-detail').classList.toggle('live-detail',!!state?.active);
  if(sid) {
    if(selected!==sid) {selected=sid;detailSignature='';}
  } else {
    selected=null;detail=null;detailSignature='';
    $('#session-detail').innerHTML='<div class="empty"><h2>Aún no hay salidas</h2><p>Usa «Salimos» para empezar a registrar sonidos.</p></div>';
  }
}
function view() {
  const route=routeState(),name=route.name;
  const linkedSession=name==='historial'?route.params.get('session'):null;
  if(linkedSession) {selected=linkedSession;detailSignature='';}
  window.scrollTo({top:0,behavior:'instant'});
  $$('.view').forEach(x=>x.hidden=x.id!==`view-${name}`);
  $$('.nav a').forEach(x=>x.dataset.view===(name==='probar'?'ajustes':name)?x.setAttribute('aria-current','page'):x.removeAttribute('aria-current'));
  if(name==='bitacora' || name==='historial') {
    $(name==='bitacora'?'#home-detail':'#history-detail').append($('#session-detail'));
    detailSignature='';
    if(name==='bitacora') syncHome();
    if(name==='historial' && linkedSession) $('#view-historial').classList.add('show-detail');
    else if(name==='historial' && !openingTest) $('#view-historial').classList.remove('show-detail');
    openingTest=false;
    renderSessions();
    loadDetail(true).catch(e=>message(e.message,true));
  }
  if(name==='probar') diagnostics().catch(e=>message(e.message,true));
  if(name==='ajustes') loadSettings().catch(e=>message(e.message,true));
}
function renderState() {
  if(!state) return;
  const active=state.active;
  const stale=!online || Date.now()-lastSuccess>6000;
  const titles={idle:'Lista para salir',paused:'Captura en pausa',unknown:'Sin información',quiet:'Sin detecciones',detected:'Vocalizaciones detectadas'};
  const k=stale?'unknown':state.state;
  let visibleState=stale?'offline':k;
  $('#state-title').textContent=stale?'Sin conexión':titles[k] || 'Sin información';
  $('#state-reason').textContent=stale?'No podemos confirmar el estado actual. El servidor podría seguir capturando; comprueba la conexión antes de iniciar otra sesión.':state.reason;
  if(!stale && !state.model_ready) {visibleState='unknown';$('#state-title').textContent='Detector no disponible';$('#state-reason').textContent='Revisa el equipo en Ajustes → Probar audio.';}
  $('#state-reason').hidden=!stale && !['unknown','paused'].includes(k) && state.model_ready;
  $('#app-status').classList.toggle('offline',stale);
  $('#state-dot').className=`state-dot ${visibleState}`;
  announceConnection(stale);
  $('#operation').textContent=active?(active.status==='paused'?'Sesión pausada':active.mode==='calibration'?'Prueba de micrófono':active.source==='wav'?'Analizando archivo':'Sesión activa'):'Sin sesión';
  $('#source-badge').hidden=active?.source!=='wav';
  $('#last-update').textContent=state.last_analysis?`Último análisis: ${clock(state.last_analysis)} · ${Math.max(0,Math.round(Date.now()/1000-state.last_analysis))} s atrás`:'Todavía no hay un análisis de esta sesión.';
  $('#start-controls').hidden=!!active;
  $('#active-controls').hidden=!active;
  $('#start').disabled=stale || !state.model_ready;
  $('#finish').disabled=stale;
  $('#pause').disabled=stale;
  $('#finish').textContent=active?.source==='wav'?'Terminar prueba':active?.mode==='calibration'?'Terminar muestra':'Regresamos';
  $('#pause').hidden=active?.source==='wav' || active?.mode==='calibration';
  $('#pause').textContent=active?.status==='paused'?'Reanudar':'Pausar';
  const seconds=active?Math.max(0,state.server_time-active.start+(Date.now()-statusReceivedAt)/1000):0;
  $('#elapsed').textContent=active?duration(seconds):'';
  $('.session-clock').hidden=!active;
  $('#session-context').hidden=$('#state-reason').hidden && !active;
  $('#notification-state').textContent=state.notifications_enabled?'Avisos activados':'Avisos desactivados';
}
function sessionTitle(s) {
  if(s.source==='wav') return 'Prueba con archivo WAV';
  if(s.mode==='calibration') return 'Prueba de micrófono';
  return s.mode==='training'?'Salida de entrenamiento':'Ausencia';
}
function renderSessions() {
  const items=sessions.filter(s=>filter==='all' || (filter==='test')===(s.source==='wav'||s.mode==='calibration'));
  const html=items.length?items.map(s=>`<button class="session-item ${s.id===selected?'selected':''}" data-sid="${s.id}" ${s.id===selected?'aria-current="true"':''}><span><strong>${esc(clock(s.start,true))}${s.end===null?' · En curso':''}</strong><span class="session-meta">${sessionTitle(s)} · ${duration(s.summary.total)}</span></span><span class="session-count">${s.summary.episodes}<small>${s.summary.episodes===1?'episodio':'episodios'}</small></span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg></button>`).join(''):`<div class="empty"><p>${filter==='test'?'Aún no hay pruebas.':'Aún no hay ausencias.'}</p>${filter==='test'?'<a class="text-link" href="#probar">Probar audio</a>':'<a class="text-link" href="#bitacora">Ir a Ahora</a>'}</div>`;
  if(html===listSignature) return;
  listSignature=html;
  const focused=document.activeElement?.dataset?.sid;
  $('#session-list').innerHTML=html;
  if(focused) $$('#session-list [data-sid]').find(x=>x.dataset.sid===focused)?.focus({preventScroll:true});
  $$('#session-list [data-sid]').forEach(b=>b.onclick=()=>selectSession(b.dataset.sid));
}
async function selectSession(sid) {
  if(location.hash!=='#historial') history.replaceState(null,'','#historial');
  selected=sid; detailSignature=''; renderSessions();
  $('#session-detail').innerHTML='<p class="muted" role="status">Cargando sesión…</p>';
  $('#view-historial').classList.add('show-detail');
  try { await loadDetail(true); $('#session-detail').focus({preventScroll:true}); } catch(e) { $('#session-detail').innerHTML='<p class="inline-error">No se pudo cargar la sesión. Vuelve al historial e inténtalo otra vez.</p>';message(e.message,true); }
}
function notificationText(notification) {
  return {accepted:'aceptado; recepción no confirmada',partial:'aceptado en algunos dispositivos',pending:'pendiente',failed:'falló el envío',expired:'caducado',suppressed:'agrupado',cancelled:'cancelado'}[notification.state]||notification.state;
}
function reviewForm(e,{compact=false,time=''}={}) {
  e={...e,...(reviewDrafts.get(e.id)||{})};
  const option=(value,label)=>`<option value="${value}" ${e.review===value?'selected':''}>${label}</option>`;
  const context=compact?`<div class="review-context"><p class="hint">Hora: ${time}</p>${e.label==='sample'?'':e.clips.filter(c=>c.available).map((c,i)=>`<button class="text-button" data-clip-context="${c.id}" aria-controls="audio-${c.id}">Escuchar con contexto${e.clips.length>1?' · parte '+(i+1):''}</button>`).join('')}${e.notification?`<p class="hint">Aviso: ${esc(notificationText(e.notification))}</p>`:''}</div>`:'';
  return `<details ${reviewDrafts.has(e.id)?'open':''}><summary>Revisar<span class="review-summary">${reviewNames[e.review]}${e.pinned?' · Conservado':''}</span></summary><div class="review-downloads">${context}<p class="hint">Episodio de ${duration(e.end-e.start)}.</p>${e.clips.filter(c=>c.available).map((c,i)=>`${e.label!=='sample'?`<a href="/api/clips/${c.id}" download="nua-${c.id}.wav">Descargar audio${e.clips.length>1?' · parte '+(i+1):''}</a>`:''}<a href="/api/clips/${c.id}?context=true" download="nua-${c.id}-original.wav">Descargar original${e.clips.length>1?' · parte '+(i+1):''} · ${duration(c.seconds)} con contexto</a>`).join('')}</div><form class="review-form" data-eid="${e.id}"><div class="form-grid"><label>¿Quién se escucha?<select name="review">${option('pending','Sin revisar')}${option('nua','Nua')}${option('other','Otro sonido')}${option('uncertain','No estoy seguro')}</select></label><label>Tipo de sonido<select name="corrected_label">${[['','Sin corregir'],['bark','Ladrido'],['howl','Aullido'],['whimper','Quejido'],['other','Otro']].map(([v,l])=>`<option value="${v}" ${e.corrected_label===v?'selected':''}>${l}</option>`).join('')}</select></label></div><label>Nota<textarea name="note" maxlength="2000" placeholder="Por ejemplo: había un perro afuera.">${esc(e.note)}</textarea></label><label>Revisado por<input name="author" value="${esc(e.author)}" maxlength="80" placeholder="Tu nombre (opcional)"></label><label class="check"><input name="pinned" type="checkbox" ${e.pinned?'checked':''}><span>Conservar este clip para calibrar</span></label><button class="button secondary" type="submit">Guardar revisión</button><span class="review-result" role="status">${reviewDrafts.has(e.id)?' Sin guardar':''}</span></form></details>`;
}
function quickReviewButton(e) {
  return `<button class="button primary quick-review" type="button" data-quick-review="${e.id}" aria-label="Confirmar la identificación y marcar como Nua">Es Nua</button>`;
}
function clipPlayer(c,e,i,showContext=true) {
  if(!c.available) return '<p>Clip eliminado por retención.</p>';
  const context=e.label==='sample'||playbackContexts.has(c.id);
  return `<div class="clip-player">${e.clips.length>1?`<p>Parte ${i+1}</p>`:''}<audio id="audio-${c.id}" controls preload="none" aria-label="Escuchar ${esc(names[e.label]||'episodio')}, parte ${i+1}${context?', con contexto':''}"><source src="/api/clips/${c.id}${context?'?context=true':''}" type="audio/wav"></audio>${showContext&&e.label!=='sample'?`<button class="text-button" data-clip-context="${c.id}" aria-controls="audio-${c.id}">${context?'Escuchar recorte':'Escuchar con contexto'}</button>`:''}<p class="inline-error playback-error" role="status" hidden></p></div>`;
}
function renderDetail(data) {
  detail=data;
  const {session:s,summary:m,episodes:eps,intervals}=data;
  const home=currentView()==='bitacora';
  const isLatestAbsence=home && !state?.active && s.mode==='absence';
  const detailTitle=isLatestAbsence ? 'Última ausencia' : sessionTitle(s);
  const listedEpisodes=home?eps.filter(e=>e.review==='pending'):eps;
  const episodeCount=listedEpisodes.length;
  const analyzed=m.seconds.quiet+m.seconds.detected;
  const detectedPercent=analyzed?Math.round(m.seconds.detected/analyzed*100):null;
  const quietPercent=detectedPercent===null?null:100-detectedPercent;
  const emptyEpisodes='<div class="empty compact"><p>Sin sonidos detectados en esta sesión.</p><small>Esto no demuestra calma; el detector puede omitir sonidos.</small></div>';
  const firstDetection=m.first_detection===null?(s.end?'Ninguna':'Aún no hay'):duration(m.first_detection);
  const percentage=value=>value===null?'—':`${value}%`;
  const reason=s.finish_reason==='interrupted'?'Sesión interrumpida por un reinicio; no se reanudó la grabación automáticamente.':s.finish_reason==='service_stopped'?'Sesión cerrada al detener el servicio.':'';
  const episodeItems=listedEpisodes.length?[...listedEpisodes].sort((a,b)=>b.start-a.start).map(e=>{
    const time=s.source==='wav'?'+'+duration(e.start-s.start):clock(e.start);
    return `<article id="episode-${esc(e.id)}" class="episode" tabindex="-1"><div class="episode-head"><h3>${names[e.label]||'Posible vocalización'}</h3>${home?quickReviewButton(e):`<time>${time}</time>`}</div><p class="episode-duration">${e.label==='sample'?'Muestra de micrófono':`${duration(e.detected_seconds)} con detecciones`}</p><span class="review-badge" hidden>${reviewNames[e.review]}${e.pinned?' · Conservado':''}</span>${e.clips.length?e.clips.map((c,i)=>clipPlayer(c,e,i,!home)).join(''):`<p>${e.clip_error?'No se pudo guardar el clip.':s.end?'Sin clip disponible.':'Preparando clip…'}</p>`}${e.clip_error?`<p class="inline-error">${esc(e.clip_error)}</p>`:''}${!home&&e.notification?`<p>Aviso: ${esc(notificationText(e.notification))}</p>`:''}${reviewForm(e,{compact:home,time})}</article>`;
  }).join(''):emptyEpisodes;
  const episodeSection=home&&!episodeCount?'':`
    <div class="section-title episode-title"><h2>${home?'Pendientes de catalogar':'Sonidos de la sesión'}</h2><span class="muted">${episodeCount} ${episodeCount===1?'sonido':'sonidos'}</span></div>
    <div class="episode-list">${episodeItems}</div>`;
  $('#session-detail').tabIndex=-1;
  $('#session-detail').innerHTML=`
    <div class="session-summary${isLatestAbsence?' latest-absence-card':''}">
      <div class="detail-title"><h2>${detailTitle}</h2>${s.source==='wav'||s.mode==='calibration'?'<span class="badge">Prueba</span>':''}<span class="detail-duration">${duration(m.total)}</span></div>
      <p class="detail-subtitle">${clock(s.start,true)}${s.end?' — '+clock(s.end):' · En curso'}${s.config.location?' · '+esc(s.config.location):''}</p>
      <div class="timeline-block">
        <div class="timeline" role="img" aria-label="Cobertura de la sesión: ${Object.entries(m.seconds).map(([k,v])=>`${kindNames[k]} ${duration(v)}`).join(', ')}"></div>
        <div class="timeline-key" aria-label="Clave de colores">${Object.keys(kindNames).map(k=>`<span><i class="legend-dot ${k}" aria-hidden="true"></i>${kindNames[k]}</span>`).join('')}</div>
      </div>
      <dl class="coverage-glance">
        <div><dt>Primera detección</dt><dd>${firstDetection}</dd></div>
        <div><dt>Del tiempo analizado</dt><dd class="detection-percentages"><span><strong>${percentage(detectedPercent)}</strong> con detecciones</span><span><strong>${percentage(quietPercent)}</strong> sin detecciones</span></dd></div>
      </dl>
      ${m.gaps_before_first?'<p class="coverage-warning">Hubo tiempo sin información antes; pudo existir actividad anterior.</p>':''}
      <details class="coverage-details"><summary><span>Más del resumen</span><span>${Math.round(m.coverage*100)}% analizado</span></summary><div class="summary-legend">${Object.entries(m.seconds).map(([k,v])=>`<div><span class="legend-dot ${k}"></span><span>${kindNames[k]}</span><strong>${duration(v)}</strong></div>`).join('')}</div><p class="summary-facts">${m.reviewed} revisados${m.episodes?' · Más largo: '+duration(m.longest_episode):''}</p><p class="hint">Los porcentajes comparan sólo el tiempo analizado. Sin detecciones no significa calma. El detector no identifica a Nua.</p></details>
      ${reason?'<p class="inline-error">'+esc(reason)+'</p>':''}
    </div>
    ${episodeSection}
    <details class="notes-details" ${noteDrafts.has(s.id)?'open':''}><summary>Notas${s.notes?' · 1':''}</summary><form class="notes" id="notes-form"><label for="notes">Lo que observaste<textarea id="notes" maxlength="4000" placeholder="Agrega una observación…">${esc(noteDrafts.has(s.id)?noteDrafts.get(s.id):s.notes)}</textarea></label><button type="submit" class="text-button">Guardar nota</button><span id="notes-result" class="note-saved" role="status">${noteDrafts.has(s.id)?'Sin guardar':''}</span></form></details>
    <details class="session-config"><summary>Opciones de sesión</summary><p class="hint">Micrófono: ${esc(s.config.device)}<br>Umbrales: ${s.config.threshold} / ${s.config.release_threshold} · Separación: ${s.config.gap_seconds} s<br>Quejidos: ${s.config.whimpers?'experimental, activado':'desactivados'} · Avisos: ${s.config.notifications?'activados':'desactivados'}</p><div class="detail-actions"><a href="/api/sessions/${s.id}/export" download>Exportar JSON</a>${s.end?'<button id="delete-session" class="text-button danger-text">Borrar sesión</button>':''}</div></details>`;
  $$('.clip-player').forEach(player=>{
    const audio=player.querySelector('audio');
    const error=player.querySelector('.playback-error');
    const showError=()=>{
      error.textContent='No se pudo cargar el audio. Comprueba la conexión o prueba la versión con contexto.';
      error.hidden=false;
    };
    audio.onerror=showError;
    audio.querySelector('source').onerror=showError;
  });
  $$('[data-clip-context]').forEach(button=>button.onclick=()=>{
    const cid=button.dataset.clipContext;
    const context=!playbackContexts.has(cid);
    if(context) playbackContexts.add(cid); else playbackContexts.delete(cid);
    const audio=document.getElementById(button.getAttribute('aria-controls'));
    const player=audio.closest('.clip-player');
    audio.pause();
    audio.src=`/api/clips/${cid}${context?'?context=true':''}`;
    const label=audio.getAttribute('aria-label').replace(/, con contexto$/, '');
    audio.setAttribute('aria-label',label+(context?', con contexto':''));
    player.querySelector('.playback-error').hidden=true;
    audio.load();
    button.textContent=context?'Escuchar recorte':'Escuchar con contexto';
  });
  $$('[data-quick-review]').forEach(button=>button.onclick=()=>action(button,async()=>{
    const episode=detail?.episodes.find(e=>e.id===button.dataset.quickReview);
    const draft=reviewDrafts.get(button.dataset.quickReview);
    const values={
      review:'nua',
      corrected_label:'',
      note:draft?.note ?? episode?.note ?? '',
      author:draft?.author ?? episode?.author ?? '',
      pinned:draft?.pinned ?? Boolean(episode?.pinned),
    };
    const label=button.textContent;
    button.textContent='Confirmando…';
    try {
      await api(`/api/episodes/${button.dataset.quickReview}/review`,{method:'PUT',body:JSON.stringify(values)});
    } catch (error) {
      button.textContent=label;
      throw error;
    }
    reviewDrafts.delete(button.dataset.quickReview);
    detailSignature='';
    await loadDetail(true);
    message('Marcado como Nua. El sonido se archivó en Historial.');
  }));
  const bar=$('.timeline');
  const timelineSeconds=Math.max(m.total,Number.EPSILON);
  intervals.filter(i=>i.kind!=='quiet').forEach(i=>{
    const start=Math.max(0,Math.min(timelineSeconds,i.start-s.start));
    const end=Math.max(start,Math.min(timelineSeconds,i.end-s.start));
    if(end===start) return;
    const el=document.createElement('span');
    el.className=`segment-${i.kind}`;
    el.style.left=`${start/timelineSeconds*100}%`;
    el.style.width=`${(end-start)/timelineSeconds*100}%`;
    el.title=`${kindNames[i.kind]}: ${duration(end-start)}`;
    el.setAttribute('aria-hidden','true');
    bar.append(el);
  });
  const linkedEpisode=routeState().params.get('episode');
  const episodeTarget=linkedEpisode?document.getElementById(`episode-${linkedEpisode}`):null;
  if(episodeTarget) requestAnimationFrame(()=>{episodeTarget.scrollIntoView({block:'start'});episodeTarget.focus({preventScroll:true});});
  $$('.review-form').forEach(form=>{
    form.oninput=()=>{
      reviewDrafts.set(form.dataset.eid,reviewValues(form));
      form.querySelector('.review-result').textContent=' Sin guardar';
    };
    form.onsubmit=e=>{e.preventDefault();action(form.querySelector('button'),async()=>{
      const values=reviewValues(form);
      await api(`/api/episodes/${form.dataset.eid}/review`,{method:'PUT',body:JSON.stringify(values)});
      const unchanged=JSON.stringify(reviewValues(form))===JSON.stringify(values);
      if(unchanged) reviewDrafts.delete(form.dataset.eid);
      if(unchanged && values.review!=='pending' && currentView()==='bitacora') {
        detailSignature='';
        await loadDetail(true);
        message('Revisión guardada. El sonido se archivó en Historial.');
        return;
      }
      form.querySelector('.review-result').textContent=reviewDrafts.has(form.dataset.eid)?' Cambios nuevos sin guardar':' Guardado';
      form.closest('.episode').querySelector('.review-summary').textContent=reviewNames[values.review]+(values.pinned?' · Conservado':'');
      message(values.review==='pending'?'Revisión guardada. El sonido sigue pendiente de catalogar.':'Revisión guardada.');
    });};
  });
  $('#notes').oninput=()=>{noteDrafts.set(s.id,$('#notes').value);$('#notes-result').textContent='Sin guardar';};
  $('#notes-form').onsubmit=e=>{e.preventDefault();action($('#notes-form button'),async()=>{
    const value=$('#notes').value;
    await api(`/api/sessions/${s.id}/notes`,{method:'PUT',body:JSON.stringify({notes:value})});
    if(noteDrafts.get(s.id)===value) noteDrafts.delete(s.id);
    $('#notes-result').textContent=noteDrafts.has(s.id)?'Cambios nuevos sin guardar':'Guardado';
    message('Nota guardada.');
  });};
  if($('#delete-session')) $('#delete-session').onclick=()=>{
    const dialog=$('#delete-dialog');dialog.returnValue='cancel';dialog.showModal();
    dialog.onclose=()=>{if(dialog.returnValue==='delete') action($('#delete-session'),async()=>{
      await api(`/api/sessions/${s.id}`,{method:'DELETE'}); noteDrafts.delete(s.id);eps.forEach(e=>reviewDrafts.delete(e.id)); selected=null;detail=null;detailSignature='';
      $('#session-detail').innerHTML='<div class="empty"><h2>Sesión eliminada.</h2><p>Elige otra sesión para revisar su registro.</p></div>';
      await poll();message('Sesión y clips eliminados.');
    });};
  };
}
async function loadDetail(force=false) {
  if(!selected) return;
  const sid=selected;
  const data=await api(`/api/sessions/${sid}`);
  if(sid!==selected) return;
  const signature=JSON.stringify(data);
  // Do not replace an audio player or an edited form under the user's hands.
  const interacting=(document.activeElement!==$('#session-detail') && $('#session-detail').contains(document.activeElement)) || $$('#session-detail details[open]').length || $$('#session-detail audio').some(x=>!x.paused);
  if(force || (!interacting && signature!==detailSignature)) {renderDetail(data); detailSignature=signature;}
}
async function poll() {
  if(busy) return; busy=true;
  try {
    const [next,list]=await Promise.all([api('/api/status'),api('/api/sessions')]);
    state=next; sessions=list;timezone=next.timezone; online=true;lastSuccess=Date.now();statusReceivedAt=Date.now();
    if(next.active && next.active.id!==lastActive) {
      selected=next.active.id;detailSignature='';
      filter=next.active.source==='wav'||next.active.mode==='calibration'?'test':'real';
      $$('.filters button').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.filter===filter)));
    }
    lastActive=next.active?.id||null;
    if(currentView()==='bitacora') syncHome();
    renderState();renderSessions();
    if(selected && ['bitacora','historial'].includes(currentView())) await loadDetail();
  } catch(e) {online=false;renderState(); if(!state) {$('#state-title').textContent='Sin conexión';$('#state-reason').textContent=e.message;$('#state-reason').hidden=false;$('#session-context').hidden=false;$('#app-status').classList.add('offline');$('#state-dot').className='state-dot offline';announceConnection(true);$('#start').disabled=true;}}
  finally {busy=false;}
}
async function diagnostics() {
  const d=await api('/api/diagnostics');
  $('#microphone-list').textContent=d.devices.length?d.devices.map(x=>`${x.name} · ${x.card}`).join(' / '):'Todavía no hay un micrófono de entrada conectado.';
  const values=[['Modelo de audio',d.model_ready?'YAMNet listo':'No disponible'],['Micrófono',d.devices.length?`${d.devices.length} disponible(s)`:'Pendiente de conectar'],['Último nivel',d.rms_db===null?'Sin muestra':`${d.rms_db} dBFS`],['Muestras saturadas',`${d.clipping_percent}%`],['Tiempo de análisis',d.inference_ms===null?'Sin medir':`${d.inference_ms} ms / bloque`],['Bloques descartados',d.dropped_blocks],['Espacio libre',`${Math.round(d.disk_free_mb/1024)} GB`],['Clips guardados',`${d.clip_mb} MB`],['Temperatura',d.temperature_c===null?'No disponible':`${d.temperature_c.toFixed(1)} °C`],['Cola de análisis',`${d.queue_size} / 4 bloques`],['Captura',d.active?.status==='active'?d.capture_error||'En curso':'Apagada'],['Privacidad','Procesamiento local']];
  $('#diagnostic-grid').innerHTML=values.map(([k,v])=>`<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('');
  $('#diagnostic-warning').textContent=d.model_error || d.capture_error || (d.digital_zero_seconds>30?(d.last_source==='wav'?'La última prueba WAV contiene silencio digital; no es una medición del micrófono.':'Hay silencio digital prolongado. Comprueba el micrófono; esto por sí solo no confirma una avería.'):(d.last_source==='wav'?'Las últimas mediciones corresponden a un archivo WAV de prueba, no al micrófono.':d.last_analysis?'Las últimas mediciones corresponden a la captura del micrófono.':'Todavía no hay mediciones de audio.'));
}
function isIOS() {
  return /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform==='MacIntel' && navigator.maxTouchPoints>1);
}
function isStandalone() {
  return window.matchMedia('(display-mode: standalone)').matches || navigator.standalone===true;
}
function applicationKey(value) {
  const padding='='.repeat((4-value.length%4)%4);
  const raw=atob((value+padding).replace(/-/g,'+').replace(/_/g,'/'));
  return Uint8Array.from(raw,c=>c.charCodeAt(0));
}
function subscriptionUsesKey(subscription,value) {
  const actual=subscription.options?.applicationServerKey;
  if(!actual) return true;
  const left=new Uint8Array(actual),right=applicationKey(value);
  return left.length===right.length && left.every((byte,index)=>byte===right[index]);
}
let serviceWorkerPromise=null;
function serviceWorker() {
  if(!serviceWorkerPromise) serviceWorkerPromise=navigator.serviceWorker.register('/service-worker.js',{scope:'/'}).then(()=>navigator.serviceWorker.ready);
  return serviceWorkerPromise;
}
async function refreshPushStatus() {
  const server=await api('/api/push/status');
  const status=$('#push-status'),help=$('#push-help'),enable=$('#enable-push'),disable=$('#disable-push'),test=$('#test-push');
  const notifications=$('#settings-form').elements.notifications;
  enable.hidden=disable.hidden=test.hidden=true;
  notifications.disabled=!server.configured;
  pushSubscription=null;
  const registered=server.subscriptions===1?'1 dispositivo registrado':`${server.subscriptions} dispositivos registrados`;
  if(!server.available) {
    status.textContent='Web Push no está disponible en la Raspberry.';
    help.textContent='Revisa el almacenamiento persistente y reinicia el servicio.';
    return;
  }
  if(!window.isSecureContext) {
    status.textContent='Este navegador no puede activar avisos desde una conexión HTTP.';
    help.textContent='Abre Nua mediante su dirección HTTPS privada de Tailscale.';
    return;
  }
  if(!isIOS()) {
    status.textContent='Los avisos de Nua se activan desde un iPhone.';
    help.textContent='Abre esta misma dirección HTTPS en el iPhone, añade Nua a la pantalla de inicio y actívalos allí.';
    return;
  }
  if(isIOS() && !isStandalone()) {
    status.textContent='Añade Nua a la pantalla de inicio para recibir avisos en este iPhone.';
    help.textContent=`En Safari, toca Compartir → Añadir a pantalla de inicio y abre Nua desde su icono. ${registered}.`;
    return;
  }
  if(!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    status.textContent='Este navegador no ofrece Web Push.';
    help.textContent='En iPhone se necesita iOS 16.4 o posterior y abrir Nua desde la pantalla de inicio.';
    return;
  }
  let registration;
  try { registration=await serviceWorker(); }
  catch {
    status.textContent='No se pudo preparar Nua para recibir avisos.';
    help.textContent='Recarga la aplicación desde su dirección HTTPS e inténtalo otra vez.';
    return;
  }
  let subscription=await registration.pushManager.getSubscription();
  if(subscription && !subscriptionUsesKey(subscription,server.public_key)) {
    await api('/api/push/subscriptions',{method:'DELETE',body:JSON.stringify({endpoint:subscription.endpoint})}).catch(()=>{});
    await subscription.unsubscribe();
    subscription=null;
  }
  if(subscription) {
    const updated=await api('/api/push/subscriptions',{method:'POST',body:JSON.stringify(subscription.toJSON())});
    pushSubscription=subscription;
    const currentRegistered=updated.subscriptions===1?'1 dispositivo registrado':`${updated.subscriptions} dispositivos registrados`;
    status.textContent=`Este dispositivo recibirá avisos de Nua. ${currentRegistered}.`;
    help.textContent='Envía una prueba y comprueba que aparezca con la pantalla bloqueada.';
    disable.hidden=test.hidden=false;
    notifications.disabled=false;
    return;
  }
  if(Notification.permission==='denied') {
    status.textContent='Los avisos están bloqueados en este dispositivo.';
    help.textContent=isIOS()?'Abre Ajustes del iPhone → Notificaciones → Nua y permite las notificaciones.':'Permite las notificaciones de Nua en los ajustes de este navegador.';
    return;
  }
  status.textContent='Este dispositivo todavía no recibe avisos de Nua.';
  help.textContent=`La autorización pertenece sólo a este dispositivo. ${registered}.`;
  enable.hidden=false;
}
async function loadSettings() {
  const [cfg,dev]=await Promise.all([api('/api/settings'),api('/api/devices')]);
  const select=$('#device');select.innerHTML='<option value="auto">Automático</option>'+dev.devices.map(d=>`<option value="${esc(d.id)}">${esc(d.name)} (${esc(d.card)})</option>`).join('');
  if(cfg.device!=='auto' && !dev.devices.some(d=>d.id===cfg.device)) select.insertAdjacentHTML('beforeend',`<option value="${esc(cfg.device)}">${esc(cfg.device)} · desconectado</option>`);
  const form=$('#settings-form');
  Object.entries(cfg).forEach(([k,v])=>{const input=form.elements.namedItem(k);if(input) {if(input.type==='checkbox')input.checked=v;else input.value=v;}});
  await refreshPushStatus();
  $('#save-settings').disabled=!!state?.active;
  $('#settings-result').textContent=state?.active?'Termina la sesión para modificar los ajustes.':'';
}
$('#settings-form').onsubmit=e=>{e.preventDefault();action($('#save-settings'),async()=>{
  const form=$('#settings-form'),body={};
  [...form.elements].filter(x=>x.name).forEach(x=>body[x.name]=x.type==='checkbox'?x.checked:x.type==='number'?Number(x.value):x.value);
  if(form.elements.notifications.disabled) body.notifications=false;
  const result=await api('/api/settings',{method:'PUT',body:JSON.stringify(body)});
  $('#settings-result').textContent='Guardados';
  form.elements.calibrated.checked=result.calibrated;form.elements.notifications.checked=result.notifications;
  message(body.calibrated&&!result.calibrated?'Ajustes guardados. El cambio de captura requiere volver a validar el detector.':'Ajustes guardados.');
});};
$('#start').onclick=()=>action($('#start'),async()=>{await api('/api/sessions',{method:'POST',body:JSON.stringify({mode:$('#mode').value})});await poll();});
$('#finish').onclick=()=>action($('#finish'),async()=>{const result=await api('/api/session/finish',{method:'POST'});selected=result.id;await poll();await loadDetail(true);message('Sesión terminada. El resumen está listo.');});
$('#pause').onclick=()=>action($('#pause'),async()=>{await api(`/api/session/${state.active.status==='paused'?'resume':'pause'}`,{method:'POST'});await poll();});
$('#back-history').onclick=()=>{$('#view-historial').classList.remove('show-detail');$$('#session-list [data-sid]').find(x=>x.dataset.sid===selected)?.focus({preventScroll:true});};
$('#settings-form').addEventListener('invalid',e=>{const group=e.target.closest('details');if(group) group.open=true;},true);
$('#refresh').onclick=()=>action($('#refresh'),poll);
$$('.filters button').forEach(b=>b.onclick=()=>{filter=b.dataset.filter;$$('.filters button').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));renderSessions();});
$('#scan').onclick=()=>action($('#scan'),diagnostics);
$('#diagnose').onclick=()=>action($('#diagnose'),diagnostics);
async function beginTest(path,options) {
  const s=await api(path,options);selected=s.id;detailSignature='';filter='test';
  $$('.filters button').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.filter==='test')));
  openingTest=true;location.hash='historial';$('#history-detail').append($('#session-detail'));$('#view-historial').classList.add('show-detail');await poll();await loadDetail(true);
}
$('#calibrate').onclick=()=>action($('#calibrate'),async()=>{await beginTest('/api/sessions',{method:'POST',body:JSON.stringify({mode:'calibration'})});message('Prueba de 20 segundos iniciada. El clip estará en esta sesión al terminar.');});
$('#synthetic').onclick=()=>action($('#synthetic'),async()=>{await beginTest('/api/test/synthetic',{method:'POST'});message('Prueba de silencio digital iniciada. No es una grabación de Nua.');});
$('#upload-form').onsubmit=e=>{e.preventDefault();action($('#upload'),async()=>{
  const file=$('#wav-file').files[0];if(!file)return;
  if(file.size>40*1024*1024)throw Error('Selecciona un WAV de menos de 40 MB.');
  $('#upload').textContent='Cargando y preparando…';
  try {await beginTest('/api/test/wav',{method:'POST',body:file,headers:{'Content-Type':'audio/wav','X-Audio-Name':encodeURIComponent(file.name)},long:true});message('Archivo recibido. El análisis se ejecuta en la Raspberry.');}finally{$('#upload').textContent='Analizar archivo';}
});};
$('#enable-push').onclick=()=>action($('#enable-push'),async()=>{
  try {
    const registration=await serviceWorker();
    pushSubscription=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:applicationKey((await api('/api/push/status')).public_key)});
    await api('/api/push/subscriptions',{method:'POST',body:JSON.stringify(pushSubscription.toJSON())});
    await refreshPushStatus();
    message('Avisos activados en este dispositivo. Envía una prueba para comprobarlos.');
  } catch(error) {
    if(error.name==='NotAllowedError') throw Error('No se concedió permiso. Revisa las notificaciones de Nua en Ajustes del iPhone.');
    throw error;
  }
});
$('#disable-push').onclick=()=>action($('#disable-push'),async()=>{
  const subscription=pushSubscription || await (await serviceWorker()).pushManager.getSubscription();
  if(subscription) {
    await api('/api/push/subscriptions',{method:'DELETE',body:JSON.stringify({endpoint:subscription.endpoint})});
    await subscription.unsubscribe();
  }
  await refreshPushStatus();
  message('Avisos desactivados en este dispositivo.');
});
$('#test-push').onclick=()=>action($('#test-push'),async()=>{const r=await api('/api/notifications/test',{method:'POST'});message(r.message);});
window.addEventListener('beforeunload',e=>{if(noteDrafts.size||reviewDrafts.size){e.preventDefault();e.returnValue='';}});
window.addEventListener('hashchange',view);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll();});
window.addEventListener('online',poll);
window.addEventListener('offline',()=>{online=false;renderState();});
if('serviceWorker' in navigator && window.isSecureContext) serviceWorker().catch(()=>{});
view();poll();setInterval(poll,3000);setInterval(renderState,1000);
